"""PetAutopilotEngine — Bộ não tự chủ cho linh thú 'Bé Gọn' tự quét, phân loại, đặt tên và dọn rác Nhóm 1 an toàn."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import os
from pathlib import Path
import threading
import time
from typing import Callable

from gon_ai.ai.classifier import SmartOrganizeEngine
from gon_ai.config.logging_setup import get_logger
from gon_ai.config.settings import AIConfig, PerformanceConfig, PetAutopilotConfig
from gon_ai.constants import format_size
from gon_ai.core.automation import inspect_system_health
from gon_ai.core.duplicate_detector import DuplicateDetector
from gon_ai.core.indexer import FileIndexer
from gon_ai.core.junk_detector import JunkDetector
from gon_ai.core.storage_analyzer import StorageAnalyzer
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.permissions import PermissionManager
from gon_ai.transactions.manager import PlannedOperation, TransactionManager

log = get_logger("pet.autopilot")


class PetMood(str, Enum):
    IDLE = "idle"
    PATROLLING = "patrolling"
    ORGANIZING = "organizing"
    CLEANING = "cleaning"
    SLEEPING = "sleeping"
    HAPPY = "happy"
    ALERT = "alert"


@dataclass
class PetStatusUpdate:
    mood: PetMood
    message: str
    detail: str = ""
    undo_txn_id: int | None = None
    needs_folder_setup: bool = False
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))


@dataclass
class PatrolSummary:
    scanned_files: int = 0
    organized_files: int = 0
    cleaned_junk_items: int = 0
    cleaned_dup_items: int = 0
    reclaimed_bytes: int = 0
    last_undo_txn_id: int | None = None
    slept_reason: str = ""
    message: str = ""


def discover_safe_personal_folders(permissions: PermissionManager) -> list[tuple[str, str]]:
    """Tự động tìm các thư mục cá nhân phổ biến an toàn (Downloads, Documents, Desktop) KHÔNG thuộc OneDrive/Hệ thống."""
    home = Path.home()
    candidates = [
        ("Downloads", home / "Downloads"),
        ("Documents", home / "Documents"),
        ("Desktop", home / "Desktop"),
    ]
    safe: list[tuple[str, str]] = []
    for label, p in candidates:
        if not p.is_dir():
            continue
        if not permissions.validate_root_addition(p).allowed:
            continue
        if permissions.is_cloud_sync_path(p):
            continue
        safe.append((label, str(p)))
    return safe


class PetAutopilotEngine:
    """Động cơ tự chủ chạy nền cho Bé Gọn — người dùng không cần thao tác thủ công.

    Nguyên tắc an toàn tuyệt đối (không thể vượt qua ngay cả trong chế độ tự chủ):
    1. KHÔNG BAO GIỜ chạm C:\\Windows, Program Files, ProgramData, Registry, Cloud Sync (OneDrive/Google Drive) hay bên trong dự án Git/Code.
    2. KHÔNG BAO GIỜ xóa vĩnh viễn: chỉ chuyển rác Nhóm 1 đã xác minh (.tmp hết hạn, tải gián đoạn, 0-byte vô nghĩa, thư mục trống) vào Windows Recycle Bin.
    3. KHÔNG BAO GIỜ tự xóa tài liệu người dùng, tệp tương tự, hoặc bản cuối cùng của nhóm trùng lặp.
    4. Mọi thao tác đều đi qua TransactionManager -> có nhật ký và Hoàn tác (Undo) 1 chạm ngay trên Bé Gọn.
    5. Tự đi ngủ khi CPU/RAM cao hoặc laptop yếu pin (<= 20%).
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        permissions: PermissionManager,
        indexer: FileIndexer,
        organizer: SmartOrganizeEngine,
        dup_detector: DuplicateDetector,
        junk_detector: JunkDetector,
        storage_analyzer: StorageAnalyzer,
        txn_manager: TransactionManager,
        pet_cfg: PetAutopilotConfig,
        perf_cfg: PerformanceConfig,
        ai_cfg: AIConfig,
        on_status: Callable[[PetStatusUpdate], None] | None = None,
        on_cycle_finished: Callable[[PatrolSummary], None] | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.permissions = permissions
        self.indexer = indexer
        self.organizer = organizer
        self.dup_detector = dup_detector
        self.junk_detector = junk_detector
        self.storage_analyzer = storage_analyzer
        self.txn_manager = txn_manager
        self.pet_cfg = pet_cfg
        self.perf_cfg = perf_cfg
        self.ai_cfg = ai_cfg
        self.on_status = on_status
        self.on_cycle_finished = on_cycle_finished

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._patrol_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._paused = False
        self.current_status = PetStatusUpdate(
            mood=PetMood.IDLE,
            message=f"{self.pet_cfg.pet_name} đang sẵn sàng chăm sóc dữ liệu cho bạn!",
        )
        self.last_undo_txn_id: int | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_paused(self) -> bool:
        return self._paused

    def _emit(self, mood: PetMood, message: str, *, detail: str = "", undo_txn_id: int | None = None, needs_folder_setup: bool = False) -> None:
        upd = PetStatusUpdate(
            mood=mood,
            message=message,
            detail=detail,
            undo_txn_id=undo_txn_id,
            needs_folder_setup=needs_folder_setup,
        )
        self.current_status = upd
        if undo_txn_id:
            self.last_undo_txn_id = undo_txn_id
        if self.on_status:
            try:
                self.on_status(upd)
            except Exception:
                pass

    def start(self) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="GonAI-PetAutopilot", daemon=True)
        self._thread.start()
        log.info("PetAutopilotEngine started (enabled=%s, interval=%dm)", self.pet_cfg.enabled, self.pet_cfg.patrol_interval_minutes)

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.5)
            self._thread = None

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        if paused:
            self._emit(PetMood.SLEEPING, f"{self.pet_cfg.pet_name} đang ngủ ngoan… nhấn vào để đánh thức nhé.")
        else:
            self._emit(PetMood.HAPPY, f"{self.pet_cfg.pet_name} đã thức dậy và tiếp tục canh gác!")
            self.trigger_patrol_now()

    def trigger_patrol_now(self) -> None:
        """Đánh thức Bé Gọn đi tuần & dọn gọn ngay lập tức."""
        self._paused = False
        self._wake_event.set()

    def _loop(self) -> None:
        # Chờ hết 1 chu kỳ hoặc khi người dùng bấm 'Đi tuần ngay' (Cổng lọc tức thì xử lý ngay tệp mới mà không cần chờ)
        wait_sec = max(60, int(self.pet_cfg.patrol_interval_minutes) * 60)
        while not self._stop_event.is_set():
            self._wake_event.clear()
            woken = self._wake_event.wait(timeout=wait_sec)
            if self._stop_event.is_set():
                break
            if self.pet_cfg.enabled and not self._paused:
                try:
                    self.run_patrol_cycle()
                except Exception as exc:
                    log.warning("Pet patrol cycle error: %s", exc)
                    self._emit(PetMood.ALERT, f"{self.pet_cfg.pet_name} gặp trục trặc nhỏ: {exc}")
            wait_sec = max(60, int(self.pet_cfg.patrol_interval_minutes) * 60)

    def run_patrol_cycle(self, *, ignore_health_guard: bool = False) -> PatrolSummary:
        """Thực hiện 1 chu kỳ chăm sóc tự động trọn gói: Quét -> Sắp xếp -> Đặt tên -> Dọn rác Nhóm 1 -> Snapshot."""
        summary = PatrolSummary()
        if not self._patrol_lock.acquire(blocking=False):
            summary.message = f"{self.pet_cfg.pet_name} đang làm việc rồi, chờ chút nhé!"
            return summary

        try:
            name = self.pet_cfg.pet_name
            roots = self.repo.list_roots()
            if not roots:
                msg = f"Chào bạn! Chọn 1 chạm để {name} tự quản lý Downloads/Tài liệu và lo hết mọi việc nhé."
                summary.message = msg
                self._emit(PetMood.IDLE, msg, needs_folder_setup=True)
                return summary

            if not ignore_health_guard:
                health = inspect_system_health(self.perf_cfg)
                if health.should_pause_heavy:
                    summary.slept_reason = health.pause_reason
                    summary.message = f"{name} tạm ngủ để máy chạy mượt ({health.pause_reason})"
                    self._emit(PetMood.SLEEPING, summary.message)
                    return summary

            # Bước 1: Quét gia tăng & đọc hiểu tệp mới/thay đổi
            self._emit(PetMood.PATROLLING, f"{name} đang đi tuần kiểm tra tệp mới trong {len(roots)} thư mục…")
            for r in roots:
                if self._stop_event.is_set():
                    return summary
                scan_res = self.indexer.index_root(
                    int(r["id"]),
                    r["path"],
                    run_ocr=self.ai_cfg.enable_ocr,
                    use_llm=False,
                )
                summary.scanned_files += scan_res.total_scanned

            # Bước 2: Dọn RÁC NHÓM 1 ĐÃ XÁC MINH TRƯỚC (không để tệp rác bị xếp nhầm vào thư mục tài liệu!)
            self._emit(PetMood.CLEANING, f"{name} đang kiểm tra và quét rác Nhóm 1 an toàn…")
            self.dup_detector.scan_all()
            findings = self.junk_detector.analyze()

            if self.pet_cfg.auto_clean_tier1_junk_to_bin:
                safe_tier1_cats = {"interrupted_download", "expired_temp", "zero_byte", "empty_folder"}
                junk_ops: list[PlannedOperation] = []
                for f in findings:
                    if f.tier != 1 or f.is_ignored:
                        continue
                    if f.category not in safe_tier1_cats:
                        continue
                    if not os.path.exists(f.target_path):
                        continue
                    junk_ops.append(
                        PlannedOperation(
                            action="trash",
                            old_path=f.target_path,
                            expected_size=f.size_bytes if not f.is_dir else None,
                            reason=f"{name} tự dọn rác Nhóm 1: {f.reason}",
                        )
                    )
                if junk_ops:
                    j_res = self.txn_manager.execute_batch(
                        "pet_cleanup",
                        f"{name} tự dọn {len(junk_ops)} tệp rác Nhóm 1 vào Thùng rác Windows",
                        junk_ops,
                    )
                    summary.cleaned_junk_items += j_res.succeeded
                    summary.reclaimed_bytes += j_res.bytes_reclaimed

            # Bước 3: Tự động phân loại & đặt tên gọn gàng các tệp đủ độ tin cậy
            if self.pet_cfg.auto_organize_files:
                self._emit(PetMood.ORGANIZING, f"{name} đang đọc nội dung và sắp xếp tệp gọn gàng…")
                min_conf = float(self.pet_cfg.autopilot_confidence)
                for r in roots:
                    if self._stop_event.is_set():
                        return summary
                    plan = self.organizer.build_plan(
                        int(r["id"]),
                        rename_generic_files=self.pet_cfg.auto_rename_generic,
                        only_unclassified=False,
                    )
                    ops: list[PlannedOperation] = []
                    for item in plan.items:
                        if item.action == "keep":
                            continue
                        if item.confidence < min_conf:
                            continue
                        if not os.path.exists(item.old_path):
                            continue
                        ops.append(
                            PlannedOperation(
                                action="rename" if item.action == "rename" else "move",
                                old_path=item.old_path,
                                new_path=item.new_path,
                                expected_size=item.size_bytes,
                                expected_mtime_ns=item.mtime_ns,
                                reason=f"{name} tự sắp xếp: {item.reason}",
                            )
                        )
                    if ops:
                        exec_res = self.txn_manager.execute_batch(
                            "pet_organize",
                            f"{name} tự động sắp xếp {len(ops)} tệp trong '{r['display_name']}'",
                            ops,
                            mark_classified=True,
                        )
                        summary.organized_files += exec_res.succeeded
                        if exec_res.succeeded > 0:
                            summary.last_undo_txn_id = exec_res.transaction_id

            # Bước 4 (Tùy chọn người dùng bật): Tự dọn bản sao trùng SHA-256 dư thừa (luôn giữ lại ít nhất 1 bản chính!)
            if self.pet_cfg.auto_dedup_exact_to_bin:
                dup_ops: list[PlannedOperation] = []
                for grp in self.dup_detector.list_groups("exact"):
                    if len(grp.members) < 2:
                        continue
                    # Đảm bảo chắc chắn có ít nhất 1 bản được giữ lại
                    kept = [m for m in grp.members if m.is_recommended_keep]
                    if not kept:
                        continue
                    for m in grp.members:
                        if m.is_recommended_keep or m.is_hardlink_shared:
                            continue
                        if not os.path.exists(m.path):
                            continue
                        if not self.permissions.check_mutation_access(m.path).allowed:
                            continue
                        dup_ops.append(
                            PlannedOperation(
                                action="trash",
                                old_path=m.path,
                                expected_size=m.size_bytes,
                                expected_mtime_ns=m.mtime_ns,
                                reason=f"{name} tự dọn bản trùng SHA-256 (giữ bản chính)",
                            )
                        )
                if dup_ops:
                    d_res = self.txn_manager.execute_batch(
                        "pet_dedup",
                        f"{name} tự dọn {len(dup_ops)} bản sao trùng hoàn toàn vào Thùng rác",
                        dup_ops,
                    )
                    summary.cleaned_dup_items += d_res.succeeded
                    summary.reclaimed_bytes += d_res.bytes_reclaimed

            # Cập nhật lại rác/trùng & ghi ảnh chụp dung lượng
            if summary.cleaned_junk_items > 0 or summary.cleaned_dup_items > 0 or summary.organized_files > 0:
                self.dup_detector.scan_all()
                self.junk_detector.analyze()
            self.storage_analyzer.record_snapshot()

            # Tổng hợp báo cáo thân thiện
            actions_done: list[str] = []
            if summary.organized_files > 0:
                actions_done.append(f"sắp xếp {summary.organized_files} tệp")
            if summary.cleaned_junk_items > 0:
                actions_done.append(f"dọn {summary.cleaned_junk_items} mục rác Nhóm 1")
            if summary.cleaned_dup_items > 0:
                actions_done.append(f"dọn {summary.cleaned_dup_items} bản trùng")

            if actions_done:
                rec_str = f" (giải phóng {format_size(summary.reclaimed_bytes)})" if summary.reclaimed_bytes > 0 else ""
                msg = f"{name} vừa tự {', '.join(actions_done)}{rec_str} rồi nè!"
                self.db.execute(
                    "INSERT INTO automation_events(event_type, file_path, detail, status) VALUES ('pet_patrol', '', ?, 'success')",
                    (msg,),
                )
                self.repo.add_notification(f"{name} vừa chăm sóc máy xong", msg, "success")
                self._emit(PetMood.HAPPY, msg, undo_txn_id=summary.last_undo_txn_id)
            else:
                msg = f"Mọi thứ đều gọn gàng rồi! ({summary.scanned_files} tệp an toàn — {name} vẫn đang canh gác)"
                self._emit(PetMood.IDLE, msg)

            summary.message = msg
            if self.on_cycle_finished:
                try:
                    self.on_cycle_finished(summary)
                except Exception:
                    pass
            return summary
        finally:
            self._patrol_lock.release()
