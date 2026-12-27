"""StorageAnalyzer — Phân tích ổ đĩa thực, Treemap đệ quy, phát hiện tăng trưởng bất thường & dự báo đầy ổ đĩa."""

from __future__ import annotations

from collections import defaultdict
import ctypes
from dataclasses import dataclass, field
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys

from gon_ai.constants import format_size
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository


@dataclass
class DriveInfo:
    drive: str
    total_bytes: int
    used_bytes: int
    free_bytes: int
    used_percent: float


@dataclass
class TreemapNode:
    name: str
    path: str
    size_bytes: int
    file_count: int
    is_dir: bool
    category: str = "folder"
    children: list["TreemapNode"] = field(default_factory=list)


@dataclass
class StorageAnomaly:
    folder_path: str
    previous_bytes: int
    current_bytes: int
    delta_bytes: int
    growth_percent: float
    message: str


@dataclass
class DiskForecast:
    has_enough_data: bool
    daily_growth_bytes: float
    days_until_full: float | None
    message: str


@dataclass
class SmartSuggestion:
    id: str
    title: str
    description: str
    action_label: str
    target_view: str
    severity: str = "info"  # info, warning, success
    reclaimable_bytes: int = 0


def list_windows_drives() -> list[DriveInfo]:
    """Liệt kê toàn bộ ổ đĩa vật lý cố định trên Windows cùng dung lượng thực."""
    drives: list[DriveInfo] = []
    if sys.platform == "win32":
        buf = ctypes.create_unicode_buffer(256)
        length = ctypes.windll.kernel32.GetLogicalDriveStringsW(255, buf)
        raw = buf.value if length == 0 else ctypes.wstring_at(buf, length)
        drive_paths = [d for d in raw.split("\x00") if d]
        for d in drive_paths:
            dtype = ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(d))
            # 3 = DRIVE_FIXED, 2 = DRIVE_REMOVABLE
            if dtype not in (2, 3):
                continue
            try:
                usage = shutil.disk_usage(d)
                used = usage.total - usage.free
                pct = (used / usage.total * 100.0) if usage.total > 0 else 0.0
                drives.append(
                    DriveInfo(
                        drive=d.rstrip("\\"),
                        total_bytes=int(usage.total),
                        used_bytes=int(used),
                        free_bytes=int(usage.free),
                        used_percent=round(pct, 1),
                    )
                )
            except OSError:
                continue
    else:
        usage = shutil.disk_usage("/")
        used = usage.total - usage.free
        drives.append(DriveInfo("/", usage.total, used, usage.free, round(used / max(usage.total, 1) * 100, 1)))
    return drives


class StorageAnalyzer:
    """Phân tích dung lượng chuyên sâu: Treemap đi sâu từng thư mục, Top 10, tăng trưởng & dự báo."""

    def __init__(self, db: DatabaseManager, repo: FileRepository) -> None:
        self.db = db
        self.repo = repo

    def get_drives(self) -> list[DriveInfo]:
        return list_windows_drives()

    def get_total_disk_summary(self) -> dict:
        drives = self.get_drives()
        total = sum(d.total_bytes for d in drives)
        used = sum(d.used_bytes for d in drives)
        free = sum(d.free_bytes for d in drives)
        return {
            "total_bytes": total,
            "used_bytes": used,
            "free_bytes": free,
            "used_percent": round((used / total * 100.0), 1) if total > 0 else 0.0,
            "drives": drives,
        }

    def record_snapshot(self) -> None:
        """Ghi lại ảnh chụp dung lượng thực tế theo thời gian (phục vụ biểu đồ & dự báo)."""
        summary = self.get_total_disk_summary()
        metrics = self.repo.get_dashboard_metrics()
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO storage_snapshots(scope_key, total_bytes, used_bytes, free_bytes, indexed_files, reclaimed_cumulative)
                VALUES ('system', ?, ?, ?, ?, ?)
                """,
                (
                    summary["total_bytes"],
                    summary["used_bytes"],
                    summary["free_bytes"],
                    metrics["total_files"],
                    metrics["actual_reclaimed_bytes"],
                ),
            )
            # Lưu kích thước tổng đệ quy của top thư mục cấp 1-2 để phát hiện tăng trưởng bất thường
            folder_totals = self.get_recursive_folder_sizes(limit=40)
            for item in folder_totals:
                conn.execute(
                    """
                    INSERT INTO folder_size_history(folder_path, size_bytes, file_count)
                    VALUES (?, ?, ?)
                    """,
                    (item["folder_path"], item["total_bytes"], item["file_count"]),
                )

    def get_storage_history(self, limit: int = 30) -> list[dict]:
        rows = self.db.query_all(
            """
            SELECT * FROM storage_snapshots
            WHERE scope_key = 'system'
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        )
        return list(reversed(rows))

    def get_recursive_folder_sizes(
        self,
        *,
        base_path: str | None = None,
        limit: int = 10,
    ) -> list[dict]:
        """Tính kích thước đệ quy thực của từng thư mục (không tính trùng hardlink cùng inode)."""
        rows = self.db.query_all(
            "SELECT path, parent_dir, size_bytes, file_index FROM files WHERE is_missing = 0"
        )
        base_norm = os.path.normcase(os.path.abspath(base_path)) if base_path else ""
        root_norms = {os.path.normcase(os.path.abspath(r["path"])) for r in self.repo.list_roots()}

        folder_bytes: dict[str, int] = defaultdict(int)
        folder_counts: dict[str, int] = defaultdict(int)
        folder_display: dict[str, str] = {}
        seen_inodes_per_folder: dict[str, set[str]] = defaultdict(set)

        for r in rows:
            parent = r["parent_dir"]
            parent_norm = os.path.normcase(os.path.abspath(parent))
            if base_norm and not (parent_norm == base_norm or parent_norm.startswith(base_norm + os.sep)):
                continue
            sz = int(r["size_bytes"])
            inode = r.get("file_index") or ""

            curr = Path(parent)
            depth = 0
            while depth < 20:
                c_str = str(curr)
                c_norm = os.path.normcase(c_str)
                folder_display.setdefault(c_norm, c_str)
                if not inode or inode not in seen_inodes_per_folder[c_norm]:
                    if inode:
                        seen_inodes_per_folder[c_norm].add(inode)
                    folder_bytes[c_norm] += sz
                folder_counts[c_norm] += 1
                if c_norm in root_norms or (base_norm and c_norm == base_norm) or curr.parent == curr:
                    break
                curr = curr.parent
                depth += 1

        ranked = sorted(folder_bytes.items(), key=lambda kv: kv[1], reverse=True)
        result = []
        for c_norm, total_b in ranked[:limit]:
            result.append(
                {
                    "folder_path": folder_display[c_norm],
                    "folder_name": Path(folder_display[c_norm]).name or folder_display[c_norm],
                    "total_bytes": total_b,
                    "file_count": folder_counts[c_norm],
                }
            )
        return result

    def build_treemap(self, focus_path: str | None = None, max_children: int = 24) -> TreemapNode:
        """Xây dựng nút Treemap trực quan cho phép đi sâu (drill-down) vào từng thư mục."""
        roots = self.repo.list_roots()
        if not roots:
            return TreemapNode("Chưa có dữ liệu", "", 0, 0, True)

        if not focus_path:
            # Nếu chỉ có 1 thư mục quản lý, tự bung trực tiếp vào nội dung bên trong để Treemap trực quan ngay
            if len(roots) == 1:
                return self.build_treemap(focus_path=roots[0]["path"], max_children=max_children)
            # Mức tổng hợp toàn bộ thư mục gốc quản lý
            top_children: list[TreemapNode] = []
            total_b = 0
            total_c = 0
            for r in roots:
                node = self.build_treemap(focus_path=r["path"], max_children=max_children)
                if node.size_bytes > 0 or node.file_count > 0:
                    top_children.append(node)
                    total_b += node.size_bytes
                    total_c += node.file_count
            top_children.sort(key=lambda n: n.size_bytes, reverse=True)
            return TreemapNode(
                name="Toàn bộ thư mục quản lý",
                path="",
                size_bytes=total_b,
                file_count=total_c,
                is_dir=True,
                children=top_children[:max_children],
            )

        focus_abs = os.path.abspath(focus_path)
        focus_norm = os.path.normcase(focus_abs)
        prefix = focus_norm if focus_norm.endswith(os.sep) else focus_norm + os.sep

        rows = self.db.query_all(
            "SELECT path, parent_dir, name, size_bytes, category, file_index FROM files WHERE is_missing = 0"
        )
        direct_files: list[TreemapNode] = []
        sub_sizes: dict[str, int] = defaultdict(int)
        sub_counts: dict[str, int] = defaultdict(int)
        sub_display: dict[str, str] = {}
        seen_inodes: set[str] = set()
        total_b = 0
        total_c = 0

        for r in rows:
            p_abs = os.path.abspath(r["path"])
            p_norm = os.path.normcase(p_abs)
            if not p_norm.startswith(prefix):
                continue
            rel = p_abs[len(focus_abs) :].lstrip("\\/")
            if not rel:
                continue
            sz = int(r["size_bytes"])
            inode = r.get("file_index") or ""
            counted_sz = 0 if (inode and inode in seen_inodes) else sz
            if inode:
                seen_inodes.add(inode)
            total_b += counted_sz
            total_c += 1

            parts = Path(rel).parts
            if len(parts) == 1:
                direct_files.append(
                    TreemapNode(
                        name=r["name"],
                        path=p_abs,
                        size_bytes=sz,
                        file_count=1,
                        is_dir=False,
                        category=r["category"],
                    )
                )
            else:
                first_sub = parts[0]
                sub_path = os.path.join(focus_abs, first_sub)
                sub_norm = os.path.normcase(sub_path)
                sub_display[sub_norm] = sub_path
                sub_sizes[sub_norm] += counted_sz
                sub_counts[sub_norm] += 1

        children: list[TreemapNode] = [
            TreemapNode(
                name=Path(sub_display[sn]).name,
                path=sub_display[sn],
                size_bytes=sz,
                file_count=sub_counts[sn],
                is_dir=True,
                category="folder",
            )
            for sn, sz in sub_sizes.items()
        ]
        children.extend(direct_files)
        children.sort(key=lambda n: n.size_bytes, reverse=True)

        return TreemapNode(
            name=Path(focus_abs).name or focus_abs,
            path=focus_abs,
            size_bytes=total_b,
            file_count=total_c,
            is_dir=True,
            children=children[:max_children],
        )

    def detect_growth_anomalies(self, min_delta_mb: float = 50.0, min_growth_pct: float = 25.0) -> list[StorageAnomaly]:
        """Phát hiện các thư mục có dung lượng tăng đột biến so với bản ghi trước đó."""
        rows = self.db.query_all(
            """
            SELECT folder_path, size_bytes, captured_at
            FROM folder_size_history
            ORDER BY folder_path ASC, id ASC
            """
        )
        history: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            history[r["folder_path"]].append(int(r["size_bytes"]))

        anomalies: list[StorageAnomaly] = []
        min_delta_bytes = int(min_delta_mb * 1024 * 1024)
        for fpath, series in history.items():
            if len(series) < 2:
                continue
            prev, curr = series[-2], series[-1]
            delta = curr - prev
            if delta >= min_delta_bytes:
                pct = (delta / max(prev, 1)) * 100.0
                if prev == 0 or pct >= min_growth_pct:
                    anomalies.append(
                        StorageAnomaly(
                            folder_path=fpath,
                            previous_bytes=prev,
                            current_bytes=curr,
                            delta_bytes=delta,
                            growth_percent=round(pct, 1),
                            message=f"Thư mục '{Path(fpath).name}' tăng thêm {format_size(delta)} (+{pct:.0f}%).",
                        )
                    )
        anomalies.sort(key=lambda a: a.delta_bytes, reverse=True)
        return anomalies[:10]

    def forecast_disk_full(self) -> DiskForecast:
        """Dự báo xu hướng đầy ổ đĩa khi có đủ >= 2 mốc thời gian thực tế."""
        history = self.get_storage_history(limit=60)
        if len(history) < 2:
            return DiskForecast(
                has_enough_data=False,
                daily_growth_bytes=0.0,
                days_until_full=None,
                message="Chưa đủ dữ liệu lịch sử (cần ít nhất 2 lần quét cách nhau) để dự báo xu hướng đầy ổ đĩa.",
            )

        pts: list[tuple[float, float]] = []
        t0 = None
        for row in history:
            try:
                dt = datetime.fromisoformat(str(row["captured_at"]).replace(" ", "T"))
            except ValueError:
                continue
            if t0 is None:
                t0 = dt
            days = (dt - t0).total_seconds() / 86400.0
            pts.append((days, float(row["used_bytes"])))

        if len(pts) < 2 or (pts[-1][0] - pts[0][0]) < 0.01:
            return DiskForecast(
                has_enough_data=False,
                daily_growth_bytes=0.0,
                days_until_full=None,
                message="Các mốc quét còn quá gần nhau; hệ thống sẽ tự động dự báo khi có thêm dữ liệu theo ngày.",
            )

        # Hồi quy tuyến tính đơn giản tính tốc độ tăng dung lượng mỗi ngày
        mean_x = sum(x for x, _ in pts) / len(pts)
        mean_y = sum(y for _, y in pts) / len(pts)
        denom = sum((x - mean_x) ** 2 for x, _ in pts)
        if denom <= 0:
            slope = 0.0
        else:
            slope = sum((x - mean_x) * (y - mean_y) for x, y in pts) / denom

        latest_free = int(history[-1]["free_bytes"])
        if slope <= 1024 * 1024:  # tăng dưới 1MB/ngày -> ổn định
            return DiskForecast(
                has_enough_data=True,
                daily_growth_bytes=max(slope, 0.0),
                days_until_full=None,
                message="Dung lượng ổ đĩa đang ổn định, không có nguy cơ đầy trong ngắn hạn.",
            )

        days_left = latest_free / slope
        return DiskForecast(
            has_enough_data=True,
            daily_growth_bytes=slope,
            days_until_full=round(days_left, 1),
            message=f"Tốc độ tăng trung bình {format_size(slope)}/ngày — ước tính còn khoảng {int(days_left)} ngày trước khi đầy ổ đĩa.",
        )

    def generate_smart_suggestions(self) -> list[SmartSuggestion]:
        """Sinh các đề xuất thông minh 100% từ dữ liệu thực tế đã lập chỉ mục (không dùng số liệu giả)."""
        metrics = self.repo.get_dashboard_metrics()
        suggestions: list[SmartSuggestion] = []

        if metrics["total_files"] == 0:
            suggestions.append(
                SmartSuggestion(
                    id="add_first_folder",
                    title="Chọn thư mục đầu tiên để GỌN AI bắt đầu phân tích",
                    description="Thêm thư mục Tài liệu, Học tập hoặc Downloads để lập chỉ mục an toàn (không tự động sửa hay xóa file).",
                    action_label="Thêm thư mục",
                    target_view="settings",
                    severity="info",
                )
            )
            return suggestions

        if metrics["duplicate_reclaimable_bytes"] > 0:
            suggestions.append(
                SmartSuggestion(
                    id="dup_cleanup",
                    title=f"Bạn đang có {format_size(metrics['duplicate_reclaimable_bytes'])} dữ liệu trùng lặp.",
                    description=f"Phát hiện {metrics['duplicate_files']} bản sao trùng nội dung SHA-256 (đã loại trừ hardlink).",
                    action_label="Xem file trùng lặp",
                    target_view="duplicates",
                    severity="warning",
                    reclaimable_bytes=metrics["duplicate_reclaimable_bytes"],
                )
            )

        if metrics["unclassified_files"] > 0:
            suggestions.append(
                SmartSuggestion(
                    id="unclassified_docs",
                    title=f"Bạn có {metrics['unclassified_files']} tài liệu chưa được phân loại.",
                    description="AI có thể đọc nội dung thực tế và đề xuất cấu trúc thư mục tối ưu kèm xem trước Trước/Sau.",
                    action_label="Sắp xếp thông minh",
                    target_view="organize",
                    severity="info",
                )
            )

        if metrics["junk_files"] > 0:
            suggestions.append(
                SmartSuggestion(
                    id="junk_review",
                    title=f"Phát hiện {metrics['junk_files']} tệp rác/dư thừa ({format_size(metrics['junk_reclaimable_bytes'])}).",
                    description="Đã phân tách thành 4 nhóm an toàn kèm lý do chi tiết và mức độ rủi ro.",
                    action_label="Mở Dọn dẹp hệ thống",
                    target_view="cleanup",
                    severity="warning",
                    reclaimable_bytes=metrics["junk_reclaimable_bytes"],
                )
            )

        # Phát hiện nhóm nhiều phiên bản của cùng một báo cáo / tài liệu
        ver_row = self.db.query_one(
            "SELECT signature, member_count FROM duplicate_groups WHERE match_type = 'version_cluster' ORDER BY member_count DESC LIMIT 1"
        )
        if ver_row and int(ver_row["member_count"]) >= 2:
            doc_name = str(ver_row["signature"]).replace("ver:", "")
            suggestions.append(
                SmartSuggestion(
                    id="version_cluster",
                    title=f"Phát hiện {ver_row['member_count']} phiên bản khác nhau của cùng tài liệu '{doc_name}'.",
                    description="So sánh song song các phiên bản để chọn giữ bản hoàn chỉnh mới nhất.",
                    action_label="So sánh phiên bản",
                    target_view="duplicates",
                    severity="info",
                )
            )

        # Kiểm tra thư mục có nhiều nhóm chủ đề (ví dụ Downloads)
        roots = self.repo.list_roots()
        for r in roots[:3]:
            topic_row = self.db.query_one(
                """
                SELECT COUNT(DISTINCT fa.topic) AS tcnt, COUNT(f.id) AS fcnt
                FROM files f
                JOIN file_ai_analysis fa ON fa.file_id = f.id
                WHERE f.root_id = ? AND f.is_missing = 0 AND f.is_classified = 0 AND fa.topic != ''
                """,
                (r["id"],),
            )
            if topic_row and int(topic_row["tcnt"]) >= 3 and int(topic_row["fcnt"]) >= 5:
                suggestions.append(
                    SmartSuggestion(
                        id=f"root_groups_{r['id']}",
                        title=f"Thư mục '{r['display_name']}' có thể được tổ chức thành {topic_row['tcnt']} nhóm dữ liệu chính.",
                        description=f"Gồm {topic_row['fcnt']} tệp chưa sắp xếp đã được AI đọc hiểu nội dung.",
                        action_label="Xem đề xuất tổ chức",
                        target_view="organize",
                        severity="success",
                    )
                )
                break

        return suggestions[:6]
