"""AppController & Async Workers — Kết nối toàn bộ dịch vụ lõi với giao diện PySide6 ngoài UI Thread."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from gon_ai.ai.assistant import ConversationalAssistant
from gon_ai.ai.classifier import SmartOrganizeEngine
from gon_ai.ai.embeddings import SemanticSearchEngine
from gon_ai.ai.provider import AIProviderManager
from gon_ai.config.logging_setup import get_logger
from gon_ai.config.settings import SettingsManager
from gon_ai.core.automation import AutomationEngine
from gon_ai.core.demo_workspace import create_demo_workspace
from gon_ai.core.duplicate_detector import DuplicateDetector
from gon_ai.core.extractor import ContentExtractor
from gon_ai.core.gatekeeper import (
    GateInterceptResult,
    InstantGatekeeper,
    discover_default_gate_folders,
    get_default_inbox_dir,
    register_windows_sendto_shortcut,
)
from gon_ai.core.indexer import FileIndexer, IndexProgress
from gon_ai.core.junk_detector import JunkDetector
from gon_ai.core.learning import HabitLearner
from gon_ai.core.ocr_engine import OCREngine
from gon_ai.core.pet_autopilot import (
    PetAutopilotEngine,
    PetMood,
    PetStatusUpdate,
    discover_safe_personal_folders,
)
from gon_ai.core.scanner import FileScanner, ScanControl
from gon_ai.core.storage_analyzer import StorageAnalyzer
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.permissions import PermissionManager
from gon_ai.transactions.manager import PlannedOperation, TransactionManager
from gon_ai.transactions.recovery import RecoveryManager, RecoveryReport
from gon_ai.ui.design_system import ThemePalette, resolve_palette

log = get_logger("ui.controller")


class WorkerSignals(QObject):
    finished = Signal(object)
    error = Signal(str)
    progress = Signal(object)


class FunctionWorker(QRunnable):
    """Thực thi tác vụ nặng (quét, OCR, hash, AI, giao dịch) ngoài UI Thread."""

    def __init__(self, fn: Callable, *args, **kwargs) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()

    def run(self) -> None:
        try:
            result = self.fn(*self.args, **self.kwargs)
            self.signals.finished.emit(result)
        except Exception as exc:
            log.error("Worker exception: %s\n%s", exc, traceback.format_exc())
            self.signals.error.emit(str(exc))


class AppController(QObject):
    """Trung tâm điều phối dịch vụ & tín hiệu trạng thái cho toàn ứng dụng GỌN AI."""

    data_changed = Signal()
    file_selected = Signal(object)  # file_id (int) or file dict
    navigate_requested = Signal(str)
    search_requested = Signal(str)
    toast_requested = Signal(str, str, object)  # message, level, optional undo_txn_id
    scan_progress_changed = Signal(object)  # IndexProgress or None
    theme_changed = Signal(object)  # ThemePalette
    notifications_changed = Signal()
    ai_status_changed = Signal(object)
    automation_event_received = Signal(object)
    pet_status_changed = Signal(object)
    pet_visibility_changed = Signal(bool)
    gate_intercepted = Signal(object)

    def __init__(self, data_dir: Path | None = None) -> None:
        super().__init__()
        self.settings_mgr = SettingsManager(data_dir=data_dir)
        self.settings = self.settings_mgr.settings
        self.db = DatabaseManager(self.settings_mgr.data_dir / "gon_ai.db")
        self.repo = FileRepository(self.db)
        self.permissions = PermissionManager(
            allowed_roots=[r["path"] for r in self.repo.list_roots()],
            excluded_paths=self.settings.excluded_paths,
        )
        self.txn_manager = TransactionManager(self.db, self.repo, self.permissions)
        self.recovery_mgr = RecoveryManager(self.db, self.repo)
        self.ocr = OCREngine(enabled=self.settings.ai.enable_ocr)
        self.extractor = ContentExtractor(
            ocr=self.ocr,
            max_file_mb=self.settings.performance.max_content_extract_mb,
        )
        self.ai_provider = AIProviderManager(
            config=self.settings.ai,
            api_key_getter=self.settings_mgr.get_gemini_api_key,
            openai_key_getter=self.settings_mgr.get_openai_compat_api_key,
        )
        self.search_engine = SemanticSearchEngine(self.db, self.repo)
        self.scanner = FileScanner(self.repo, self.permissions, self.settings.performance)
        self.indexer = FileIndexer(
            self.repo,
            self.scanner,
            self.extractor,
            self.ai_provider,
            self.search_engine,
            self.settings.performance,
        )
        self.organizer = SmartOrganizeEngine(
            self.db,
            self.repo,
            self.permissions,
            self.ai_provider,
            self.settings.naming,
        )
        self.dup_detector = DuplicateDetector(self.db, self.repo, self.search_engine)
        self.junk_detector = JunkDetector(self.db, self.repo, self.permissions, ai_provider=self.ai_provider)
        self.storage_analyzer = StorageAnalyzer(self.db, self.repo)
        self.habit_learner = HabitLearner(self.db)
        self.assistant = ConversationalAssistant(
            self.db,
            self.repo,
            self.search_engine,
            self.organizer,
            self.junk_detector,
            self.dup_detector,
            self.ai_provider,
        )
        self.automation = AutomationEngine(
            db=self.db,
            repo=self.repo,
            permissions=self.permissions,
            indexer=self.indexer,
            organizer=self.organizer,
            txn_manager=self.txn_manager,
            auto_cfg=self.settings.automation,
            perf_cfg=self.settings.performance,
            ai_cfg=self.settings.ai,
            on_event=lambda ev: self.automation_event_received.emit(ev),
        )
        self.pet_engine = PetAutopilotEngine(
            db=self.db,
            repo=self.repo,
            permissions=self.permissions,
            indexer=self.indexer,
            organizer=self.organizer,
            dup_detector=self.dup_detector,
            junk_detector=self.junk_detector,
            storage_analyzer=self.storage_analyzer,
            txn_manager=self.txn_manager,
            pet_cfg=self.settings.pet,
            perf_cfg=self.settings.performance,
            ai_cfg=self.settings.ai,
            on_status=lambda upd: self.pet_status_changed.emit(upd),
            on_cycle_finished=lambda _s: (self.data_changed.emit(), self.notifications_changed.emit()),
        )
        self.gatekeeper = InstantGatekeeper(
            db=self.db,
            repo=self.repo,
            permissions=self.permissions,
            indexer=self.indexer,
            organizer=self.organizer,
            txn_manager=self.txn_manager,
            pet_cfg=self.settings.pet,
            perf_cfg=self.settings.performance,
            ai_cfg=self.settings.ai,
            on_status=lambda upd: self.pet_status_changed.emit(upd),
            on_intercepted=self._on_gate_intercepted,
        )

        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(4, self.settings.performance.max_scan_workers + 2))
        self.active_scan_control: ScanControl | None = None
        self.palette: ThemePalette = resolve_palette(self.settings.theme_mode)
        self._active_workers: set[FunctionWorker] = set()

    def run_async(
        self,
        fn: Callable,
        on_done: Callable[[Any], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> FunctionWorker:
        worker = FunctionWorker(fn)
        self._active_workers.add(worker)

        def _cleanup_done(res):
            self._active_workers.discard(worker)
            if on_done:
                on_done(res)

        def _cleanup_err(msg):
            self._active_workers.discard(worker)
            if on_error:
                on_error(msg)
            else:
                self.toast_requested.emit(f"Đã xảy ra lỗi: {msg}", "danger", None)

        worker.signals.finished.connect(_cleanup_done)
        worker.signals.error.connect(_cleanup_err)
        self.pool.start(worker)
        return worker

    def sync_permissions(self) -> None:
        self.permissions.set_allowed_roots([r["path"] for r in self.repo.list_roots()])
        self.permissions.set_excluded_paths(self.settings.excluded_paths)
        self.permissions.clear_cache()

    def run_startup_recovery(self) -> RecoveryReport:
        report = self.recovery_mgr.recover_all(strategy="reconcile")
        if report.interrupted_batches > 0:
            self.repo.add_notification(
                "Đã phục hồi giao dịch dang dở",
                f"Phát hiện và đồng bộ an toàn {report.interrupted_batches} phiên thao tác bị gián đoạn trước đó.",
                "warning",
            )
            self.notifications_changed.emit()
        return report

    def set_theme_mode(self, mode: str) -> None:
        self.settings.theme_mode = mode
        self.settings_mgr.save()
        self.palette = resolve_palette(mode)
        self.theme_changed.emit(self.palette)

    def toggle_light_dark(self) -> None:
        next_mode = "light" if self.palette.name == "dark" else "dark"
        self.set_theme_mode(next_mode)

    def add_managed_folder(self, folder_path: str, *, is_demo: bool = False) -> tuple[bool, str]:
        dec = self.permissions.validate_root_addition(folder_path)
        if not dec.allowed:
            return False, dec.message
        root_id = self.repo.add_root(
            folder_path,
            automation_mode=self.settings.automation.default_mode,
            is_demo=is_demo,
        )
        self.sync_permissions()
        self.automation.restart()
        self.start_full_scan(root_ids=[root_id])
        return True, f"Đã thêm thư mục '{Path(folder_path).name}' và bắt đầu lập chỉ mục."

    def start_full_scan(self, root_ids: list[int] | None = None, *, include_analysis: bool = True) -> None:
        if self.active_scan_control is not None:
            self.toast_requested.emit("Đang có tác vụ quét chạy nền.", "info", None)
            return

        roots = self.repo.list_roots()
        if root_ids is not None:
            roots = [r for r in roots if int(r["id"]) in root_ids]
        if not roots:
            self.toast_requested.emit("Chưa có thư mục nào được chọn để quét.", "warning", None)
            return

        ctrl = ScanControl()
        self.active_scan_control = ctrl

        def _work():
            total_scanned = 0
            for r in roots:
                if ctrl.is_cancelled:
                    break
                summary = self.indexer.index_root(
                    int(r["id"]),
                    r["path"],
                    run_ocr=self.settings.ai.enable_ocr,
                    use_llm=False,
                    control=ctrl,
                    on_progress=lambda p: self.scan_progress_changed.emit(p),
                )
                total_scanned += summary.total_scanned

            if not ctrl.is_cancelled and include_analysis:
                self.scan_progress_changed.emit(
                    IndexProgress(stage="extract", current=1, total=3, message="Đang phân tích trùng lặp 4 cấp...")
                )
                self.dup_detector.scan_all(control=ctrl)
                self.scan_progress_changed.emit(
                    IndexProgress(stage="extract", current=2, total=3, message="Đang phân tích tệp rác 4 nhóm...")
                )
                self.junk_detector.analyze()
                self.scan_progress_changed.emit(
                    IndexProgress(stage="extract", current=3, total=3, message="Đang ghi ảnh chụp dung lượng...")
                )
                self.storage_analyzer.record_snapshot()
            return total_scanned

        def _done(total_scanned: int):
            was_cancelled = ctrl.is_cancelled
            self.active_scan_control = None
            self.scan_progress_changed.emit(None)
            self.data_changed.emit()
            if was_cancelled:
                self.toast_requested.emit("Đã hủy quá trình quét.", "warning", None)
            else:
                msg = f"Đã hoàn tất quét và phân tích {total_scanned} tệp."
                self.repo.add_notification("Quét dữ liệu hoàn tất", msg, "success")
                self.notifications_changed.emit()
                self.toast_requested.emit(msg, "success", None)

        def _err(err_msg: str):
            self.active_scan_control = None
            self.scan_progress_changed.emit(None)
            self.toast_requested.emit(f"Lỗi khi quét: {err_msg}", "danger", None)

        self.run_async(_work, on_done=_done, on_error=_err)

    def activate_demo_workspace(self) -> None:
        """Tạo và lập chỉ mục không gian Demo hoàn toàn tách biệt (không chạm dữ liệu thật)."""
        def _prep():
            demo_dir = create_demo_workspace()
            return str(demo_dir)

        def _done(demo_path: str):
            self.settings.demo_mode_enabled = True
            self.settings_mgr.save()
            ok, msg = self.add_managed_folder(demo_path, is_demo=True)
            self.toast_requested.emit(msg, "success" if ok else "warning", None)

        self.run_async(_prep, on_done=_done)

    def open_in_explorer(self, path: str) -> None:
        p = os.path.abspath(path)
        if not os.path.exists(p):
            self.toast_requested.emit("Đường dẫn không còn tồn tại trên đĩa.", "warning", None)
            return
        try:
            if sys.platform == "win32":
                if os.path.isdir(p):
                    subprocess.Popen(["explorer", p])
                else:
                    subprocess.Popen(["explorer", f"/select,{p}"])
        except Exception as exc:
            self.toast_requested.emit(f"Không thể mở Windows Explorer: {exc}", "danger", None)

    def open_file_default(self, path: str, file_id: int | None = None) -> None:
        p = os.path.abspath(path)
        if not os.path.exists(p):
            self.toast_requested.emit("Tệp không còn tồn tại.", "warning", None)
            return
        if file_id:
            self.repo.record_file_open(file_id)
            frow = self.repo.get_file_by_id(file_id)
            if frow:
                self.habit_learner.record_file_opened(frow)
        try:
            if sys.platform == "win32":
                os.startfile(p)  # noqa: S606
        except Exception as exc:
            self.toast_requested.emit(f"Không thể mở tệp: {exc}", "danger", None)

    def open_windows_recycle_bin(self) -> None:
        if sys.platform == "win32":
            try:
                subprocess.Popen(["explorer", "shell:RecycleBinFolder"])
            except Exception as exc:
                self.toast_requested.emit(f"Không thể mở Thùng rác Windows: {exc}", "danger", None)

    def undo_latest_action(self) -> None:
        res = self.txn_manager.undo_latest()
        if res is None:
            self.toast_requested.emit("Không có thao tác nào có thể hoàn tác.", "info", None)
            return
        self.data_changed.emit()
        if res.succeeded > 0:
            self.toast_requested.emit(f"Đã hoàn tác {res.succeeded} mục thành công.", "success", None)
        else:
            self.toast_requested.emit("; ".join(res.errors) or "Không thể hoàn tác.", "warning", None)

    def redo_latest_action(self) -> None:
        res = self.txn_manager.redo_latest()
        if res is None:
            self.toast_requested.emit("Không có thao tác nào để làm lại.", "info", None)
            return
        self.data_changed.emit()
        self.toast_requested.emit(f"Đã làm lại {res.succeeded} mục.", "success", res.transaction_id)

    def execute_operations(
        self,
        batch_type: str,
        description: str,
        operations: list[PlannedOperation],
        *,
        mark_classified: bool = False,
        on_done: Callable[[Any], None] | None = None,
    ) -> None:
        def _run():
            return self.txn_manager.execute_batch(
                batch_type,
                description,
                operations,
                mark_classified=mark_classified,
            )

        def _finished(res):
            # Cập nhật lại phát hiện rác/trùng nhẹ sau thao tác xóa/dọn
            if batch_type in ("cleanup", "dedup", "trash") and res.succeeded > 0:
                self.junk_detector.analyze()
            self.data_changed.emit()
            if res.failed == 0:
                undo_id = res.transaction_id if batch_type not in ("cleanup", "dedup", "trash") else None
                self.toast_requested.emit(
                    f"Hoàn tất: {res.succeeded}/{res.total} mục.",
                    "success",
                    undo_id,
                )
            else:
                self.toast_requested.emit(
                    f"Hoàn tất {res.succeeded}/{res.total} mục ({res.failed} lỗi): {res.errors[0] if res.errors else ''}",
                    "warning",
                    None,
                )
            if on_done:
                on_done(res)

        self.run_async(_run, on_done=_finished)

    def _on_gate_intercepted(self, res: GateInterceptResult) -> None:
        self.gate_intercepted.emit(res)
        self.data_changed.emit()
        self.notifications_changed.emit()

    def arm_instant_gatekeeper(self) -> list[str]:
        """Tự động gác cổng tức thì trên Downloads & Hộp đến Bé Gọn (GonAI_Inbox) ngay khi khởi động."""
        register_windows_sendto_shortcut()
        if self.settings.pet.auto_arm_downloads_gate:
            existing_paths = {os.path.normcase(os.path.abspath(r["path"])) for r in self.repo.list_roots()}
            newly_added_ids: list[int] = []
            for label, path in discover_default_gate_folders(self.permissions):
                if os.path.normcase(os.path.abspath(path)) not in existing_paths:
                    rid = self.repo.add_root(path, display_name=label, automation_mode="auto", is_demo=False)
                    newly_added_ids.append(rid)
            if newly_added_ids:
                self.sync_permissions()
                # Quét chỉ mục đọc-chỉ (không tự di chuyển tệp cũ sẵn có) để Bé Gọn nhớ SHA-256 chặn tải trùng tức thì!
                def _quiet_index():
                    for rid in newly_added_ids:
                        r = self.db.query_one("SELECT id, path FROM managed_roots WHERE id = ?", (rid,))
                        if r:
                            self.scanner.scan_root(int(r["id"]), r["path"])
                    self.data_changed.emit()

                self.run_async(_quiet_index)

        self.gatekeeper.restart()
        gates = self.gatekeeper.watched_gates
        if gates:
            names = ", ".join(Path(g).name for g in gates)
            self.pet_status_changed.emit(
                PetStatusUpdate(
                    mood=PetMood.IDLE,
                    message=f"{self.settings.pet.pet_name} đang gác cổng trực tiếp ({names}) — mọi tệp tải mới sẽ được lọc tức thì!",
                )
            )
        return gates

    def open_pet_inbox_folder(self) -> None:
        inbox = get_default_inbox_dir()
        self.open_in_explorer(str(inbox))

    def set_gatekeeper_enabled(self, enabled: bool) -> None:
        self.settings.pet.instant_gatekeeper_enabled = enabled
        self.settings_mgr.save()
        if enabled:
            self.gatekeeper.restart()
            self.toast_requested.emit("Đã bật Cổng Lọc Tức Thì — mọi tệp tải mới đi thẳng qua Bé Gọn!", "success", None)
        else:
            self.gatekeeper.stop()
            self.toast_requested.emit("Đã tạm tắt Cổng Lọc Tức Thì.", "info", None)
        self.data_changed.emit()

    def set_pet_autopilot_enabled(self, enabled: bool) -> None:
        self.settings.pet.enabled = enabled
        self.settings.automation.default_mode = "auto" if enabled else "semi_auto"
        self.settings_mgr.save()
        for r in self.repo.list_roots():
            self.repo.update_root_mode(int(r["id"]), "auto" if enabled else "semi_auto")
        if enabled:
            self.pet_engine.set_paused(False)
            self.gatekeeper.set_paused(False)
            self.gatekeeper.restart()
            self.toast_requested.emit("Đã bật chế độ Bé Gọn tự chủ 100% — bạn không cần thao tác tay nữa!", "success", None)
        else:
            self.pet_engine.set_paused(True)
            self.gatekeeper.set_paused(True)
            self.toast_requested.emit("Đã tạm tắt chế độ tự chủ (chuyển về Bán tự động).", "info", None)
        self.data_changed.emit()

    def set_floating_pet_visible(self, visible: bool) -> None:
        self.settings.pet.show_floating_pet = visible
        self.settings_mgr.save()
        self.pet_visibility_changed.emit(visible)

    def adopt_safe_personal_folders(self) -> tuple[int, str]:
        """1 chạm: Tự tìm và giao các thư mục cá nhân cục bộ an toàn (Downloads, Documents, Desktop không phải OneDrive) cho Bé Gọn tự chăm sóc."""
        safe_folders = discover_safe_personal_folders(self.permissions)
        if not safe_folders:
            msg = "Các thư mục mặc định đang đồng bộ OneDrive hoặc chưa tìm thấy. Hãy nhấn '+ Thêm thư mục' để chọn thư mục cục bộ cho Bé Gọn."
            self.pet_status_changed.emit(PetStatusUpdate(PetMood.ALERT, msg))
            self.toast_requested.emit(msg, "warning", None)
            return 0, msg

        added_names: list[str] = []
        for label, path in safe_folders:
            self.repo.add_root(path, display_name=label, automation_mode="auto", is_demo=False)
            added_names.append(label)

        self.settings.pet.enabled = True
        self.settings.automation.default_mode = "auto"
        self.settings_mgr.save()
        self.sync_permissions()
        self.automation.restart()
        self.pet_engine.trigger_patrol_now()
        msg = f"{self.settings.pet.pet_name} đã nhận chăm sóc tự động: {', '.join(added_names)}!"
        self.toast_requested.emit(msg, "success", None)
        self.data_changed.emit()
        return len(added_names), msg

    def handle_pet_dropped_paths(self, paths: list[str]) -> None:
        """Xử lý tức thì khi người dùng kéo thả tệp/thư mục trực tiếp lên Bé Gọn — lọc qua Cổng Lọc Tức Thì ngay!"""
        if not paths:
            return
        added_folder = False
        file_paths: list[str] = []
        for p in paths:
            if os.path.isdir(p):
                ok, msg = self.add_managed_folder(p)
                if ok:
                    added_folder = True
                    self.gatekeeper.restart()
                else:
                    self.toast_requested.emit(msg, "warning", None)
            elif os.path.isfile(p):
                file_paths.append(p)

        if file_paths:
            inbox = get_default_inbox_dir()
            rid = self.repo.add_root(str(inbox), display_name="Hộp đến Bé Gọn", automation_mode="auto", is_demo=False)
            self.sync_permissions()

            def _route_dropped():
                for fp in file_paths:
                    if self.permissions.is_within_allowed_roots(fp):
                        # Tìm root chứa tệp để lọc trực tiếp ngay tại chỗ
                        match_root = next(
                            (r for r in self.repo.list_roots() if os.path.normcase(os.path.abspath(fp)).startswith(os.path.normcase(os.path.abspath(r["path"])))),
                            None,
                        )
                        use_rid = int(match_root["id"]) if match_root else rid
                        use_rpath = match_root["path"] if match_root else str(inbox)
                        self.gatekeeper.intercept_file(use_rid, use_rpath, fp, settle_override=0.1)
                    else:
                        # Chuyển tệp vào Hộp đến Bé Gọn rồi lọc tức thì!
                        import shutil
                        from gon_ai.security.file_guard import resolve_non_conflicting_path
                        dst = resolve_non_conflicting_path(inbox / os.path.basename(fp))
                        shutil.copy2(fp, dst)
                        self.gatekeeper.intercept_file(rid, str(inbox), str(dst), settle_override=0.1)

            self.run_async(_route_dropped)
            return

        if added_folder:
            self.pet_engine.trigger_patrol_now()

    def shutdown(self) -> None:
        if self.active_scan_control is not None:
            self.active_scan_control.cancel()
        self.gatekeeper.stop()
        self.pet_engine.stop()
        self.automation.stop()
        self.settings_mgr.save()
        self.db.close_all()
