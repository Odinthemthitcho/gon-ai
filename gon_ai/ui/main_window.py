"""MainWindow — Cửa sổ chính hợp nhất 14 màn hình, Topbar, Sidebar, Inspector, Shortcuts, Tray & Win11 Mica."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import APP_NAME, APP_VERSION
from gon_ai.ui.components.desktop_pet import GonDesktopPetWidget
from gon_ai.ui.components.inspector import FileInspectorPanel
from gon_ai.ui.components.sidebar import SidebarWidget
from gon_ai.ui.components.topbar import TopbarWidget
from gon_ai.ui.components.tray import SystemTrayController
from gon_ai.ui.components.widgets import ToastBanner
from gon_ai.ui.design_system import (
    ThemePalette,
    apply_windows_dwm_styling,
    build_qt_palette,
    build_stylesheet,
    resolve_palette,
)
from gon_ai.ui.icons import get_brand_pixmap
from gon_ai.ui.views.assistant_view import AssistantView
from gon_ai.ui.views.automation_view import AutomationView
from gon_ai.ui.views.cleanup_view import CleanupView
from gon_ai.ui.views.dashboard_view import DashboardView
from gon_ai.ui.views.duplicates_view import DuplicatesView
from gon_ai.ui.views.favorites_view import FavoritesView
from gon_ai.ui.views.file_manager_view import FileManagerView
from gon_ai.ui.views.history_view import HistoryView
from gon_ai.ui.views.recent_view import RecentView
from gon_ai.ui.views.search_view import SearchView
from gon_ai.ui.views.settings_view import SettingsView
from gon_ai.ui.views.smart_organize_view import SmartOrganizeView
from gon_ai.ui.views.storage_view import StorageView
from gon_ai.ui.views.trash_view import TrashView
from gon_ai.ui.workers import AppController


class MainWindow(QMainWindow):
    def __init__(self, controller: AppController, *, enable_tray: bool = True) -> None:
        super().__init__()
        self.controller = controller
        self._force_quitting = False

        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — Trợ lý quản lý dữ liệu thông minh")
        self.setWindowIcon(QIcon(get_brand_pixmap(48)))
        self.setMinimumSize(1120, 680)
        self.resize(1366, 820)

        # Khung bố cục tổng thể: Trái = Sidebar | Phải = (Topbar trên + [Content | Inspector] dưới)
        central = QWidget()
        self.setCentralWidget(central)
        root_row = QHBoxLayout(central)
        root_row.setContentsMargins(0, 0, 0, 0)
        root_row.setSpacing(0)

        self.sidebar = SidebarWidget()
        root_row.addWidget(self.sidebar)

        right_col = QVBoxLayout()
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)

        self.topbar = TopbarWidget(controller)
        right_col.addWidget(self.topbar)

        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)

        self.stack = QStackedWidget()
        self.stack.setObjectName("ContentArea")

        # Khởi tạo đầy đủ 14 màn hình thực tế
        self.views: dict[str, QWidget] = {
            "dashboard": DashboardView(controller),
            "files": FileManagerView(controller),
            "organize": SmartOrganizeView(controller),
            "assistant": AssistantView(controller),
            "search": SearchView(controller),
            "cleanup": CleanupView(controller),
            "duplicates": DuplicatesView(controller),
            "storage": StorageView(controller),
            "recent": RecentView(controller),
            "favorites": FavoritesView(controller),
            "automation": AutomationView(controller),
            "history": HistoryView(controller),
            "trash": TrashView(controller),
            "settings": SettingsView(controller),
        }
        for view in self.views.values():
            self.stack.addWidget(view)

        self.inspector = FileInspectorPanel(controller)
        self.inspector.setVisible(controller.settings.inspector_visible)

        body_row.addWidget(self.stack, 1)
        body_row.addWidget(self.inspector)
        right_col.addLayout(body_row, 1)
        root_row.addLayout(right_col, 1)

        # Toast thông báo góc dưới phải
        self.toast = ToastBanner(self)
        self.toast.undo_clicked.connect(self._on_toast_undo)

        # System Tray Windows & Linh thú nổi Bé Gọn trên Desktop
        self.tray = SystemTrayController(self, controller) if enable_tray else None
        self.desktop_pet: GonDesktopPetWidget | None = None
        if enable_tray:
            self.desktop_pet = GonDesktopPetWidget(pet_name=controller.settings.pet.pet_name)
            self.desktop_pet.set_autopilot_enabled(controller.settings.pet.enabled)
            self.desktop_pet.place_on_screen(controller.settings.pet.pet_pos_x, controller.settings.pet.pet_pos_y)
            self.desktop_pet.patrol_requested.connect(controller.pet_engine.trigger_patrol_now)
            self.desktop_pet.adopt_folders_requested.connect(controller.adopt_safe_personal_folders)
            self.desktop_pet.open_inbox_requested.connect(controller.open_pet_inbox_folder)
            self.desktop_pet.toggle_gatekeeper_requested.connect(controller.set_gatekeeper_enabled)
            self.desktop_pet.toggle_autopilot_requested.connect(controller.set_pet_autopilot_enabled)
            self.desktop_pet.toggle_sleep_requested.connect(
                lambda: controller.pet_engine.set_paused(not controller.pet_engine.is_paused)
            )
            self.desktop_pet.undo_last_requested.connect(controller.undo_latest_action)
            self.desktop_pet.open_main_requested.connect(self.bring_to_front)
            self.desktop_pet.hide_pet_requested.connect(lambda: controller.set_floating_pet_visible(False))
            self.desktop_pet.files_dropped.connect(controller.handle_pet_dropped_paths)
            self.desktop_pet.position_changed.connect(self._on_pet_moved)

        self._connect_signals()
        self._setup_shortcuts()
        self.apply_theme(controller.palette)

        # Khởi động kiểm tra phục hồi, AI status, Watchdog & tải dữ liệu ban đầu
        QTimer.singleShot(50, self._bootstrap_runtime)

        # Tự đồng bộ giao diện theo Windows định kỳ nếu theme_mode == 'system'
        self._theme_timer = QTimer(self)
        self._theme_timer.timeout.connect(self._check_system_theme)
        self._theme_timer.start(8000)

    def _connect_signals(self) -> None:
        self.sidebar.nav_selected.connect(self.navigate_to)
        self.topbar.add_folder_clicked.connect(self.prompt_add_folder)
        self.topbar.global_search_submitted.connect(self._on_global_search)
        self.topbar.ai_status_clicked.connect(lambda: self.navigate_to("settings"))
        self.topbar.pet_toggle_clicked.connect(self._on_topbar_pet_toggle)
        self.topbar.toggle_inspector_clicked.connect(self.toggle_inspector)
        self.topbar.toggle_theme_clicked.connect(self.controller.toggle_light_dark)
        self.topbar.pause_scan_clicked.connect(self._toggle_scan_pause)
        self.topbar.cancel_scan_clicked.connect(self._cancel_scan)

        self.controller.navigate_requested.connect(self.navigate_to)
        self.controller.search_requested.connect(self._on_global_search)
        self.controller.file_selected.connect(self._on_file_selected)
        self.controller.data_changed.connect(self.refresh_active_view)
        self.controller.toast_requested.connect(self._show_toast)
        self.controller.scan_progress_changed.connect(self._on_scan_progress)
        self.controller.theme_changed.connect(self.apply_theme)
        self.controller.notifications_changed.connect(self.topbar.refresh_notifications_badge)
        self.controller.ai_status_changed.connect(lambda st: self.topbar.set_ai_label(st.label, st.active_backend))
        self.controller.automation_event_received.connect(lambda _ev: self.topbar.refresh_notifications_badge())
        self.controller.pet_status_changed.connect(self._on_pet_status_changed)
        self.controller.pet_visibility_changed.connect(self._on_pet_visibility_changed)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.topbar.focus_search)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.prompt_add_folder)
        QShortcut(QKeySequence("Ctrl+I"), self, activated=self.toggle_inspector)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.controller.undo_latest_action)
        QShortcut(QKeySequence("Ctrl+Y"), self, activated=self.controller.redo_latest_action)
        QShortcut(QKeySequence("F5"), self, activated=lambda: self.controller.start_full_scan())
        QShortcut(QKeySequence("Ctrl+T"), self, activated=self._shortcut_new_tab)
        QShortcut(QKeySequence("Ctrl+\\"), self, activated=self._shortcut_split)
        QShortcut(QKeySequence("F2"), self, activated=self._shortcut_rename)
        QShortcut(QKeySequence("Delete"), self, activated=self._shortcut_delete)

        quick_nav = [
            "dashboard", "files", "organize", "assistant", "search",
            "cleanup", "duplicates", "storage", "settings",
        ]
        for idx, key in enumerate(quick_nav, start=1):
            QShortcut(QKeySequence(f"Alt+{idx}"), self, activated=lambda k=key: self.navigate_to(k))

    def _shortcut_new_tab(self) -> None:
        if self.stack.currentWidget() is self.views["files"]:
            self.views["files"].add_new_tab()

    def _shortcut_split(self) -> None:
        if self.stack.currentWidget() is self.views["files"]:
            self.views["files"].toggle_split_view()

    def _shortcut_rename(self) -> None:
        if self.stack.currentWidget() is self.views["files"]:
            self.views["files"].current_pane().action_rename_selected()

    def _shortcut_delete(self) -> None:
        if self.stack.currentWidget() is self.views["files"]:
            self.views["files"].current_pane().action_trash_selected()

    def _bootstrap_runtime(self) -> None:
        self.controller.run_startup_recovery()
        if self.desktop_pet is not None:
            # Bật Cổng Lọc Tức Thì (Downloads + Hộp đến Bé Gọn) để mọi tệp tải mới đi thẳng qua Bé Gọn lọc ngay!
            self.controller.arm_instant_gatekeeper()
            self.controller.pet_engine.start()
            self.desktop_pet.set_gatekeeper_enabled(self.controller.settings.pet.instant_gatekeeper_enabled)
            if self.controller.settings.pet.show_floating_pet:
                self.desktop_pet.show()
                self.desktop_pet.apply_status(self.controller.pet_engine.current_status, show_bubble=True)
        else:
            self.controller.automation.start()
        self.topbar.set_pet_active(self.controller.settings.pet.show_floating_pet)
        self.refresh_active_view()

        def _probe():
            return self.controller.ai_provider.probe_status(force=True)

        self.controller.run_async(_probe, on_done=lambda st: self.controller.ai_status_changed.emit(st))

    def bring_to_front(self) -> None:
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _on_pet_moved(self, x: int, y: int) -> None:
        self.controller.settings.pet.pet_pos_x = x
        self.controller.settings.pet.pet_pos_y = y
        self.controller.settings_mgr.save()

    def _on_pet_status_changed(self, upd) -> None:
        if self.desktop_pet is not None:
            self.desktop_pet.set_autopilot_enabled(self.controller.settings.pet.enabled)
            self.desktop_pet.set_gatekeeper_enabled(self.controller.settings.pet.instant_gatekeeper_enabled)
            self.desktop_pet.apply_status(upd, show_bubble=self.desktop_pet.isVisible())

    def _on_pet_visibility_changed(self, visible: bool) -> None:
        self.topbar.set_pet_active(visible)
        if self.desktop_pet is not None:
            if visible:
                self.desktop_pet.show()
                self.desktop_pet.raise_()
                self.desktop_pet.apply_status(self.controller.pet_engine.current_status, show_bubble=True)
            else:
                self.desktop_pet.bubble.hide()
                self.desktop_pet.hide()

    def _on_topbar_pet_toggle(self) -> None:
        new_vis = not self.controller.settings.pet.show_floating_pet
        self.controller.set_floating_pet_visible(new_vis)

    def _check_system_theme(self) -> None:
        if self.controller.settings.theme_mode == "system":
            new_pal = resolve_palette("system")
            if new_pal.name != self.controller.palette.name:
                self.controller.palette = new_pal
                self.apply_theme(new_pal)

    def navigate_to(self, key: str) -> None:
        if key not in self.views:
            return
        self.sidebar.set_active(key)
        view = self.views[key]
        self.stack.setCurrentWidget(view)
        if hasattr(view, "refresh"):
            view.refresh()

    def refresh_active_view(self) -> None:
        cur = self.stack.currentWidget()
        if hasattr(cur, "refresh"):
            cur.refresh()
        self.topbar.refresh_notifications_badge()

    def _on_global_search(self, query: str) -> None:
        self.navigate_to("search")
        self.views["search"].search_with_query(query)

    def _on_file_selected(self, file_or_id) -> None:
        self.inspector.inspect_file(file_or_id)
        if not self.inspector.isVisible():
            self.inspector.show()

    def toggle_inspector(self) -> None:
        vis = not self.inspector.isVisible()
        self.inspector.setVisible(vis)
        self.controller.settings.inspector_visible = vis
        self.controller.settings_mgr.save()

    def prompt_add_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Chọn thư mục cần GỌN AI quản lý")
        if not folder:
            return
        ok, msg = self.controller.add_managed_folder(folder)
        self._show_toast(msg, "success" if ok else "warning", None)

    def _toggle_scan_pause(self) -> None:
        ctrl = self.controller.active_scan_control
        if not ctrl:
            return
        if ctrl.is_paused:
            ctrl.resume()
        else:
            ctrl.pause()
        self.topbar.update_scan_progress(
            type("P", (), {"stage": "scan", "current": 0, "total": 0, "message": "Đang quét…", "eta_sec": None})(),
            is_paused=ctrl.is_paused,
        )

    def _cancel_scan(self) -> None:
        if self.controller.active_scan_control:
            self.controller.active_scan_control.cancel()

    def _on_scan_progress(self, prog) -> None:
        is_paused = bool(self.controller.active_scan_control and self.controller.active_scan_control.is_paused)
        self.topbar.update_scan_progress(prog, is_paused=is_paused)

    def _show_toast(self, message: str, level: str, undo_txn_id) -> None:
        self.toast.show_toast(message, level, self.controller.palette, undo_txn_id=undo_txn_id)

    def _on_toast_undo(self, txn_id: int) -> None:
        res = self.controller.txn_manager.undo_transaction(txn_id)
        self.controller.data_changed.emit()
        if res.succeeded > 0:
            self._show_toast(f"Đã hoàn tác {res.succeeded} mục thành công.", "success", None)

    def apply_theme(self, p: ThemePalette) -> None:
        app = QApplication.instance()
        if app:
            app.setPalette(build_qt_palette(p))
            app.setStyleSheet(build_stylesheet(p))
        apply_windows_dwm_styling(self, is_dark=(p.name == "dark"), enable_mica=self.controller.settings.use_mica_effect)
        self.sidebar.apply_theme(p)
        self.topbar.apply_theme(p)
        self.inspector.apply_theme(p)
        if self.desktop_pet is not None:
            self.desktop_pet.apply_theme(p)
        for view in self.views.values():
            if hasattr(view, "apply_theme"):
                view.apply_theme(p)
        # Làm mới nhẹ màn hình đang mở để thẻ động (VD: Đề xuất thông minh) cập nhật bảng màu ngay
        cur = self.stack.currentWidget()
        if cur is not None and hasattr(cur, "refresh") and self.isVisible():
            cur.refresh()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.toast.isVisible():
            self.toast.reposition()

    def closeEvent(self, event) -> None:
        if (
            not self._force_quitting
            and self.tray
            and self.tray.tray
            and self.controller.settings.automation.minimize_to_tray
        ):
            event.ignore()
            self.hide()
            self.tray.notify(APP_NAME, "GỌN AI vẫn đang chạy nền gọn nhẹ trên System Tray.")
            return
        self.controller.shutdown()
        if self.desktop_pet is not None:
            self.desktop_pet.bubble.close()
            self.desktop_pet.close()
        if self.tray:
            self.tray.hide()
        event.accept()

    def force_quit(self) -> None:
        self._force_quitting = True
        self.close()
        app = QApplication.instance()
        if app:
            app.quit()
