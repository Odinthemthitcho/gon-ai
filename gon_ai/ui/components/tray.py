"""Windows System Tray — Chạy nền gọn nhẹ, thao tác nhanh và tạm dừng/tiếp tục tự động hóa."""

from __future__ import annotations

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from gon_ai.constants import APP_NAME
from gon_ai.ui.icons import get_brand_pixmap


class SystemTrayController:
    def __init__(self, main_window, controller) -> None:
        self.main_window = main_window
        self.controller = controller
        self.tray: QSystemTrayIcon | None = None

        if not QSystemTrayIcon.isSystemTrayAvailable():
            return

        self.tray = QSystemTrayIcon(QIcon(get_brand_pixmap(32)), main_window)
        self.tray.setToolTip(f"{APP_NAME} — Trợ lý quản lý dữ liệu thông minh")

        menu = QMenu()
        act_show = QAction("Mở GỌN AI", menu)
        act_show.triggered.connect(self._show_main)
        menu.addAction(act_show)

        act_pet = QAction("Hiện / Ẩn Bé Gọn trên Desktop", menu)
        act_pet.triggered.connect(
            lambda: self.controller.set_floating_pet_visible(not self.controller.settings.pet.show_floating_pet)
        )
        menu.addAction(act_pet)

        act_patrol = QAction("Cho Bé Gọn đi tuần & dọn gọn ngay", menu)
        act_patrol.triggered.connect(lambda: self.controller.pet_engine.trigger_patrol_now())
        menu.addAction(act_patrol)

        act_scan = QAction("Quét cập nhật nhanh", menu)
        act_scan.triggered.connect(lambda: self.controller.start_full_scan())
        menu.addAction(act_scan)

        self.act_pause = QAction("Tạm dừng tự động hóa", menu)
        self.act_pause.triggered.connect(self._toggle_pause)
        menu.addAction(self.act_pause)

        menu.addSeparator()
        act_quit = QAction("Thoát hoàn toàn", menu)
        act_quit.triggered.connect(self.main_window.force_quit)
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_activated)
        self.tray.show()

    def _show_main(self) -> None:
        self.main_window.showNormal()
        self.main_window.activateWindow()
        self.main_window.raise_()

    def _toggle_pause(self) -> None:
        paused = not self.controller.automation.is_paused
        self.controller.automation.set_paused(paused)
        self.act_pause.setText("Tiếp tục tự động hóa" if paused else "Tạm dừng tự động hóa")

    def _on_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_main()

    def notify(self, title: str, message: str) -> None:
        if self.tray and self.tray.isVisible():
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 3500)

    def hide(self) -> None:
        if self.tray:
            self.tray.hide()
