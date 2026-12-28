"""FileScanner — Bộ máy quét gia tăng đa luồng, chống vòng lặp symlink, hỗ trợ Pause/Resume/Cancel & ETA."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import os
from pathlib import Path
import threading
import time
from typing import Callable

import psutil

from gon_ai.config.logging_setup import get_logger
from gon_ai.config.settings import PerformanceConfig
from gon_ai.constants import classify_extension
from gon_ai.db.repositories import FileRepository
from gon_ai.security.permissions import PermissionManager, get_dir_identity, is_reparse_point

log = get_logger("scanner")


@dataclass
class ScanProgress:
    root_path: str
    scanned_files: int = 0
    new_or_updated: int = 0
    unchanged_skipped: int = 0
    removed_files: int = 0
    skipped_protected: int = 0
    access_errors: int = 0
    current_dir: str = ""
    elapsed_sec: float = 0.0
    files_per_sec: float = 0.0
    eta_sec: float | None = None
    phase: str = "scanning"  # scanning, purging, done, cancelled


@dataclass
class ScanSummary:
    root_id: int
    root_path: str
    total_scanned: int = 0
    new_or_updated: int = 0
    unchanged_skipped: int = 0
    removed_files: int = 0
    skipped_symlinks: int = 0
    access_errors: int = 0
    duration_sec: float = 0.0
    cancelled: bool = False
    changed_file_ids: list[int] = field(default_factory=list)


class ScanControl:
    """Bộ điều khiển Pause / Resume / Cancel dùng chung giữa UI và các Worker nền."""

    def __init__(self) -> None:
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = đang chạy, clear = tạm dừng
        self._cancel_event = threading.Event()

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()
        self._pause_event.set()

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def wait_if_paused(self) -> bool:
        """Chờ nếu đang tạm dừng; trả về False nếu đã bị hủy."""
        while not self._pause_event.is_set():
            if self._cancel_event.is_set():
                return False
            self._pause_event.wait(timeout=0.15)
        return not self._cancel_event.is_set()


class FileScanner:
    """Quét gia tăng hiệu suất cao: chỉ lập chỉ mục lại file thay đổi size/mtime_ns.

    Đảm bảo:
    - Không theo symbolic link / NTFS junction ra ngoài phạm vi và chống vòng lặp thư mục.
    - Lưu file_index (st_dev:st_ino) và hardlink_count (st_nlink) để không tính trùng dung lượng hardlink.
    - Tôn trọng giới hạn CPU/RAM/Pin ở chế độ tiết kiệm tài nguyên.
    - Ghi DB theo lô 400 bản ghi để chịu tải hàng trăm nghìn file mượt mà.
    """

    BATCH_SIZE = 1000

    # Các thư mục kho nội bộ / thư viện phụ thuộc / cache build nặng hàng vạn tệp mà AI không cần quét sâu
    _FAST_SKIP_DIR_NAMES: frozenset[str] = frozenset({
        ".git", ".hg", ".svn", "node_modules", ".venv", "venv",
        "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox",
        ".gradle", ".dart_tool", ".next", ".nuxt", ".parcel-cache",
        "site-packages", "$recycle.bin", "system volume information", "windowsapps",
    })

    def __init__(
        self,
        repo: FileRepository,
        permissions: PermissionManager,
        perf: PerformanceConfig | None = None,
    ) -> None:
        self.repo = repo
        self.permissions = permissions
        self.perf = perf or PerformanceConfig()

    def _maybe_throttle(self, step_counter: int) -> None:
        if self.perf.io_throttle_ms > 0 and step_counter % 50 == 0:
            time.sleep(self.perf.io_throttle_ms / 1000.0)
        if self.perf.power_saving_mode and step_counter % 200 == 0:
            time.sleep(0.015)
        if self.perf.pause_when_system_busy and step_counter % 800 == 0:
            try:
                cpu = psutil.cpu_percent(interval=None)
                if cpu > self.perf.max_cpu_percent:
                    time.sleep(0.08)
            except Exception:
                pass

    def scan_root(
        self,
        root_id: int,
        root_path: str,
        *,
        control: ScanControl | None = None,
        on_progress: Callable[[ScanProgress], None] | None = None,
    ) -> ScanSummary:
        ctrl = control or ScanControl()
        root_abs = os.path.abspath(root_path)
        start_t = time.perf_counter()
        summary = ScanSummary(root_id=root_id, root_path=root_abs)

        if not os.path.isdir(root_abs):
            log.warning("Root directory missing: %s", root_abs)
            return summary

        # Tải bản đồ chỉ mục hiện có để thực hiện Incremental Scan O(1)
        existing_map = self.repo.get_root_file_index_map(root_id)
        expected_total = max(len(existing_map), 1)
        self.repo.mark_root_files_missing(root_id)

        visited_dir_ids: set[tuple[int, int]] = set()
        root_id_tuple = get_dir_identity(root_abs)
        if root_id_tuple is not None:
            visited_dir_ids.add(root_id_tuple)

        dir_queue: deque[str] = deque([root_abs])
        upsert_batch: list[dict] = []
        present_ids_batch: list[int] = []
        progress = ScanProgress(root_path=root_abs)
        last_report_t = start_t
        step_counter = 0

        while dir_queue:
            if not ctrl.wait_if_paused():
                summary.cancelled = True
                progress.phase = "cancelled"
                if on_progress:
                    on_progress(progress)
                break

            curr_dir = dir_queue.popleft()
            progress.current_dir = curr_dir

            # Kiểm tra quyền đọc thư mục
            read_dec = self.permissions.check_read_access(curr_dir)
            if not read_dec.allowed:
                progress.skipped_protected += 1
                continue

            in_dev_project, _ = self.permissions.is_inside_dev_project(curr_dir)
            in_cloud = self.permissions.is_cloud_sync_path(curr_dir)
            dir_protected = in_dev_project or in_cloud

            try:
                with os.scandir(curr_dir) as entries:
                    for entry in entries:
                        if ctrl.is_cancelled:
                            break
                        step_counter += 1
                        self._maybe_throttle(step_counter)

                        entry_path = entry.path

                        # Kiểm tra symlink / junction tuyệt đối không theo ra ngoài hoặc tạo vòng lặp
                        if is_reparse_point(entry_path):
                            summary.skipped_symlinks += 1
                            continue

                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if entry.name.lower() in self._FAST_SKIP_DIR_NAMES:
                                    progress.skipped_protected += 1
                                    continue
                                d_ident = get_dir_identity(entry_path)
                                if d_ident is not None:
                                    if d_ident in visited_dir_ids:
                                        summary.skipped_symlinks += 1
                                        continue
                                    visited_dir_ids.add(d_ident)
                                if self.permissions.check_read_access(entry_path).allowed:
                                    dir_queue.append(entry_path)
                                else:
                                    progress.skipped_protected += 1
                                continue

                            if not entry.is_file(follow_symlinks=False):
                                continue

                            st = entry.stat(follow_symlinks=False)
                        except PermissionError:
                            summary.access_errors += 1
                            progress.access_errors += 1
                            continue
                        except OSError:
                            summary.access_errors += 1
                            progress.access_errors += 1
                            continue

                        summary.total_scanned += 1
                        progress.scanned_files = summary.total_scanned

                        prev = existing_map.get(entry_path)
                        if prev is not None and prev[1] == st.st_size and prev[2] == st.st_mtime_ns:
                            # File không thay đổi -> bỏ qua trích xuất lại (Incremental Scan)
                            present_ids_batch.append(prev[0])
                            summary.unchanged_skipped += 1
                            progress.unchanged_skipped = summary.unchanged_skipped
                        else:
                            name = entry.name
                            stem, ext = os.path.splitext(name)
                            ext_low = ext.lower()
                            file_index = f"{st.st_dev}:{st.st_ino}" if st.st_ino else ""
                            upsert_batch.append(
                                {
                                    "root_id": root_id,
                                    "path": entry_path,
                                    "parent_dir": curr_dir,
                                    "name": name,
                                    "stem": stem,
                                    "extension": ext_low,
                                    "category": classify_extension(ext_low),
                                    "size_bytes": int(st.st_size),
                                    "mtime_ns": int(st.st_mtime_ns),
                                    "ctime_ns": int(st.st_ctime_ns),
                                    "atime_ns": int(st.st_atime_ns),
                                    "file_index": file_index,
                                    "hardlink_count": int(getattr(st, "st_nlink", 1) or 1),
                                    "is_protected": dir_protected,
                                }
                            )
                            summary.new_or_updated += 1
                            progress.new_or_updated = summary.new_or_updated

                        if len(upsert_batch) >= self.BATCH_SIZE:
                            ids = self.repo.upsert_files_batch(upsert_batch)
                            summary.changed_file_ids.extend(ids)
                            upsert_batch.clear()

                        if len(present_ids_batch) >= self.BATCH_SIZE * 2:
                            self.repo.mark_files_present(present_ids_batch)
                            present_ids_batch.clear()

                        now_t = time.perf_counter()
                        if on_progress and (now_t - last_report_t) >= 0.12:
                            elapsed = max(now_t - start_t, 0.001)
                            progress.elapsed_sec = elapsed
                            progress.files_per_sec = summary.total_scanned / elapsed
                            if len(existing_map) > 20 and summary.total_scanned < expected_total:
                                rem = max(expected_total - summary.total_scanned, 0)
                                progress.eta_sec = rem / max(progress.files_per_sec, 1.0)
                            else:
                                progress.eta_sec = None
                            on_progress(progress)
                            last_report_t = now_t

            except PermissionError:
                summary.access_errors += 1
                progress.access_errors += 1
            except OSError:
                summary.access_errors += 1
                progress.access_errors += 1

        # Ghi phần lô còn lại
        if upsert_batch:
            ids = self.repo.upsert_files_batch(upsert_batch)
            summary.changed_file_ids.extend(ids)
        if present_ids_batch:
            self.repo.mark_files_present(present_ids_batch)

        if not summary.cancelled:
            progress.phase = "purging"
            if on_progress:
                on_progress(progress)
            summary.removed_files = self.repo.purge_missing_files(root_id)
            progress.removed_files = summary.removed_files
            self.repo.rebuild_fts_missing()
            self.repo.touch_root_scan_time(root_id)

        summary.duration_sec = time.perf_counter() - start_t
        progress.elapsed_sec = summary.duration_sec
        progress.files_per_sec = summary.total_scanned / max(summary.duration_sec, 0.001)
        progress.eta_sec = 0.0
        progress.phase = "cancelled" if summary.cancelled else "done"
        if on_progress:
            on_progress(progress)

        log.info(
            "Scan '%s' done in %.2fs: total=%d new/upd=%d unchanged=%d removed=%d symlinks_skipped=%d errs=%d",
            root_abs,
            summary.duration_sec,
            summary.total_scanned,
            summary.new_or_updated,
            summary.unchanged_skipped,
            summary.removed_files,
            summary.skipped_symlinks,
            summary.access_errors,
        )
        return summary
