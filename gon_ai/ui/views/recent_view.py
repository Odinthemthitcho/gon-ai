"""9. Tài liệu gần đây — Hiển thị các tệp mới chỉnh sửa hoặc mới mở theo dòng thời gian."""

from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import CATEGORY_LABELS_VI, format_size
from gon_ai.ui.components.widgets import StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import category_icon_name, get_svg_icon


class RecentView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._rows: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Tài liệu gần đây")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Các tệp được chỉnh sửa hoặc mở gần đây nhất trong các thư mục quản lý.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl)
        t_col.addWidget(sub)
        self.ed_q = QLineEdit()
        self.ed_q.setPlaceholderText("Lọc nhanh tên tệp…")
        self.ed_q.setMaximumWidth(260)
        self.ed_q.textChanged.connect(self.refresh)
        hdr.addLayout(t_col, 1)
        hdr.addWidget(self.ed_q)
        lay.addLayout(hdr)

        self.empty_banner = StateBanner(
            "recent",
            "Chưa có tài liệu gần đây",
            "Thêm thư mục quản lý để theo dõi các tệp bạn mới làm việc.",
        )
        lay.addWidget(self.empty_banner)

        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels(["Nhóm thời gian", "Tên tệp", "Loại", "Dung lượng", "Chủ đề AI", "Sửa đổi lúc"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.cellClicked.connect(self._on_clicked)
        self.tbl.cellDoubleClicked.connect(self._on_double_clicked)
        lay.addWidget(self.tbl, 1)

    def _bucket_label(self, dt: datetime) -> str:
        now = datetime.now()
        if dt.date() == now.date():
            return "Hôm nay"
        if dt.date() == (now - timedelta(days=1)).date():
            return "Hôm qua"
        if dt >= now - timedelta(days=7):
            return "Tuần này"
        if dt >= now - timedelta(days=30):
            return "Tháng này"
        return "Trước đó"

    def refresh(self) -> None:
        self._rows = self.controller.repo.list_files(
            name_query=self.ed_q.text().strip(),
            sort_by="mtime_ns",
            sort_desc=True,
            limit=120,
        )
        has_data = len(self._rows) > 0
        self.empty_banner.setVisible(not has_data)
        self.tbl.setVisible(has_data)
        self.tbl.setRowCount(len(self._rows))
        accent = self._palette.accent_primary if self._palette else "#0F766E"
        for i, r in enumerate(self._rows):
            dt = datetime.fromtimestamp(int(r["mtime_ns"]) / 1e9) if r.get("mtime_ns") else datetime.now()
            self.tbl.setItem(i, 0, QTableWidgetItem(self._bucket_label(dt)))
            it_name = QTableWidgetItem(r["name"])
            it_name.setIcon(get_svg_icon(category_icon_name(r["category"]), accent, 15))
            it_name.setToolTip(r["path"])
            self.tbl.setItem(i, 1, it_name)
            self.tbl.setItem(i, 2, QTableWidgetItem(CATEGORY_LABELS_VI.get(r["category"], r["category"])))
            self.tbl.setItem(i, 3, QTableWidgetItem(format_size(int(r["size_bytes"]))))
            self.tbl.setItem(i, 4, QTableWidgetItem(r.get("ai_topic") or "—"))
            self.tbl.setItem(i, 5, QTableWidgetItem(dt.strftime("%d/%m/%Y %H:%M")))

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
