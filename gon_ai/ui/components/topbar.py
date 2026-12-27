"""Thanh phía trên (Topbar): Tìm kiếm toàn cục, Thêm thư mục, Trạng thái AI, Trạng thái quét, Thông báo & Sáng/Tối."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gon_ai.core.indexer import IndexProgress
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon


class NotificationPopover(QDialog):
    """Trung tâm thông báo gọn gàng bật ra từ thanh trên."""

    def __init__(self, notifications: list[dict], on_mark_read, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Trung tâm thông báo")
        self.resize(420, 380)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        head = QHBoxLayout()
        lbl = QLabel("Trung tâm thông báo")
        lbl.setObjectName("SectionTitle")
        btn_read = QPushButton("Đánh dấu đã đọc")
        btn_read.setObjectName("GhostButton")
        btn_read.clicked.connect(lambda: (on_mark_read(), self.accept()))
        head.addWidget(lbl)
        head.addStretch()
        head.addWidget(btn_read)
        lay.addLayout(head)

        lst = QListWidget()
        if not notifications:
            lst.addItem("Chưa có thông báo mới.")
        else:
            for n in notifications:
                prefix = "• " if not n.get("is_read") else ""
                item = QListWidgetItem(f"{prefix}{n['title']}\n{n['message']}\n{n['created_at']}")
                lst.addItem(item)
        lay.addWidget(lst, 1)


class TopbarWidget(QWidget):
    global_search_submitted = Signal(str)
    add_folder_clicked = Signal()
    ai_status_clicked = Signal()
    pet_toggle_clicked = Signal()
    toggle_inspector_clicked = Signal()
    toggle_theme_clicked = Signal()
    pause_scan_clicked = Signal()
    cancel_scan_clicked = Signal()

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("Topbar")
        self.setFixedHeight(60)
        self._palette: ThemePalette | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 10, 18, 10)
        lay.setSpacing(10)

        # 1. Thanh tìm kiếm toàn cục phong cách Spotlight (Ctrl+K)
        search_wrap = QFrame()
        search_wrap.setObjectName("SearchBarFrame")
        search_wrap.setFixedHeight(38)
        s_lay = QHBoxLayout(search_wrap)
        s_lay.setContentsMargins(14, 0, 10, 0)
        s_lay.setSpacing(8)

        self.lbl_search_icon = QLabel()
        self.ed_search = QLineEdit()
        self.ed_search.setPlaceholderText("Tìm nhanh tài liệu bằng tiếng Việt tự nhiên…")
        self.ed_search.setStyleSheet("QLineEdit { border: none; background: transparent; padding: 2px; }")
        self.ed_search.returnPressed.connect(self._submit_search)
        lbl_kbd = QLabel("Ctrl+K")
        lbl_kbd.setObjectName("KeycapBadge")
        s_lay.addWidget(self.lbl_search_icon)
        s_lay.addWidget(self.ed_search, 1)
        s_lay.addWidget(lbl_kbd)
        lay.addWidget(search_wrap, 3)

        # 2. Trạng thái quét dữ liệu (hiện progress + Pause/Cancel khi đang chạy)
        self.scan_box = QFrame()
        self.scan_box.setObjectName("SubtleCard")
        sc_lay = QHBoxLayout(self.scan_box)
        sc_lay.setContentsMargins(10, 4, 8, 4)
        sc_lay.setSpacing(6)
        self.lbl_scan_status = QLabel("Sẵn sàng")
        self.lbl_scan_status.setObjectName("SecondaryLabel")
        self.scan_bar = QProgressBar()
        self.scan_bar.setFixedWidth(74)
        self.scan_bar.setFixedHeight(6)
        self.scan_bar.setTextVisible(False)
        self.scan_bar.hide()

        self.btn_pause_scan = QPushButton()
        self.btn_pause_scan.setObjectName("GhostButton")
        self.btn_pause_scan.setFixedSize(24, 24)
        self.btn_pause_scan.setToolTip("Tạm dừng / Tiếp tục quét")
        self.btn_pause_scan.clicked.connect(self.pause_scan_clicked.emit)
        self.btn_pause_scan.hide()

        self.btn_cancel_scan = QPushButton()
        self.btn_cancel_scan.setObjectName("GhostButton")
        self.btn_cancel_scan.setFixedSize(24, 24)
        self.btn_cancel_scan.setToolTip("Hủy quét")
        self.btn_cancel_scan.clicked.connect(self.cancel_scan_clicked.emit)
        self.btn_cancel_scan.hide()

        sc_lay.addWidget(self.lbl_scan_status)
        sc_lay.addWidget(self.scan_bar)
        sc_lay.addWidget(self.btn_pause_scan)
        sc_lay.addWidget(self.btn_cancel_scan)
        lay.addWidget(self.scan_box)

        # 3. Trạng thái AI + Nút bật/tắt Linh thú Bé Gọn
        self.btn_ai = QPushButton(" Cloud AI")
        self.btn_ai.setObjectName("PillButton")
        self.btn_ai.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai.setToolTip("Nhấn để cấu hình Cloud AI (Gemini 2.5 + Vision, Groq, OpenRouter, DeepSeek, OpenAI)")
        self.btn_ai.clicked.connect(self.ai_status_clicked.emit)
        lay.addWidget(self.btn_ai)

        self.btn_pet = QPushButton(" Bé Gọn")
        self.btn_pet.setObjectName("PillButton")
        self.btn_pet.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pet.setToolTip("Hiện / Ẩn linh thú tự chủ Bé Gọn trên màn hình Desktop")
        self.btn_pet.clicked.connect(self.pet_toggle_clicked.emit)
        lay.addWidget(self.btn_pet)

        # 4. Nút thêm thư mục
        self.btn_add = QPushButton(" Thêm thư mục")
        self.btn_add.setObjectName("PrimaryButton")
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.clicked.connect(self.add_folder_clicked.emit)
        lay.addWidget(self.btn_add)

        # 5. Trung tâm thông báo
        self.btn_notif = QPushButton()
        self.btn_notif.setObjectName("GhostButton")
        self.btn_notif.setFixedHeight(34)
        self.btn_notif.setToolTip("Trung tâm thông báo")
        self.btn_notif.clicked.connect(self._open_notifications)
        lay.addWidget(self.btn_notif)

        # 6. Nút đóng/mở thanh thông tin bên phải
        self.btn_inspector = QPushButton()
        self.btn_inspector.setObjectName("GhostButton")
        self.btn_inspector.setFixedSize(34, 34)
        self.btn_inspector.setToolTip("Đóng/mở thanh chi tiết tệp (Ctrl+I)")
        self.btn_inspector.clicked.connect(self.toggle_inspector_clicked.emit)
        lay.addWidget(self.btn_inspector)

        # 7. Nút chuyển Sáng / Tối
        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("GhostButton")
        self.btn_theme.setFixedSize(34, 34)
        self.btn_theme.setToolTip("Chuyển giao diện Sáng / Tối")
        self.btn_theme.clicked.connect(self.toggle_theme_clicked.emit)
        lay.addWidget(self.btn_theme)

    def _submit_search(self) -> None:
        q = self.ed_search.text().strip()
        if q:
            self.global_search_submitted.emit(q)

    def focus_search(self) -> None:
        self.ed_search.setFocus()
        self.ed_search.selectAll()

    def _open_notifications(self) -> None:
        items = self.controller.repo.list_notifications(limit=30)
        dlg = NotificationPopover(
            items,
            on_mark_read=self._mark_read,
            parent=self.window(),
        )
        dlg.exec()

    def _mark_read(self) -> None:
        self.controller.repo.mark_all_notifications_read()
        self.refresh_notifications_badge()

    def refresh_notifications_badge(self) -> None:
        unread = self.controller.repo.unread_notification_count()
        self.btn_notif.setText(f" {unread}" if unread > 0 else "")

    def set_ai_label(self, label: str, active_backend: str) -> None:
        self.btn_ai.setText(f" {label}")
        self.btn_ai.setProperty("active", active_backend in ("gemini", "openai_compat"))
        self.btn_ai.style().unpolish(self.btn_ai)
        self.btn_ai.style().polish(self.btn_ai)

    def set_pet_active(self, visible: bool) -> None:
        self.btn_pet.setProperty("active", visible)
        self.btn_pet.style().unpolish(self.btn_pet)
        self.btn_pet.style().polish(self.btn_pet)

    def update_scan_progress(self, prog: IndexProgress | None, is_paused: bool = False) -> None:
        if prog is None:
            self.lbl_scan_status.setText("Đã sẵn sàng")
            self.scan_bar.hide()
            self.btn_pause_scan.hide()
            self.btn_cancel_scan.hide()
            return
        eta_txt = f" · ~{int(prog.eta_sec)}s" if prog.eta_sec and prog.eta_sec > 1 else ""
        prefix = "[Tạm dừng] " if is_paused else ""
        self.lbl_scan_status.setText(f"{prefix}{prog.message}{eta_txt}"[:46])
        self.scan_bar.show()
        self.btn_pause_scan.show()
        self.btn_cancel_scan.show()
        if self._palette:
            self.btn_pause_scan.setIcon(get_svg_icon("play" if is_paused else "pause", self._palette.text_primary, 13))
        if prog.total > 0 and prog.stage != "scan":
            self.scan_bar.setRange(0, prog.total)
            self.scan_bar.setValue(min(prog.current, prog.total))
        else:
            self.scan_bar.setRange(0, 0)  # indeterminate pulsing bar

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.lbl_search_icon.setPixmap(get_svg_icon("search", p.text_muted, 16).pixmap(QSize(16, 16)))
        self.btn_ai.setIcon(get_svg_icon("cpu", p.accent_primary, 15))
        from gon_ai.core.pet_autopilot import PetMood
        from gon_ai.ui.components.desktop_pet import create_pet_avatar_pixmap

        self.btn_pet.setIcon(QIcon(create_pet_avatar_pixmap(18, mood=PetMood.HAPPY, is_dark=(p.name == "dark"))))
        self.btn_pet.setIconSize(QSize(18, 18))
        self.btn_add.setIcon(get_svg_icon("plus", "#FFFFFF", 15))
        self.btn_notif.setIcon(get_svg_icon("bell", p.text_secondary, 17))
        self.btn_inspector.setIcon(get_svg_icon("panel_right", p.text_secondary, 17))
        self.btn_theme.setIcon(get_svg_icon("sun" if p.name == "dark" else "moon", p.text_secondary, 17))
        self.btn_pause_scan.setIcon(get_svg_icon("pause", p.text_primary, 13))
        self.btn_cancel_scan.setIcon(get_svg_icon("x", p.danger, 13))
        self.refresh_notifications_badge()
