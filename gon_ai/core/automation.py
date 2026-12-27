"""AutomationEngine — Theo dõi thư mục thời gian thực (Watchdog), chờ tải hoàn tất, 3 chế độ và bảo vệ pin/CPU."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Callable

import psutil
from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from gon_ai.ai.classifier import SmartOrganizeEngine
from gon_ai.config.logging_setup import get_logger
from gon_ai.config.settings import AIConfig, AutomationConfig, PerformanceConfig
from gon_ai.constants import PARTIAL_DOWNLOAD_EXTS, TEMP_EXTS, format_size
from gon_ai.core.indexer import FileIndexer
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import is_file_locked
from gon_ai.security.permissions import PermissionManager
from gon_ai.transactions.manager import PlannedOperation, TransactionManager

log = get_logger("automation")


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_byte),
        ("BatteryFlag", ctypes.c_byte),
        ("BatteryLifePercent", ctypes.c_byte),
        ("SystemStatusFlag", ctypes.c_byte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


@dataclass
class SystemPowerHealth:
    on_battery: bool = False
    battery_percent: int | None = None
    cpu_percent: float = 0.0
    ram_percent: float = 0.0
    should_pause_heavy: bool = False
    pause_reason: str = ""


def inspect_system_health(perf: PerformanceConfig) -> SystemPowerHealth:
    """Kiểm tra trạng thái CPU, RAM và pin laptop Windows để tạm dừng tác vụ nặng khi cần."""
    health = SystemPowerHealth()
    try:
        health.cpu_percent = float(psutil.cpu_percent(interval=None))
        health.ram_percent = float(psutil.virtual_memory().percent)
    except Exception:
        pass

    if sys.platform == "win32":
        try:
            st = _SYSTEM_POWER_STATUS()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                # ACLineStatus: 0 = Offline (pin), 1 = Online (sạc), 255 = Unknown
                if st.ACLineStatus == 0:
                    health.on_battery = True
                if st.BatteryLifePercent <= 100:
                    health.battery_percent = int(st.BatteryLifePercent)
        except Exception:
            pass

    if perf.pause_on_low_battery and health.on_battery and health.battery_percent is not None:
        if health.battery_percent <= perf.low_battery_threshold:
            health.should_pause_heavy = True
            health.pause_reason = f"Tạm dừng tác vụ nặng vì laptop yếu pin ({health.battery_percent}%)."
            return health

    if perf.pause_when_system_busy:
        if health.cpu_percent >= perf.max_cpu_percent:
            health.should_pause_heavy = True
            health.pause_reason = f"Tạm dừng tác vụ nặng vì CPU đang cao ({health.cpu_percent:.0f}%)."
            return health
        if health.ram_percent >= perf.max_ram_percent:
            health.should_pause_heavy = True
            health.pause_reason = f"Tạm dừng tác vụ nặng vì RAM đang cao ({health.ram_percent:.0f}%)."
            return health

    return health


def wait_until_file_ready(path: str, settle_seconds: float = 2.0, timeout_seconds: float = 30.0) -> bool:
    """Chờ file tải xong hoàn toàn (kích thước ổn định) và không còn bị tiến trình khác khóa."""
    deadline = time.monotonic() + timeout_seconds
    last_size = -1
    stable_since = None

    while time.monotonic() < deadline:
        if not os.path.isfile(path):
            return False
        ext = os.path.splitext(path)[1].lower()
        if ext in PARTIAL_DOWNLOAD_EXTS:
            time.sleep(0.5)
            continue
        try:
            sz = os.path.getsize(path)
        except OSError:
            time.sleep(0.4)
            continue

        locked = is_file_locked(path)
        if not locked and sz == last_size:
            if stable_since is None:
                stable_since = time.monotonic()
            if (time.monotonic() - stable_since) >= settle_seconds:
                return True
        else:
            last_size = sz
            stable_since = None
        time.sleep(0.35)
    return False


class _RootWatchHandler(FileSystemEventHandler):
    def __init__(self, root_id: int, root_path: str, event_queue: queue.Queue) -> None:
        super().__init__()
        self.root_id = root_id
        self.root_path = root_path
        self.event_queue = event_queue

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory:
            self.event_queue.put((self.root_id, self.root_path, event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        if not event.is_directory and getattr(event, "dest_path", None):
            self.event_queue.put((self.root_id, self.root_path, event.dest_path))


class AutomationEngine:
    """Động cơ tự động hóa thời gian thực + lịch quét + báo cáo hằng tuần.

    3 chế độ hoạt động:
    1. `manual` (Thủ công): Chỉ theo dõi nhẹ, không tự phân loại.
    2. `semi_auto` (Bán tự động — MẶC ĐỊNH): Phân tích nội dung file mới và gửi đề xuất chờ người dùng duyệt.
    3. `auto` (Tự động): Tự phân loại file mới khi độ tin cậy >= ngưỡng trong phạm vi được phép;
       TUYỆT ĐỐI KHÔNG tự động xóa tài liệu hoặc xử lý tệp chưa chắc chắn / tệp bảo vệ.
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        permissions: PermissionManager,
        indexer: FileIndexer,
        organizer: SmartOrganizeEngine,
        txn_manager: TransactionManager,
        auto_cfg: AutomationConfig,
        perf_cfg: PerformanceConfig,
        ai_cfg: AIConfig,
        on_event: Callable[[dict], None] | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.permissions = permissions
        self.indexer = indexer
        self.organizer = organizer
        self.txn_manager = txn_manager
        self.auto_cfg = auto_cfg
        self.perf_cfg = perf_cfg
        self.ai_cfg = ai_cfg
        self.on_event = on_event

        self._observer: Observer | None = None
        self._queue: queue.Queue[tuple[int, str, str]] = queue.Queue()
        self._stop_event = threading.Event()
        self._paused = False
        self._worker_thread: threading.Thread | None = None
        self._recent_paths: dict[str, float] = {}

    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()

    @property
    def is_paused(self) -> bool:
        return self._paused

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self._record_event(
            "system",
            "",
            "Đã tạm dừng tự động hóa." if paused else "Đã tiếp tục tự động hóa.",
            "info",
        )

    def start(self) -> None:
        if self.is_running or not self.auto_cfg.realtime_watch:
            return
        self._stop_event.clear()
        obs = Observer()
        watched_count = 0
        for root in self.repo.list_roots():
            if not root.get("watch_enabled"):
                continue
            rpath = root["path"]
            if os.path.isdir(rpath) and not self.permissions.is_system_protected(rpath):
                try:
                    handler = _RootWatchHandler(int(root["id"]), rpath, self._queue)
                    obs.schedule(handler, rpath, recursive=True)
                    watched_count += 1
                except Exception as exc:
                    log.warning("Could not watch '%s': %s", rpath, exc)

        if watched_count == 0:
            return

        obs.daemon = True
        obs.start()
        self._observer = obs

        self._worker_thread = threading.Thread(target=self._process_loop, name="GonAI-Automation", daemon=True)
        self._worker_thread.start()
        log.info("AutomationEngine started watching %d roots.", watched_count)

    def stop(self) -> None:
        self._stop_event.set()
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=3.0)
            except Exception:
                pass
            self._observer = None

    def restart(self) -> None:
        self.stop()
        self.start()

    def _record_event(self, event_type: str, file_path: str, detail: str, status: str = "info") -> dict:
        eid = self.db.execute(
            "INSERT INTO automation_events(event_type, file_path, detail, status) VALUES (?, ?, ?, ?)",
            (event_type, file_path, detail, status),
        )
        ev = {
            "id": eid,
            "event_type": event_type,
            "file_path": file_path,
            "detail": detail,
            "status": status,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        if self.on_event:
            try:
                self.on_event(ev)
            except Exception:
                pass
        return ev

    def list_events(self, limit: int = 80) -> list[dict]:
        return self.db.query_all("SELECT * FROM automation_events ORDER BY id DESC LIMIT ?", (limit,))

    def _process_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                root_id, root_path, file_path = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            if self._paused:
                continue

            # Chống xử lý lặp cùng 1 file trong 5 giây
            norm = os.path.normcase(os.path.abspath(file_path))
            now = time.monotonic()
            if norm in self._recent_paths and (now - self._recent_paths[norm]) < 5.0:
                continue
            self._recent_paths[norm] = now

            ext = os.path.splitext(file_path)[1].lower()
            if ext in PARTIAL_DOWNLOAD_EXTS or ext in TEMP_EXTS:
                continue

            # Kiểm tra CPU / Pin trước khi chạy phân tích nặng
            health = inspect_system_health(self.perf_cfg)
            if health.should_pause_heavy:
                self._record_event("throttled", file_path, health.pause_reason, "warning")
                continue

            self.handle_incoming_file(root_id, root_path, file_path)

    def handle_incoming_file(self, root_id: int, root_path: str, file_path: str) -> dict | None:
        """Xử lý an toàn một tệp mới phát hiện: chờ tải xong -> hết khóa -> đọc hiểu -> hành động theo chế độ."""
        ready = wait_until_file_ready(file_path, settle_seconds=self.auto_cfg.settle_seconds, timeout_seconds=15.0)
        if not ready:
            return None

        dec = self.permissions.check_mutation_access(file_path)
        root_row = self.db.query_one("SELECT automation_mode FROM managed_roots WHERE id = ?", (root_id,))
        mode = (root_row["automation_mode"] if root_row else self.auto_cfg.default_mode) or "semi_auto"

        # Lập chỉ mục và phân tích nội dung file mới
        fid = self.indexer.index_single_file(root_id, file_path, run_ocr=self.ai_cfg.enable_ocr, use_llm=False)
        if not fid:
            return None

        frow = self.repo.get_file_by_id(fid)
        if not frow:
            return None

        if mode == "manual":
            return self._record_event(
                "indexed",
                file_path,
                f"Đã lập chỉ mục tệp mới '{frow['name']}' (Chế độ Thủ công — chưa di chuyển).",
                "info",
            )

        if not dec.allowed:
            return self._record_event(
                "protected",
                file_path,
                f"Tệp '{frow['name']}' nằm trong vùng được bảo vệ ({dec.message}).",
                "info",
            )

        # Suy luận đích đến tối ưu cho file mới bằng não AI v2 (HabitLearner + k-NN + Ollama LLM)
        decision = self.organizer.classify_incoming_file(
            frow,
            root_path,
            rename_generic=True,
            use_llm=True,
        )
        rel_folder = decision.rel_folder
        new_name = decision.new_name
        conf = decision.confidence
        reason = decision.reason
        dest_path = os.path.join(root_path, rel_folder, new_name)

        # Chế độ Bán tự động (Mặc định) hoặc độ tin cậy chưa đủ ngưỡng -> chỉ đề xuất!
        if mode == "semi_auto" or conf < self.ai_cfg.auto_classify_confidence:
            msg = (
                f"Đề xuất sắp xếp '{frow['name']}' -> '{rel_folder}\\{new_name}' "
                f"(tin cậy {int(conf * 100)}% — {reason}). Chờ bạn xác nhận."
            )
            self.repo.add_notification("Đề xuất phân loại tệp mới", msg, "info")
            return self._record_event("suggestion", file_path, msg, "pending")

        # Chế độ Tự động (CHỈ di chuyển/đổi tên trong phạm vi root, KHÔNG BAO GIỜ tự xóa!)
        if os.path.normcase(os.path.abspath(dest_path)) == os.path.normcase(os.path.abspath(file_path)):
            return self._record_event("auto_skip", file_path, f"'{frow['name']}' đã ở đúng vị trí.", "info")

        op = PlannedOperation(
            action="move",
            old_path=file_path,
            new_path=dest_path,
            expected_size=int(frow["size_bytes"]),
            expected_mtime_ns=int(frow["mtime_ns"]),
            reason=reason,
        )
        res = self.txn_manager.execute_batch(
            "auto_organize",
            f"Tự động phân loại '{frow['name']}'",
            [op],
            mark_classified=True,
        )
        if res.succeeded == 1:
            msg = f"Đã tự động phân loại '{frow['name']}' -> '{rel_folder}\\{new_name}' (Có thể Hoàn tác trong Lịch sử)."
            self.repo.add_notification("Đã tự động sắp xếp tệp mới", msg, "success")
            return self._record_event("auto_moved", dest_path, msg, "success")
        return self._record_event("auto_failed", file_path, "; ".join(res.errors), "warning")

    def generate_weekly_summary_report(self) -> dict:
        """Tạo báo cáo tổng hợp hằng tuần dựa trên số liệu thực tế trong DB."""
        metrics = self.repo.get_dashboard_metrics()
        recent_txns = self.db.query_one(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(bytes_reclaimed), 0) AS reclaimed
            FROM transactions
            WHERE status = 'COMPLETED' AND created_at >= datetime('now', '-7 days', 'localtime')
            """
        ) or {}
        report = {
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "total_indexed_files": metrics["total_files"],
            "ai_processed_files": metrics["ai_processed_files"],
            "unclassified_files": metrics["unclassified_files"],
            "duplicate_reclaimable": format_size(metrics["duplicate_reclaimable_bytes"]),
            "junk_reclaimable": format_size(metrics["junk_reclaimable_bytes"]),
            "weekly_transactions": int(recent_txns.get("cnt", 0)),
            "weekly_reclaimed": format_size(int(recent_txns.get("reclaimed", 0))),
        }
        summary_msg = (
            f"Báo cáo tuần: {report['total_indexed_files']} tệp đã lập chỉ mục, "
            f"{report['unclassified_files']} tệp chờ phân loại, "
            f"có thể giải phóng {format_size(metrics['dedup_reclaimable_bytes'])}, "
            f"đã giải phóng {report['weekly_reclaimed']} tuần qua."
        )
        self._record_event("weekly_report", "", summary_msg, "info")
        self.repo.add_notification("Báo cáo tổng hợp tuần", summary_msg, "info")
        report["summary_text"] = summary_msg
        return report
