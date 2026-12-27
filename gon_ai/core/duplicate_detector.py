"""DuplicateDetector — Phát hiện tệp trùng lặp 4 cấp độ, phân biệt hardlink và so sánh song song."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import difflib
import hashlib
import os
from pathlib import Path
import re
from typing import Callable

from gon_ai.ai.embeddings import SemanticSearchEngine
from gon_ai.ai.provider import strip_vietnamese_accents
from gon_ai.config.logging_setup import get_logger
from gon_ai.core.scanner import ScanControl
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import compute_sha256_streaming

log = get_logger("duplicates")

_VERSION_STRIP_RE = re.compile(
    r"(?:[\s_\-.]*(?:v\d+(?:\.\d+)*|ver\s*\d+|final[\s_\-]*\d*|draft|rev\s*\d+|ban[\s_\-]*cuoi|sua[\s_\-]*\d+|\(\d+\)|copy|ban sao|20[12]\d[-_.]?\d{2}[-_.]?\d{2}))+$",
    re.IGNORECASE,
)


@dataclass
class DuplicateMemberInfo:
    file_id: int
    path: str
    name: str
    size_bytes: int
    mtime_ns: int
    similarity: float
    is_recommended_keep: bool
    keep_reason: str
    is_hardlink_shared: bool = False
    category: str = "other"


@dataclass
class DuplicateGroupInfo:
    group_id: int
    match_type: str  # exact, similar_doc, similar_image, version_cluster, same_name_diff
    signature: str
    total_size: int
    reclaimable_bytes: int
    members: list[DuplicateMemberInfo] = field(default_factory=list)


@dataclass
class DuplicateScanResult:
    exact_groups: int = 0
    similar_doc_groups: int = 0
    similar_image_groups: int = 0
    version_groups: int = 0
    same_name_diff_groups: int = 0
    total_reclaimable_bytes: int = 0
    hardlinks_excluded: int = 0


def compute_partial_hash(path: str | Path, sample_size: int = 16384) -> str:
    """Cấp 2: Băm nhanh 3 vùng (đầu, giữa, cuối) để lọc ứng viên trùng lặp không tốn IO."""
    p = Path(path)
    size = p.stat().st_size
    h = hashlib.blake2b(digest_size=16)
    h.update(str(size).encode("ascii"))
    with open(p, "rb") as f:
        if size <= sample_size * 3:
            h.update(f.read())
        else:
            h.update(f.read(sample_size))
            f.seek(size // 2 - sample_size // 2)
            h.update(f.read(sample_size))
            f.seek(max(0, size - sample_size))
            h.update(f.read(sample_size))
    return h.hexdigest()


def verify_bytes_equal(path_a: str | Path, path_b: str | Path, chunk_size: int = 262144) -> bool:
    """Đối chiếu nội dung theo khối byte trực tiếp trước khi kết luận trùng lặp hoàn toàn (Cấp 3)."""
    if os.path.normcase(os.path.abspath(str(path_a))) == os.path.normcase(os.path.abspath(str(path_b))):
        return True
    try:
        if os.path.getsize(path_a) != os.path.getsize(path_b):
            return False
        with open(path_a, "rb") as fa, open(path_b, "rb") as fb:
            while True:
                ba = fa.read(chunk_size)
                bb = fb.read(chunk_size)
                if ba != bb:
                    return False
                if not ba:
                    return True
    except OSError:
        return False


def hamming_distance_hex(hex_a: str, hex_b: str) -> int:
    if not hex_a or not hex_b or len(hex_a) != len(hex_b):
        return 64
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def _normalize_version_base(stem: str) -> str:
    cleaned = _VERSION_STRIP_RE.sub("", stem.strip()).strip(" _-.")
    return strip_vietnamese_accents(cleaned)


def _score_keep_candidate(row: dict) -> tuple[float, str]:
    """Chấm điểm để đề xuất bản NÊN GIỮ dựa trên vị trí, chất lượng tên, mức độ hoàn thiện và vai trò dự án."""
    score = 0.0
    reasons: list[str] = []
    path_low = row["path"].lower()
    name = row["name"]
    stem_low = row["stem"].lower()

    if row.get("is_protected"):
        score += 40.0
        reasons.append("thuộc dự án được bảo vệ")
    if row.get("is_favorite"):
        score += 25.0
        reasons.append("được đánh dấu yêu thích")
    if not any(bad in path_low for bad in ("\\downloads\\", "\\temp\\", "\\tmp\\", "\\backup")):
        score += 18.0
        reasons.append("nằm trong thư mục làm việc chính")
    else:
        score -= 10.0

    if not re.search(r"(?:\(\d+\)|copy|ban sao|backup|temp|old)$", stem_low):
        score += 14.0
        reasons.append("tên gốc rõ ràng")
    else:
        score -= 12.0

    if any(tag in stem_low for tag in ("final", "ban cuoi", "hoan chinh")):
        score += 12.0
        reasons.append("phiên bản hoàn chỉnh")

    if int(row.get("open_count") or 0) > 0:
        score += min(int(row["open_count"]) * 3.0, 15.0)
        reasons.append("thường xuyên sử dụng")

    # Ưu tiên bản có kích thước/nội dung lớn hơn nhẹ (cho nhóm tương tự/phiên bản) và mới hơn
    score += min(int(row.get("size_bytes") or 0) / 10_000_000.0, 8.0)
    score += (int(row.get("mtime_ns") or 0) / 1e18)

    reason_text = "Nên giữ: " + (", ".join(reasons[:2]) if reasons else "bản chính đầy đủ nhất")
    return score, reason_text


class DuplicateDetector:
    """Bộ phát hiện trùng lặp 4 cấp độ:
    - Cấp 1: So sánh kích thước (size_bytes).
    - Cấp 2: Băm nhanh 3 khối (quick_hash).
    - Cấp 3: SHA-256 streaming + xác minh byte + nhận diện hardlink (không tính trùng dung lượng).
    - Cấp 4: Tài liệu tương tự (semantic cosine), ảnh gần giống (dHash), nhóm phiên bản, cùng tên khác nội dung.
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        search_engine: SemanticSearchEngine | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.search_engine = search_engine

    def scan_all(
        self,
        *,
        control: ScanControl | None = None,
        on_progress: Callable[[str, int, int], None] | None = None,
    ) -> DuplicateScanResult:
        ctrl = control or ScanControl()
        res = DuplicateScanResult()

        rows = self.db.query_all(
            """
            SELECT * FROM files
            WHERE is_missing = 0
            ORDER BY size_bytes DESC
            """
        )
        # Xóa kết quả cũ để tính mới hoàn toàn chính xác từ dữ liệu thực
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM duplicate_members")
            conn.execute("DELETE FROM duplicate_groups")

        if len(rows) < 2:
            return res

        # ==================== CẤP 1: Nhóm theo dung lượng > 0 ====================
        by_size: dict[int, list[dict]] = defaultdict(list)
        for r in rows:
            sz = int(r["size_bytes"])
            if sz > 0:
                by_size[sz].append(r)

        size_candidates = [grp for grp in by_size.values() if len(grp) >= 2]
        total_cands = sum(len(g) for g in size_candidates)
        processed = 0

        # ==================== CẤP 2: Partial Hash (ghi lô batch commit) ====================
        by_quick: dict[tuple[int, str], list[dict]] = defaultdict(list)
        pending_quick_updates: list[tuple[str, int]] = []
        for grp in size_candidates:
            if not ctrl.wait_if_paused():
                return res
            for r in grp:
                if not os.path.isfile(r["path"]):
                    continue
                qh = r.get("quick_hash") or ""
                if not qh:
                    try:
                        qh = compute_partial_hash(r["path"])
                        r["quick_hash"] = qh
                        pending_quick_updates.append((qh, int(r["id"])))
                    except OSError:
                        continue
                by_quick[(int(r["size_bytes"]), qh)].append(r)
                processed += 1
                if len(pending_quick_updates) >= 500:
                    self.repo.update_hashes_batch(quick_updates=pending_quick_updates)
                    pending_quick_updates.clear()
                if on_progress and processed % 50 == 0:
                    on_progress("Đang lọc trùng lặp Cấp 2 (mẫu từng phần)...", processed, max(total_cands, 1))
        if pending_quick_updates:
            self.repo.update_hashes_batch(quick_updates=pending_quick_updates)
            pending_quick_updates.clear()

        # ==================== CẤP 3: SHA-256 + xác minh byte + loại hardlink ====================
        by_sha: dict[str, list[dict]] = defaultdict(list)
        pending_sha_updates: list[tuple[str, int]] = []
        q_groups = [g for g in by_quick.values() if len(g) >= 2]
        for grp in q_groups:
            if not ctrl.wait_if_paused():
                return res
            for r in grp:
                sha = r.get("sha256") or ""
                if not sha:
                    try:
                        sha = compute_sha256_streaming(r["path"])
                        r["sha256"] = sha
                        pending_sha_updates.append((sha, int(r["id"])))
                    except OSError:
                        continue
                by_sha[sha].append(r)
                if len(pending_sha_updates) >= 300:
                    self.repo.update_hashes_batch(sha_updates=pending_sha_updates)
                    pending_sha_updates.clear()
        if pending_sha_updates:
            self.repo.update_hashes_batch(sha_updates=pending_sha_updates)
            pending_sha_updates.clear()

        exact_file_ids: set[int] = set()
        for sha, members in by_sha.items():
            if len(members) < 2:
                continue
            # Xác minh byte với bản đại diện đầu tiên để chắc chắn 100% không đụng độ hash
            anchor = members[0]
            verified = [anchor]
            for m in members[1:]:
                if verify_bytes_equal(anchor["path"], m["path"]):
                    verified.append(m)
            if len(verified) < 2:
                continue

            # Trên Windows, DirEntry.stat() không đọc NTFS st_ino -> gọi os.stat() tại Cấp 3 để nhận diện hardlink chính xác
            for m in verified:
                if not m.get("file_index"):
                    try:
                        full_st = os.stat(m["path"])
                        if full_st.st_ino:
                            fidx = f"{full_st.st_dev}:{full_st.st_ino}"
                            m["file_index"] = fidx
                            m["hardlink_count"] = int(getattr(full_st, "st_nlink", 1) or 1)
                            self.db.execute(
                                "UPDATE files SET file_index = ?, hardlink_count = ? WHERE id = ?",
                                (fidx, m["hardlink_count"], int(m["id"])),
                            )
                    except OSError:
                        pass

            # Chọn bản NÊN GIỮ thông minh (luôn giữ ít nhất 1 bản!)
            scored = [(m, *_score_keep_candidate(m)) for m in verified]
            scored.sort(key=lambda x: x[1], reverse=True)
            keep_member, _, keep_reason = scored[0]
            keep_inode = keep_member.get("file_index") or ""

            # Tính dung lượng có thể giải phóng THỰC SỰ — KHÔNG tính nhầm hardlink cùng inode!
            seen_inodes: set[str] = {keep_inode} if keep_inode else set()
            reclaimable = 0
            member_rows_to_insert: list[tuple[int, float, int, str, int]] = []

            for idx, (m, _, r_txt) in enumerate(scored):
                fid = int(m["id"])
                exact_file_ids.add(fid)
                is_keep = 1 if idx == 0 else 0
                m_inode = m.get("file_index") or ""
                is_hardlink_shared = 0
                if not is_keep:
                    if m_inode and m_inode in seen_inodes:
                        is_hardlink_shared = 1
                        res.hardlinks_excluded += 1
                    else:
                        if m_inode:
                            seen_inodes.add(m_inode)
                        reclaimable += int(m["size_bytes"])
                note = keep_reason if is_keep else (
                    "Hard link cùng vùng đĩa với bản gốc (xóa không giải phóng thêm dung lượng)"
                    if is_hardlink_shared else "Bản trùng lặp hoàn toàn (có thể dọn dẹp an toàn)"
                )
                member_rows_to_insert.append((fid, 1.0, is_keep, note, is_hardlink_shared))

            total_sz = sum(int(m["size_bytes"]) for m in verified)
            self._save_group("exact", sha[:24], total_sz, reclaimable, member_rows_to_insert)
            res.exact_groups += 1
            res.total_reclaimable_bytes += reclaimable

        if not ctrl.wait_if_paused():
            return res

        # ==================== CẤP 4A: Hình ảnh gần giống nhau (dHash) ====================
        if on_progress:
            on_progress("Đang phát hiện hình ảnh gần giống nhau (Cấp 4)...", 1, 4)
        img_rows = [r for r in rows if r["category"] == "image" and (r.get("perceptual_hash") or "")]
        used_img_ids: set[int] = set()
        for i, a in enumerate(img_rows):
            fid_a = int(a["id"])
            if fid_a in used_img_ids:
                continue
            cluster = [(a, 1.0)]
            for b in img_rows[i + 1 :]:
                fid_b = int(b["id"])
                if fid_b in used_img_ids:
                    continue
                if a.get("sha256") and b.get("sha256") and a["sha256"] == b["sha256"]:
                    continue
                dist = hamming_distance_hex(a["perceptual_hash"], b["perceptual_hash"])
                if dist <= 8:
                    sim = round(1.0 - dist / 64.0, 3)
                    cluster.append((b, sim))
            if len(cluster) >= 2:
                scored = [(m, sim, *_score_keep_candidate(m)) for m, sim in cluster]
                scored.sort(key=lambda x: (int(x[0]["size_bytes"]), x[2]), reverse=True)
                ins = []
                for idx, (m, sim, _, rtxt) in enumerate(scored):
                    used_img_ids.add(int(m["id"]))
                    ins.append((
                        int(m["id"]),
                        sim,
                        1 if idx == 0 else 0,
                        "Nên giữ: ảnh chất lượng/độ phân giải cao hơn" if idx == 0 else f"Ảnh gần giống ({int(sim*100)}%) — cần xem trước",
                        0,
                    ))
                self._save_group("similar_image", a["perceptual_hash"], sum(int(m["size_bytes"]) for m, _ in cluster), 0, ins)
                res.similar_image_groups += 1

        # ==================== CẤP 4B: Tài liệu có nội dung tương tự ====================
        if on_progress:
            on_progress("Đang phát hiện tài liệu có nội dung tương đồng (Cấp 4)...", 2, 4)
        if self.search_engine is not None:
            pairs = self.search_engine.find_similar_text_pairs(threshold=0.76, max_pairs=120)
            row_by_id = {int(r["id"]): r for r in rows}
            adj: dict[int, list[tuple[int, float]]] = defaultdict(list)
            for a_id, b_id, sim in pairs:
                adj[a_id].append((b_id, sim))
                adj[b_id].append((a_id, sim))
            visited: set[int] = set()
            for start_id in list(adj.keys()):
                if start_id in visited:
                    continue
                comp: list[tuple[dict, float]] = []
                stack = [(start_id, 1.0)]
                while stack:
                    cur, sim = stack.pop()
                    if cur in visited or cur not in row_by_id:
                        continue
                    visited.add(cur)
                    comp.append((row_by_id[cur], sim))
                    for nxt, nsim in adj[cur]:
                        if nxt not in visited:
                            stack.append((nxt, nsim))
                if len(comp) >= 2:
                    scored = [(m, sim, *_score_keep_candidate(m)) for m, sim in comp]
                    scored.sort(key=lambda x: x[2], reverse=True)
                    ins = [
                        (
                            int(m["id"]),
                            sim,
                            1 if idx == 0 else 0,
                            rtxt if idx == 0 else f"Nội dung tương đồng ({int(sim*100)}%) — không tự động xóa",
                            0,
                        )
                        for idx, (m, sim, _, rtxt) in enumerate(scored)
                    ]
                    sig = f"simdoc:{scored[0][0]['id']}"
                    self._save_group("similar_doc", sig, sum(int(m["size_bytes"]) for m, _ in comp), 0, ins)
                    res.similar_doc_groups += 1

        # ==================== CẤP 4C: Các phiên bản chỉnh sửa khác nhau ====================
        if on_progress:
            on_progress("Đang gom nhóm các phiên bản tài liệu (Cấp 4)...", 3, 4)
        ver_buckets: dict[tuple[str, str], list[dict]] = defaultdict(list)
        for r in rows:
            if r["category"] not in ("document", "engineering", "code"):
                continue
            base = _normalize_version_base(r["stem"])
            if len(base) >= 4:
                ver_buckets[(base, r["extension"])].append(r)

        for (base, ext), grp in ver_buckets.items():
            if len(grp) < 2:
                continue
            # Phải có ít nhất 2 nội dung khác nhau (không phải trùng y hệt hoàn toàn)
            distinct_sigs = {(r.get("sha256") or f"{r['size_bytes']}:{r['mtime_ns']}") for r in grp}
            distinct_names = {r["name"].lower() for r in grp}
            if len(distinct_sigs) < 2 or len(distinct_names) < 2:
                continue
            grp_sorted = sorted(grp, key=lambda x: int(x["mtime_ns"]), reverse=True)
            ins = [
                (
                    int(m["id"]),
                    0.9,
                    1 if idx == 0 else 0,
                    "Phiên bản mới nhất / hoàn chỉnh nhất" if idx == 0 else "Phiên bản chỉnh sửa cũ hơn",
                    0,
                )
                for idx, m in enumerate(grp_sorted)
            ]
            self._save_group("version_cluster", f"ver:{base}{ext}", sum(int(m["size_bytes"]) for m in grp), 0, ins)
            res.version_groups += 1

        # ==================== CẤP 4D: Cùng tên nhưng khác nội dung ====================
        if on_progress:
            on_progress("Đang kiểm tra tệp cùng tên nhưng khác nội dung...", 4, 4)
        by_name: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_name[r["name"].lower()].append(r)

        for lname, grp in by_name.items():
            if len(grp) < 2:
                continue
            # Loại bỏ các tên chuẩn dự án lặp lại tự nhiên
            if lname in ("__init__.py", "index.html", "index.js", "readme.md", "package.json", ".gitignore", "main.py"):
                continue
            # Đảm bảo thực sự khác nội dung (khác size hoặc khác sha256)
            sigs = set()
            for m in grp:
                s = m.get("sha256") or ""
                if not s and os.path.isfile(m["path"]):
                    try:
                        s = compute_partial_hash(m["path"])
                    except OSError:
                        s = str(m["size_bytes"])
                sigs.add((int(m["size_bytes"]), s))
            if len(sigs) < 2:
                continue
            grp_sorted = sorted(grp, key=lambda x: int(x["mtime_ns"]), reverse=True)
            ins = [
                (
                    int(m["id"]),
                    0.5,
                    1 if idx == 0 else 0,
                    "Bản mới cập nhật hơn (cùng tên, khác nội dung)" if idx == 0 else "Cùng tên nhưng nội dung khác — kiểm tra trước khi xử lý",
                    0,
                )
                for idx, m in enumerate(grp_sorted)
            ]
            self._save_group("same_name_diff", f"name:{lname}", sum(int(m["size_bytes"]) for m in grp), 0, ins)
            res.same_name_diff_groups += 1

        return res

    def _save_group(
        self,
        match_type: str,
        signature: str,
        total_size: int,
        reclaimable_bytes: int,
        members: list[tuple[int, float, int, str, int]],
    ) -> int:
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO duplicate_groups(match_type, signature, total_size, reclaimable_bytes, member_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (match_type, signature, total_size, reclaimable_bytes, len(members)),
            )
            gid = int(cur.lastrowid)
            for fid, sim, keep, reason, is_hl in members:
                conn.execute(
                    """
                    INSERT INTO duplicate_members(group_id, file_id, similarity, is_recommended_keep, keep_reason, is_hardlink_shared)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (gid, fid, sim, keep, reason, is_hl),
                )
            return gid

    def list_groups(self, match_type: str | None = None) -> list[DuplicateGroupInfo]:
        if match_type and match_type != "all":
            grows = self.db.query_all(
                "SELECT * FROM duplicate_groups WHERE match_type = ? ORDER BY reclaimable_bytes DESC, total_size DESC",
                (match_type,),
            )
        else:
            grows = self.db.query_all(
                "SELECT * FROM duplicate_groups ORDER BY reclaimable_bytes DESC, total_size DESC"
            )

        results: list[DuplicateGroupInfo] = []
        for g in grows:
            mrows = self.db.query_all(
                """
                SELECT dm.*, f.path, f.name, f.size_bytes, f.mtime_ns, f.category
                FROM duplicate_members dm
                JOIN files f ON f.id = dm.file_id
                WHERE dm.group_id = ? AND f.is_missing = 0
                ORDER BY dm.is_recommended_keep DESC, f.mtime_ns DESC
                """,
                (g["id"],),
            )
            if len(mrows) < 2:
                continue
            members = [
                DuplicateMemberInfo(
                    file_id=int(m["file_id"]),
                    path=m["path"],
                    name=m["name"],
                    size_bytes=int(m["size_bytes"]),
                    mtime_ns=int(m["mtime_ns"]),
                    similarity=float(m["similarity"]),
                    is_recommended_keep=bool(m["is_recommended_keep"]),
                    keep_reason=m["keep_reason"],
                    is_hardlink_shared=bool(m["is_hardlink_shared"]),
                    category=m["category"],
                )
                for m in mrows
            ]
            results.append(
                DuplicateGroupInfo(
                    group_id=int(g["id"]),
                    match_type=g["match_type"],
                    signature=g["signature"],
                    total_size=int(g["total_size"]),
                    reclaimable_bytes=int(g["reclaimable_bytes"]),
                    members=members,
                )
            )
        return results

    def compare_two_files(self, file_id_a: int, file_id_b: int) -> dict:
        """So sánh song song 2 tệp (metadata, SHA-256, khác biệt văn bản hoặc hình ảnh)."""
        a = self.repo.get_file_by_id(file_id_a)
        b = self.repo.get_file_by_id(file_id_b)
        if not a or not b:
            return {"error": "Không tìm thấy đủ 2 tệp để so sánh."}

        txt_a = (a.get("extracted_text") or "").splitlines()[:250]
        txt_b = (b.get("extracted_text") or "").splitlines()[:250]
        diff_lines = list(
            difflib.unified_diff(
                txt_a,
                txt_b,
                fromfile=a["name"],
                tofile=b["name"],
                lineterm="",
                n=2,
            )
        )[:160]

        same_hash = bool(a.get("sha256") and b.get("sha256") and a["sha256"] == b["sha256"])
        return {
            "left": a,
            "right": b,
            "identical_content": same_hash,
            "size_diff_bytes": int(b["size_bytes"]) - int(a["size_bytes"]),
            "diff_lines": diff_lines,
        }
