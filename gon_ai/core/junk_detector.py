"""JunkDetector — Bộ máy phân tích file rác chuyên sâu 4 nhóm, không gắn nhãn cảm tính."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
import json
import os
from pathlib import Path
import re
import time
from typing import Callable

from gon_ai.ai.provider import AIProviderManager, strip_vietnamese_accents
from gon_ai.config.logging_setup import get_logger
from gon_ai.constants import LOG_EXTS, PARTIAL_DOWNLOAD_EXTS, TEMP_EXTS, format_size
from gon_ai.core.duplicate_detector import hamming_distance_hex
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import is_file_locked
from gon_ai.security.permissions import PermissionManager

log = get_logger("junk")

_INTENTIONAL_EMPTY_NAMES: frozenset[str] = frozenset({
    "__init__.py", ".gitkeep", ".keep", ".placeholder", ".nomedia", ".env", "py.typed",
})

_SCREENSHOT_RE = re.compile(
    r"(?:screenshot|screen[\s_\-]?shot|capture|snip|anh chup man hinh|zalo_photo)",
    re.IGNORECASE,
)

_DUP_COPY_RE = re.compile(r"^(.+?)\s*(?:\((\d+)\)|-\s*copy(?:\s*\(\d+\))?)$", re.IGNORECASE)

TIER_LABELS_VI: dict[int, str] = {
    1: "NHÓM 1 — Có thể đề xuất dọn dẹp",
    2: "NHÓM 2 — Cần người dùng xem xét",
    3: "NHÓM 3 — Có thể lưu trữ",
    4: "NHÓM 4 — Được bảo vệ",
}


@dataclass
class JunkFinding:
    file_id: int | None
    target_path: str
    file_name: str
    is_dir: bool
    size_bytes: int
    mtime_iso: str
    tier: int  # 1, 2, 3, 4
    category: str
    reason: str
    confidence: float
    risk_level: str  # low, medium, high, protected
    reclaimable_bytes: int
    recommended_action: str
    is_ignored: bool = False


class JunkDetector:
    """Phân tích file rác chuyên sâu theo bằng chứng thực tế, chia thành đúng 4 nhóm.

    Nguyên tắc cốt lõi:
    - KHÔNG coi file là rác chỉ vì file cũ, dung lượng lớn, ít dùng hay tên lạ.
    - Nhóm 1 (tier=1): Dữ liệu đã xác minh dư thừa (tạm hết hạn, TMP không dùng, tải gián đoạn lâu ngày,
      file 0 byte vô nghĩa, thư mục trống, bản trùng hoàn toàn đã xác minh SHA-256).
    - Nhóm 2 (tier=2): Cần xem xét (log cũ, bộ cài tải nhiều lần, file nén trùng / dư sau giải nén,
      bản sao lưu dư thừa, ảnh chụp màn hình trùng, bản xuất tài liệu lặp lại, cache ứng dụng chính thức).
    - Nhóm 3 (tier=3): Có thể lưu trữ (tệp dung lượng lớn bị bỏ quên trong Downloads/Archive, nên chuyển lưu trữ lạnh).
    - Nhóm 4 (tier=4): Được bảo vệ (file hệ thống, dự án lập trình, vùng đồng bộ cloud, danh sách giữ lại).
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        permissions: PermissionManager,
        ai_provider: AIProviderManager | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.permissions = permissions
        self.ai_provider = ai_provider
        self.last_ai_summary: str = ""
        self.last_ai_model: str = "offline-rules"

    def _load_never_delete_rules(self) -> set[str]:
        rows = self.db.query_all(
            "SELECT pattern_key FROM learned_rules WHERE enabled = 1 AND rule_type = 'never_delete'"
        )
        return {os.path.normcase(r["pattern_key"]) for r in rows}

    def analyze(
        self,
        *,
        use_llm: bool = False,
        custom_instruction: str = "",
        on_progress: Callable[[str], None] | None = None,
    ) -> list[JunkFinding]:
        now = time.time()
        self.last_ai_summary = ""
        self.last_ai_model = "offline-rules"
        never_delete = self._load_never_delete_rules()

        # Giữ nguyên trạng thái is_ignored cho những path người dùng đã chủ động bỏ qua
        ignored_rows = self.db.query_all("SELECT target_path FROM junk_findings WHERE is_ignored = 1")
        ignored_paths = {os.path.normcase(r["target_path"]) for r in ignored_rows}

        files = self.db.query_all(
            """
            SELECT f.*, fc.metadata_json
            FROM files f
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            WHERE f.is_missing = 0
            ORDER BY f.size_bytes DESC
            """
        )

        # Lấy danh sách bản trùng lặp hoàn toàn (không phải bản giữ và không phải hardlink)
        exact_dup_ids: set[int] = {
            int(r["file_id"])
            for r in self.db.query_all(
                """
                SELECT dm.file_id
                FROM duplicate_members dm
                JOIN duplicate_groups dg ON dg.id = dm.group_id
                WHERE dg.match_type = 'exact'
                  AND dm.is_recommended_keep = 0
                  AND dm.is_hardlink_shared = 0
                """
            )
        }

        findings_map: dict[str, JunkFinding] = {}

        def _register(f: JunkFinding) -> None:
            norm = os.path.normcase(f.target_path)
            if norm in ignored_paths:
                f.is_ignored = True
            prev = findings_map.get(norm)
            # Ưu tiên giữ tier bảo vệ (4) nếu bị chặn, ngược lại ưu tiên mức độ chắc chắn cao hơn
            if prev is None:
                findings_map[norm] = f
            elif f.tier == 4:
                findings_map[norm] = f
            elif prev.tier != 4 and f.tier < prev.tier:
                findings_map[norm] = f

        # Chuẩn bị bảng tra cứu nhanh theo thư mục cha để phát hiện bản xuất lặp / installer lặp / giải nén thừa
        by_parent: dict[str, list[dict]] = defaultdict(list)
        installers_by_base: dict[str, list[dict]] = defaultdict(list)
        screenshots: list[dict] = []

        for row in files:
            by_parent[os.path.normcase(row["parent_dir"])].append(row)
            if row["category"] == "installer":
                base = re.sub(r"[\s_\-.]*(?:v?\d+(?:\.\d+)*|\(\d+\)|setup|installer|x64|x86|win64)$", "", row["stem"].lower()).strip(" _-.")
                if len(base) >= 3:
                    installers_by_base[base].append(row)
            if row["category"] == "image" and _SCREENSHOT_RE.search(row["name"]):
                screenshots.append(row)

        for row in files:
            path = row["path"]
            norm = os.path.normcase(path)
            name = row["name"]
            name_low = name.lower()
            ext = row["extension"].lower()
            size = int(row["size_bytes"])
            mtime_sec = int(row["mtime_ns"]) / 1e9 if row["mtime_ns"] else now
            age_days = max((now - mtime_sec) / 86400.0, 0.0)
            mtime_iso = datetime.fromtimestamp(mtime_sec).strftime("%Y-%m-%d %H:%M")

            # Kiểm tra bảo vệ trước (NHÓM 4)
            mut_dec = self.permissions.check_mutation_access(path)
            if not mut_dec.allowed or row["is_protected"] or norm in never_delete:
                # Chỉ đưa vào Nhóm 4 nếu nó có dấu hiệu giống rác (tmp/log/0-byte/cache) để người dùng hiểu vì sao được bảo vệ
                if ext in TEMP_EXTS or ext in LOG_EXTS or size == 0 or ext in PARTIAL_DOWNLOAD_EXTS:
                    reason = (
                        "Nằm trong danh sách bảo vệ do bạn chọn giữ lại."
                        if norm in never_delete
                        else mut_dec.message
                    )
                    _register(
                        JunkFinding(
                            file_id=int(row["id"]),
                            target_path=path,
                            file_name=name,
                            is_dir=False,
                            size_bytes=size,
                            mtime_iso=mtime_iso,
                            tier=4,
                            category="protected",
                            reason=reason,
                            confidence=1.0,
                            risk_level="protected",
                            reclaimable_bytes=0,
                            recommended_action="Giữ nguyên (Được bảo vệ)",
                        )
                    )
                continue

            # 1. File đang tải xuống bị gián đoạn từ lâu (> 24 giờ và không còn bị khóa)
            if ext in PARTIAL_DOWNLOAD_EXTS and age_days >= 1.0 and not is_file_locked(path):
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=size,
                        mtime_iso=mtime_iso,
                        tier=1,
                        category="interrupted_download",
                        reason=f"Tệp tải xuống bị gián đoạn ({ext}), không cập nhật {age_days:.1f} ngày và không còn bị khóa.",
                        confidence=0.96,
                        risk_level="low",
                        reclaimable_bytes=size,
                        recommended_action="Chuyển vào Thùng rác",
                    )
                )
                continue

            # 2. File tạm Office (~$*) hoặc .tmp/.temp hết hạn & không đang sử dụng
            if (name_low.startswith("~$") or ext in (".tmp", ".temp", ".dmp", ".chk")) and age_days >= 0.5:
                if not is_file_locked(path):
                    _register(
                        JunkFinding(
                            file_id=int(row["id"]),
                            target_path=path,
                            file_name=name,
                            is_dir=False,
                            size_bytes=size,
                            mtime_iso=mtime_iso,
                            tier=1,
                            category="expired_temp",
                            reason=f"Tệp tạm ({ext or '~$'}) đã hết hạn ({age_days:.1f} ngày) và không có ứng dụng nào đang mở.",
                            confidence=0.95,
                            risk_level="low",
                            reclaimable_bytes=size,
                            recommended_action="Chuyển vào Thùng rác",
                        )
                    )
                    continue

            # 3. File 0 byte không có dữ liệu (trừ file đánh dấu cố ý như __init__.py, .gitkeep)
            if size == 0 and name_low not in _INTENTIONAL_EMPTY_NAMES and age_days >= 0.1:
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=0,
                        mtime_iso=mtime_iso,
                        tier=1,
                        category="zero_byte",
                        reason="Tệp 0 byte hoàn toàn không chứa dữ liệu (không thuộc tệp đánh dấu lập trình).",
                        confidence=0.92,
                        risk_level="low",
                        reclaimable_bytes=0,
                        recommended_action="Chuyển vào Thùng rác",
                    )
                )
                continue

            # 4. File trùng nội dung hoàn toàn (đã xác minh SHA-256 ở Cấp 3)
            if int(row["id"]) in exact_dup_ids:
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=size,
                        mtime_iso=mtime_iso,
                        tier=1,
                        category="exact_duplicate",
                        reason="Trùng nội dung hoàn toàn (xác minh SHA-256 + byte) với bản chính được giữ lại.",
                        confidence=0.98,
                        risk_level="low",
                        reclaimable_bytes=size,
                        recommended_action="Chuyển bản dư vào Thùng rác",
                    )
                )
                continue

            # 5. File log cũ (> 30 ngày)
            if ext in LOG_EXTS and age_days >= 30.0:
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=size,
                        mtime_iso=mtime_iso,
                        tier=2,
                        category="old_log",
                        reason=f"Tệp nhật ký ({ext}) đã cũ ({int(age_days)} ngày) không còn ghi mới.",
                        confidence=0.82,
                        risk_level="low",
                        reclaimable_bytes=size,
                        recommended_action="Xem xét chuyển vào Thùng rác",
                    )
                )
                continue

            # 6. Bản sao lưu dư thừa (.bak, .old, .orig) khi có file chính cùng gốc
            if ext in (".bak", ".old", ".orig"):
                base_stem = row["stem"]
                siblings = by_parent.get(os.path.normcase(row["parent_dir"]), [])
                has_primary = any(
                    s["id"] != row["id"] and s["stem"].lower() == base_stem.lower() and s["extension"].lower() not in (".bak", ".old", ".orig")
                    for s in siblings
                )
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=size,
                        mtime_iso=mtime_iso,
                        tier=2,
                        category="redundant_backup",
                        reason=(
                            "Bản sao lưu dư thừa (.bak/.old) trong khi tệp chính cùng tên vẫn đang tồn tại."
                            if has_primary
                            else "Tệp sao lưu tự động (.bak/.old) — cần kiểm tra trước khi dọn."
                        ),
                        confidence=0.84 if has_primary else 0.68,
                        risk_level="medium",
                        reclaimable_bytes=size,
                        recommended_action="Kiểm tra và chuyển vào Thùng rác",
                    )
                )
                continue

            # 7. Các bản xuất tài liệu lặp lại: BaoCao.pdf + BaoCao (1).pdf / BaoCao (2).pdf
            m_dup = _DUP_COPY_RE.match(row["stem"])
            if m_dup and row["category"] in ("document", "archive"):
                orig_base = m_dup.group(1).strip().lower()
                siblings = by_parent.get(os.path.normcase(row["parent_dir"]), [])
                if any(s["id"] != row["id"] and s["stem"].lower() == orig_base and s["extension"].lower() == ext for s in siblings):
                    cat_name = "duplicate_archive" if row["category"] == "archive" else "repeated_export"
                    reason_txt = (
                        "Tệp nén có dấu hiệu tải/tạo lặp lại cạnh bản gốc cùng thư mục."
                        if row["category"] == "archive"
                        else "Bản xuất tài liệu lặp lại dạng '(1)/(2)/Copy' nằm cùng thư mục với bản gốc."
                    )
                    _register(
                        JunkFinding(
                            file_id=int(row["id"]),
                            target_path=path,
                            file_name=name,
                            is_dir=False,
                            size_bytes=size,
                            mtime_iso=mtime_iso,
                            tier=2,
                            category=cat_name,
                            reason=reason_txt,
                            confidence=0.78,
                            risk_level="medium",
                            reclaimable_bytes=size,
                            recommended_action="So sánh với bản gốc trước khi dọn",
                        )
                    )
                    continue

            # 8. Dữ liệu dư thừa sau quá trình giải nén (file .zip/.7z nằm cạnh thư mục đã giải nén cùng tên)
            if row["category"] == "archive" and ext in (".zip", ".7z", ".rar"):
                extracted_dir = Path(row["parent_dir"]) / row["stem"]
                if extracted_dir.is_dir():
                    try:
                        extracted_entries = list(extracted_dir.iterdir())
                    except OSError:
                        extracted_entries = []
                    if extracted_entries:
                        _register(
                            JunkFinding(
                                file_id=int(row["id"]),
                                target_path=path,
                                file_name=name,
                                is_dir=False,
                                size_bytes=size,
                                mtime_iso=mtime_iso,
                                tier=2,
                                category="post_extract_archive",
                                reason=f"Tệp nén đã có thư mục giải nén '{row['stem']}/' ({len(extracted_entries)} mục) nằm ngay bên cạnh.",
                                confidence=0.80,
                                risk_level="medium",
                                reclaimable_bytes=size,
                                recommended_action="Kiểm tra thư mục giải nén rồi lưu trữ/dọn tệp nén",
                            )
                        )
                        continue

            # 9. Cache ứng dụng chính thức có thể dọn an toàn (khi nằm trong phạm vi quét hợp lệ)
            low_parts = [p.lower() for p in Path(path).parts]
            if any(c in low_parts for c in ("cache", "caches", "pip-cache", "npm-cache", "thumbnails", "thumbcache")):
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=size,
                        mtime_iso=mtime_iso,
                        tier=2,
                        category="app_cache",
                        reason="Tệp bộ nhớ đệm ứng dụng (cache) có thể tái tạo tự động khi mở ứng dụng.",
                        confidence=0.79,
                        risk_level="low",
                        reclaimable_bytes=size,
                        recommended_action="Dọn bộ nhớ đệm an toàn",
                    )
                )
                continue

            # 10. File dung lượng lớn bị bỏ quên trong Downloads/Temp lâu ngày -> NHÓM 3 (Lưu trữ, KHÔNG coi là rác xóa ngay)
            if (
                size >= 200 * 1024 * 1024
                and age_days >= 90.0
                and any(k in norm for k in ("\\downloads\\", "\\temp\\", "\\archive"))
                and row["category"] in ("archive", "video", "installer", "other")
            ):
                _register(
                    JunkFinding(
                        file_id=int(row["id"]),
                        target_path=path,
                        file_name=name,
                        is_dir=False,
                        size_bytes=size,
                        mtime_iso=mtime_iso,
                        tier=3,
                        category="forgotten_large_archive",
                        reason=(
                            f"Tệp dung lượng lớn nằm trong thư mục tạm/tải xuống hơn {int(age_days)} ngày không thay đổi. "
                            "Không coi là rác — khuyến nghị chuyển sang ổ lưu trữ ngoài."
                        ),
                        confidence=0.72,
                        risk_level="medium",
                        reclaimable_bytes=0,
                        recommended_action="Nên lưu trữ (Archive) thay vì xóa",
                    )
                )

        # 11. Bộ cài đặt tải nhiều lần (nhiều bản cùng ứng dụng -> giữ bản mới nhất, đề xuất xem xét bản cũ)
        for base, inst_list in installers_by_base.items():
            if len(inst_list) < 2:
                continue
            inst_list.sort(key=lambda r: int(r["mtime_ns"]), reverse=True)
            for older in inst_list[1:]:
                if not self.permissions.check_mutation_access(older["path"]).allowed:
                    continue
                if os.path.normcase(older["path"]) in never_delete:
                    continue
                mtime_sec = int(older["mtime_ns"]) / 1e9 if older["mtime_ns"] else now
                _register(
                    JunkFinding(
                        file_id=int(older["id"]),
                        target_path=older["path"],
                        file_name=older["name"],
                        is_dir=False,
                        size_bytes=int(older["size_bytes"]),
                        mtime_iso=datetime.fromtimestamp(mtime_sec).strftime("%Y-%m-%d %H:%M"),
                        tier=2,
                        category="duplicate_installer",
                        reason=f"Bộ cài đặt '{base}' đã có phiên bản mới hơn ({inst_list[0]['name']}).",
                        confidence=0.86,
                        risk_level="low",
                        reclaimable_bytes=int(older["size_bytes"]),
                        recommended_action="Xem xét chuyển bộ cài cũ vào Thùng rác",
                    )
                )

        # 12. Ảnh chụp màn hình trùng/gần giống nhau (dHash <= 4)
        used_ss: set[int] = set()
        for i, a in enumerate(screenshots):
            if not a.get("perceptual_hash") or int(a["id"]) in used_ss:
                continue
            for b in screenshots[i + 1 :]:
                if not b.get("perceptual_hash") or int(b["id"]) in used_ss:
                    continue
                if hamming_distance_hex(a["perceptual_hash"], b["perceptual_hash"]) <= 4:
                    target = b if int(a["mtime_ns"]) >= int(b["mtime_ns"]) else a
                    if not self.permissions.check_mutation_access(target["path"]).allowed:
                        continue
                    used_ss.add(int(target["id"]))
                    mtime_sec = int(target["mtime_ns"]) / 1e9 if target["mtime_ns"] else now
                    _register(
                        JunkFinding(
                            file_id=int(target["id"]),
                            target_path=target["path"],
                            file_name=target["name"],
                            is_dir=False,
                            size_bytes=int(target["size_bytes"]),
                            mtime_iso=datetime.fromtimestamp(mtime_sec).strftime("%Y-%m-%d %H:%M"),
                            tier=2,
                            category="duplicate_screenshot",
                            reason="Ảnh chụp màn hình gần như trùng khớp hoàn toàn với một ảnh chụp khác.",
                            confidence=0.85,
                            risk_level="low",
                            reclaimable_bytes=int(target["size_bytes"]),
                            recommended_action="Xem trước và dọn ảnh chụp thừa",
                        )
                    )

        # 13. Thư mục trống trong các thư mục quản lý (tránh chạm root, dự án lập trình, cloud)
        for root_row in self.repo.list_roots():
            root_path = root_row["path"]
            if not os.path.isdir(root_path):
                continue
            for dirpath, dirnames, filenames in os.walk(root_path, topdown=False, followlinks=False):
                if os.path.normcase(os.path.abspath(dirpath)) == os.path.normcase(os.path.abspath(root_path)):
                    continue
                if filenames or dirnames:
                    continue
                if not self.permissions.check_mutation_access(dirpath).allowed:
                    continue
                if os.path.normcase(dirpath) in never_delete:
                    continue
                try:
                    st = os.stat(dirpath)
                    mtime_iso = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
                except OSError:
                    mtime_iso = ""
                _register(
                    JunkFinding(
                        file_id=None,
                        target_path=dirpath,
                        file_name=os.path.basename(dirpath),
                        is_dir=True,
                        size_bytes=0,
                        mtime_iso=mtime_iso,
                        tier=1,
                        category="empty_folder",
                        reason="Thư mục hoàn toàn trống, không chứa tệp hoặc thư mục con.",
                        confidence=0.94,
                        risk_level="low",
                        reclaimable_bytes=0,
                        recommended_action="Chuyển thư mục trống vào Thùng rác",
                    )
                )

        # Bước AI Thẩm định thông minh (nếu bật use_llm và có Cloud AI đang hoạt động)
        findings = sorted(findings_map.values(), key=lambda x: (x.tier, -x.size_bytes, x.file_name.lower()))
        if use_llm and self.ai_provider is not None and self.ai_provider.has_live_llm():
            auditable = [f for f in findings if f.tier in (1, 2) and not f.is_ignored]
            if auditable:
                st = self.ai_provider.probe_status()
                # Lấy đoạn trích nội dung thực tế từ SQLite để AI thẩm định chính xác
                snip_map: dict[int, str] = {}
                fids = [f.file_id for f in auditable if f.file_id is not None]
                if fids:
                    placeholders = ",".join("?" for _ in fids)
                    for row_c in self.db.query_all(
                        f"SELECT file_id, extracted_text FROM file_contents WHERE file_id IN ({placeholders})",
                        tuple(fids),
                    ):
                        snip_map[int(row_c["file_id"])] = str(row_c.get("extracted_text") or "")[:240]

                chunk_sz = 25
                chunks = [auditable[i : i + chunk_sz] for i in range(0, min(len(auditable), 125), chunk_sz)]
                summaries: list[str] = []
                for c_idx, chunk in enumerate(chunks, start=1):
                    if on_progress:
                        on_progress(f"Cloud AI ({st.label}) đang thẩm định an toàn lô {c_idx}/{len(chunks)} ({len(chunk)} mục)…")
                    payload = [
                        {
                            "idx": idx,
                            "name": f.file_name,
                            "size": format_size(f.size_bytes),
                            "mtime": f.mtime_iso,
                            "tier": f.tier,
                            "cat": f.category,
                            "rule_reason": f.reason,
                            "parent": os.path.basename(os.path.dirname(f.target_path)),
                            "snippet": snip_map.get(f.file_id, "") if f.file_id else "",
                        }
                        for idx, f in enumerate(chunk)
                    ]
                    verdicts, c_summary, m_used = self.ai_provider.audit_cleanup_candidates_llm(
                        payload,
                        custom_instruction=custom_instruction,
                    )
                    if verdicts:
                        self.last_ai_model = f"Cloud AI ({m_used})"
                        if c_summary:
                            summaries.append(c_summary)
                        for idx, f in enumerate(chunk):
                            v = verdicts.get(idx)
                            if not v:
                                continue
                            verdict = v["verdict"]
                            ai_reason = str(v.get("reason") or f.reason).strip()[:120]
                            ai_action = str(v.get("action") or f.recommended_action).strip()[:48]
                            ai_conf = min(max(float(v.get("confidence", f.confidence)), 0.50), 0.98)

                            if verdict == "keep":
                                # AI khuyên giữ lại -> hạ khỏi Nhóm 1/2 sang Nhóm 3/an toàn, không tự động dọn!
                                f.tier = 3
                                f.risk_level = "protected"
                                f.reclaimable_bytes = 0
                                f.confidence = round(ai_conf, 2)
                                f.reason = f"[AI giữ lại] {ai_reason}"
                                f.recommended_action = ai_action or "AI khuyên giữ lại"
                            elif verdict == "clean":
                                f.confidence = round(ai_conf, 2)
                                f.reason = f"[AI] {ai_reason}"
                                f.recommended_action = ai_action or "AI xác nhận → Thùng rác"
                                # Nếu AI xác nhận an toàn cao (>= 0.88) cho mục rủi ro thấp -> thăng lên Nhóm 1 để AI tự dọn an toàn
                                if f.tier == 2 and ai_conf >= 0.88 and f.risk_level == "low":
                                    f.tier = 1
                            else:  # review
                                f.tier = 2
                                f.confidence = round(ai_conf, 2)
                                f.reason = f"[AI xem xét] {ai_reason}"
                                f.recommended_action = ai_action or "Cần kiểm tra trước khi dọn"
                if summaries:
                    self.last_ai_summary = " ".join(summaries)[:260]
                findings.sort(key=lambda x: (x.tier, -x.size_bytes, x.file_name.lower()))

        # Lưu vào SQLite
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM junk_findings")
            for f in findings:
                conn.execute(
                    """
                    INSERT INTO junk_findings(
                        file_id, target_path, file_name, is_dir, size_bytes, mtime_iso,
                        tier, category, reason, confidence, risk_level, reclaimable_bytes,
                        recommended_action, is_ignored
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f.file_id,
                        f.target_path,
                        f.file_name,
                        1 if f.is_dir else 0,
                        f.size_bytes,
                        f.mtime_iso,
                        f.tier,
                        f.category,
                        f.reason,
                        f.confidence,
                        f.risk_level,
                        f.reclaimable_bytes,
                        f.recommended_action,
                        1 if f.is_ignored else 0,
                    ),
                )
        return findings

    def list_findings(self, tier: int | None = None, include_ignored: bool = False) -> list[dict]:
        clauses = []
        params = []
        if tier is not None:
            clauses.append("tier = ?")
            params.append(tier)
        if not include_ignored:
            clauses.append("is_ignored = 0")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return self.db.query_all(
            f"SELECT * FROM junk_findings {where} ORDER BY tier ASC, size_bytes DESC",
            tuple(params),
        )

    def ignore_finding(self, target_path: str, *, also_learn_keep: bool = True) -> None:
        self.db.execute(
            "UPDATE junk_findings SET is_ignored = 1 WHERE lower(target_path) = lower(?)",
            (target_path,),
        )
        if also_learn_keep:
            self.db.execute(
                """
                INSERT INTO learned_rules(rule_type, pattern_key, target_value, weight, hit_count, source)
                VALUES ('never_delete', ?, 'keep', 1.0, 1, 'user')
                ON CONFLICT(rule_type, pattern_key) DO UPDATE SET
                    hit_count = hit_count + 1, enabled = 1, updated_at = datetime('now', 'localtime')
                """,
                (os.path.abspath(target_path),),
            )
