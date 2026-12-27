"""10. Tệp yêu thích — Quản lý danh sách tệp đánh dấu sao & lọc nhanh theo thẻ màu."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import CATEGORY_LABELS_VI, COLOR_TAGS, format_size
from gon_ai.ui.components.widgets import StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import category_icon_name, get_svg_icon


class FavoritesView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._active_filter = "favorites"  # "favorites" hoặc tag key
        self._rows: list[dict] = []
        self._filter_btns: dict[str, QPushButton] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        lbl = QLabel("Tệp yêu thích & Thẻ màu")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Truy cập tức thì các tài liệu quan trọng đã đánh dấu sao hoặc gắn thẻ màu phân nhóm.")
        sub.setObjectName("PageSubtitle")
        lay.addWidget(lbl)
        lay.addWidget(sub)

        # Bộ lọc pill: Yêu thích + từng thẻ màu
        pill_row = QHBoxLayout()
        pill_row.setSpacing(6)
        b_fav = QPushButton("Tất cả Yêu thích")
        b_fav.setObjectName("PillButton")
        b_fav.clicked.connect(lambda: self._set_filter("favorites"))
        self._filter_btns["favorites"] = b_fav
        pill_row.addWidget(b_fav)

        for key, label, _hex in COLOR_TAGS:
            if key == "none":
                continue
            b = QPushButton(f"Thẻ: {label}")
            b.setObjectName("PillButton")
            b.clicked.connect(lambda checked=False, k=key: self._set_filter(k))
            self._filter_btns[key] = b
            pill_row.addWidget(b)
        pill_row.addStretch()
        lay.addLayout(pill_row)

        self.empty_banner = StateBanner(
            "favorites",
            "Chưa có tệp yêu thích hoặc thẻ màu nào",
            "Chọn một tệp bất kỳ và nhấn biểu tượng ngôi sao hoặc thẻ màu ở thanh chi tiết bên phải để ghim vào đây.",
        )
        lay.addWidget(self.empty_banner)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["Tên tệp", "Loại", "Dung lượng", "Chủ đề AI", "Đường dẫn"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.tbl.setColumnWidth(0, 250)
        self.tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.cellClicked.connect(self._on_clicked)
        self.tbl.cellDoubleClicked.connect(self._on_double_clicked)
        lay.addWidget(self.tbl, 1)

        self._set_filter("favorites")

    def _set_filter(self, key: str) -> None:
        self._active_filter = key
        for k, btn in self._filter_btns.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self.refresh()

    def refresh(self) -> None:
        if self._active_filter == "favorites":
            self._rows = self.controller.repo.list_files(only_favorites=True, limit=500)
        else:
            self._rows = self.controller.repo.list_files(color_tag=self._active_filter, limit=500)

        has_data = len(self._rows) > 0
        self.empty_banner.setVisible(not has_data)
        self.tbl.setVisible(has_data)
        self.tbl.setRowCount(len(self._rows))
        accent = self._palette.accent_primary if self._palette else "#0F766E"
        for i, r in enumerate(self._rows):
            it_name = QTableWidgetItem(r["name"])
            it_name.setIcon(get_svg_icon(category_icon_name(r["category"]), accent, 15))
            self.tbl.setItem(i, 0, it_name)
            self.tbl.setItem(i, 1, QTableWidgetItem(CATEGORY_LABELS_VI.get(r["category"], r["category"])))
            self.tbl.setItem(i, 2, QTableWidgetItem(format_size(int(r["size_bytes"]))))
            self.tbl.setItem(i, 3, QTableWidgetItem(r.get("ai_topic") or "—"))
            self.tbl.setItem(i, 4, QTableWidgetItem(r["path"]))

    def _on_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._rows):
            self.controller.file_selected.emit(int(self._rows[row]["id"]))

    def _on_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._rows):
            r = self._rows[row]
            self.controller.open_file_default(r["path"], int(r["id"]))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.empty_banner.apply_theme(p)
        self.refresh()
