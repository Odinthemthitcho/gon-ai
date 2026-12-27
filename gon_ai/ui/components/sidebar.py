"""Thanh điều hướng bên trái (Sidebar) gồm đầy đủ 14 mục theo kiến trúc GỌN AI."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import APP_NAME, APP_VERSION
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_brand_pixmap, get_svg_icon, get_svg_pixmap

# 14 màn hình bắt buộc theo đặc tả
NAV_GROUPS: list[tuple[str, list[tuple[str, str, str]]]] = [
    (
        "KHÔNG GIAN LÀM VIỆC",
        [
            ("dashboard", "Tổng quan", "dashboard"),
            ("files", "Trình quản lý file", "files"),
            ("organize", "Sắp xếp thông minh", "organize"),
            ("assistant", "Trợ lý AI", "assistant"),
            ("search", "Tìm kiếm thông minh", "search"),
        ],
    ),
    (
        "PHÂN TÍCH & DỌN DẸP",
        [
            ("cleanup", "Dọn dẹp hệ thống", "cleanup"),
            ("duplicates", "File trùng lặp", "duplicates"),
            ("storage", "Phân tích dung lượng", "storage"),
        ],
    ),
    (
        "BỘ SƯU TẬP",
        [
            ("recent", "Tài liệu gần đây", "recent"),
            ("favorites", "Tệp yêu thích", "favorites"),
        ],
    ),
    (
        "HỆ THỐNG & AN TOÀN",
        [
            ("automation", "Tự động hóa", "automation"),
            ("history", "Lịch sử hoạt động", "history"),
            ("trash", "Thùng rác", "trash"),
            ("settings", "Cài đặt", "settings"),
        ],
    ),
]


class SidebarWidget(QWidget):
    nav_selected = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("Sidebar")
        self.setFixedWidth(224)
        self.setAutoFillBackground(True)
        self._active_key = "dashboard"
        self._buttons: dict[str, tuple[QPushButton, str]] = {}
        self._palette: ThemePalette | None = None

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # Header thương hiệu GỌN AI
        brand_box = QWidget()
        brand_box.setFixedHeight(60)
        b_lay = QHBoxLayout(brand_box)
        b_lay.setContentsMargins(16, 12, 14, 10)
        b_lay.setSpacing(11)

        self.lbl_logo = QLabel()
        self.lbl_logo.setFixedSize(34, 34)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t_row = QHBoxLayout()
        t_row.setSpacing(6)
        self.lbl_brand = QLabel(APP_NAME)
        self.lbl_brand.setStyleSheet("font-size: 16px; font-weight: 800; letter-spacing: 0.2px;")
        self.lbl_ver_pill = QLabel(f"v{APP_VERSION}")
        self.lbl_ver_pill.setStyleSheet("font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 7px;")
        t_row.addWidget(self.lbl_brand)
        t_row.addWidget(self.lbl_ver_pill)
        t_row.addStretch()
        self.lbl_ver = QLabel("Trợ lý dữ liệu AI")
        self.lbl_ver.setObjectName("MutedLabel")
        title_col.addLayout(t_row)
        title_col.addWidget(self.lbl_ver)

        b_lay.addWidget(self.lbl_logo)
        b_lay.addLayout(title_col, 1)
        root_lay.addWidget(brand_box)

        # Danh sách cuộn 14 mục điều hướng
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(10, 4, 10, 14)
        inner_lay.setSpacing(2)

        for group_title, items in NAV_GROUPS:
            g_lbl = QLabel(group_title)
            g_lbl.setObjectName("SidebarGroupLabel")
            inner_lay.addWidget(g_lbl)
            for key, label, icon_name in items:
                btn = QPushButton(f"  {label}")
                btn.setObjectName("NavButton")
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setIconSize(QSize(17, 17))
                btn.setProperty("active", key == self._active_key)
                btn.clicked.connect(lambda checked=False, k=key: self._on_click(k))
                inner_lay.addWidget(btn)
                self._buttons[key] = (btn, icon_name)

        inner_lay.addStretch()
        scroll.setWidget(inner)
        root_lay.addWidget(scroll, 1)

        # Chân trang bảo vệ dữ liệu
        footer = QFrame()
        footer.setObjectName("SubtleCard")
        f_lay = QHBoxLayout(footer)
        f_lay.setContentsMargins(10, 8, 10, 8)
        f_lay.setSpacing(8)
        self.lbl_shield = QLabel()
        self.lbl_shield_txt = QLabel("Bảo vệ dữ liệu bật\nRecycle Bin an toàn")
        self.lbl_shield_txt.setObjectName("MutedLabel")
        f_lay.addWidget(self.lbl_shield)
        f_lay.addWidget(self.lbl_shield_txt, 1)

        foot_wrap = QVBoxLayout()
        foot_wrap.setContentsMargins(10, 6, 10, 10)
        foot_wrap.addWidget(footer)
        root_lay.addLayout(foot_wrap)

    def _on_click(self, key: str) -> None:
        self.set_active(key)
        self.nav_selected.emit(key)

    def set_active(self, key: str) -> None:
        self._active_key = key
        for k, (btn, icon_name) in self._buttons.items():
            is_act = k == key
            btn.setProperty("active", is_act)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            if self._palette:
                color = self._palette.accent_text if is_act else self._palette.text_secondary
                btn.setIcon(get_svg_icon(icon_name, color, 17))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.lbl_logo.setPixmap(get_brand_pixmap(34, p.accent_primary))
        self.lbl_ver_pill.setStyleSheet(
            f"background-color: {p.accent_soft}; color: {p.accent_text}; "
            "font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 7px;"
        )
        self.lbl_shield.setPixmap(get_svg_pixmap("shield", p.accent_primary, 17))
        self.set_active(self._active_key)
