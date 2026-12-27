"""8. Phân tích dung lượng ổ cứng — Treemap đi sâu từng thư mục, Top thư mục, cảnh báo tăng trưởng & dự báo đầy ổ đĩa."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.core.storage_analyzer import TreemapNode
from gon_ai.ui.components.charts import (
    DonutBreakdownChart,
    DriveMetersWidget,
    InteractiveTreemapWidget,
    StorageHistoryChart,
)
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon


class StorageView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._focus_path: str | None = None
        self._nav_stack: list[str | None] = []
        self._folder_rows: list[dict] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 20, 24, 24)
        lay.setSpacing(16)

        # Header
        lbl = QLabel("Phân tích dung lượng ổ cứng")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Bản đồ dung lượng Treemap đi sâu từng thư mục, phát hiện tăng trưởng đột biến và dự báo đầy ổ đĩa.")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        lay.addWidget(lbl)
        hdr = QHBoxLayout()
        hdr.addWidget(sub, 1)
        self.btn_snapshot = QPushButton(" Ghi mốc thống kê")
        self.btn_snapshot.clicked.connect(self._take_snapshot)
        hdr.addWidget(self.btn_snapshot)
        lay.addLayout(hdr)

        # Treemap tương tác + thanh điều hướng đi sâu
        tm_card = QFrame()
        tm_card.setObjectName("Card")
        tm_lay = QVBoxLayout(tm_card)
        tm_lay.setContentsMargins(16, 14, 16, 14)
        tm_lay.setSpacing(8)

        tm_bar = QHBoxLayout()
        self.btn_up = QPushButton(" Lên cấp cha")
        self.btn_up.clicked.connect(self._drill_up)
        self.btn_up.setEnabled(False)
        self.btn_root = QPushButton("Tổng quan gốc")
        self.btn_root.setObjectName("GhostButton")
        self.btn_root.clicked.connect(lambda: self._drill_to(None))
        self.lbl_crumb = QLabel("Đang xem: Toàn bộ thư mục quản lý (nhấp đúp vào ô để đi sâu)")
        self.lbl_crumb.setObjectName("MonoLabel")
        tm_bar.addWidget(self.btn_up)
        tm_bar.addWidget(self.btn_root)
        tm_bar.addWidget(self.lbl_crumb, 1)
        tm_lay.addLayout(tm_bar)

        self.treemap = InteractiveTreemapWidget()
        self.treemap.setMinimumHeight(300)
        self.treemap.folder_drilled.connect(self._drill_to)
        self.treemap.node_clicked.connect(self._on_treemap_clicked)
        tm_lay.addWidget(self.treemap, 1)
        lay.addWidget(tm_card)

        # Dự báo & Cảnh báo tăng trưởng + Tổng giải phóng không tính trùng
        info_row = QHBoxLayout()
        info_row.setSpacing(14)

        forecast_card = QFrame()
        forecast_card.setObjectName("Card")
        fl = QVBoxLayout(forecast_card)
        fl.setContentsMargins(16, 12, 16, 12)
        f_t = QLabel("Dự báo xu hướng đầy ổ đĩa & Giải phóng an toàn")
        f_t.setObjectName("SectionTitle")
        self.lbl_forecast = QLabel()
        self.lbl_forecast.setWordWrap(True)
        self.lbl_reclaim = QLabel()
        self.lbl_reclaim.setObjectName("SecondaryLabel")
        self.lbl_reclaim.setWordWrap(True)
        fl.addWidget(f_t)
        fl.addWidget(self.lbl_forecast)
        fl.addWidget(self.lbl_reclaim)

        anom_card = QFrame()
        anom_card.setObjectName("Card")
        al = QVBoxLayout(anom_card)
        al.setContentsMargins(16, 12, 16, 12)
        a_t = QLabel("Cảnh báo thư mục tăng dung lượng bất thường")
        a_t.setObjectName("SectionTitle")
        self.lbl_anomalies = QLabel()
        self.lbl_anomalies.setWordWrap(True)
        self.lbl_anomalies.setObjectName("SecondaryLabel")
        al.addWidget(a_t)
        al.addWidget(self.lbl_anomalies)

        info_row.addWidget(forecast_card, 1)
        info_row.addWidget(anom_card, 1)
        lay.addLayout(info_row)

        # Bảng kích thước thư mục sắp xếp từ lớn đến nhỏ
        tbl_card = QFrame()
        tbl_card.setObjectName("Card")
        tb_lay = QVBoxLayout(tbl_card)
        tb_lay.setContentsMargins(16, 14, 16, 14)
        tb_lay.addWidget(QLabel("Danh sách thư mục từ lớn đến nhỏ (nhấp đúp để đi sâu Treemap)"))
        self.tbl_folders = QTableWidget(0, 4)
        self.tbl_folders.setHorizontalHeaderLabels(["Thư mục", "Dung lượng đệ quy", "Số tệp", "Đường dẫn"])
        self.tbl_folders.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        self.tbl_folders.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_folders.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_folders.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_folders.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_folders.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_folders.setMinimumHeight(230)
        self.tbl_folders.cellDoubleClicked.connect(self._on_folder_double_clicked)
        tb_lay.addWidget(self.tbl_folders)
        lay.addWidget(tbl_card)

        # Biểu đồ ổ đĩa, loại dữ liệu và chuỗi thời gian
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(14)

        b1 = QFrame()
        b1.setObjectName("Card")
        b1l = QVBoxLayout(b1)
        b1l.setContentsMargins(14, 12, 14, 12)
        b1l.addWidget(QLabel("Phân bố theo loại dữ liệu"))
        self.donut = DonutBreakdownChart()
        b1l.addWidget(self.donut, 1)

        b2 = QFrame()
        b2.setObjectName("Card")
        b2l = QVBoxLayout(b2)
        b2l.setContentsMargins(14, 12, 14, 12)
        b2l.addWidget(QLabel("Các ổ đĩa hệ thống"))
        self.drives = DriveMetersWidget()
        b2l.addWidget(self.drives, 1)

        b3 = QFrame()
        b3.setObjectName("Card")
        b3l = QVBoxLayout(b3)
        b3l.setContentsMargins(14, 12, 14, 12)
        b3l.addWidget(QLabel("Biến động theo thời gian"))
        self.history = StorageHistoryChart()
        b3l.addWidget(self.history, 1)

        bottom_row.addWidget(b1, 1)
        bottom_row.addWidget(b2, 1)
        bottom_row.addWidget(b3, 1)
        lay.addLayout(bottom_row)

        scroll.setWidget(body)
        outer.addWidget(scroll)

    def _take_snapshot(self) -> None:
        self.controller.storage_analyzer.record_snapshot()
        self.refresh()
        self.controller.toast_requested.emit("Đã ghi nhận mốc ảnh chụp dung lượng thực tế mới.", "success", None)

    def _drill_to(self, folder_path: str | None) -> None:
        if folder_path != self._focus_path:
            self._nav_stack.append(self._focus_path)
            self._focus_path = folder_path
            if folder_path is None:
                self._nav_stack.clear()
            self._refresh_treemap()

    def _drill_up(self) -> None:
        if self._nav_stack:
            self._focus_path = self._nav_stack.pop()
        else:
            self._focus_path = None
        self._refresh_treemap()

    def _on_treemap_clicked(self, node: TreemapNode) -> None:
        if not node.is_dir and node.path:
            self.controller.file_selected.emit({"path": node.path})

    def _on_folder_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._folder_rows):
            self._drill_to(self._folder_rows[row]["folder_path"])

    def _refresh_treemap(self) -> None:
        node = self.controller.storage_analyzer.build_treemap(focus_path=self._focus_path, max_children=28)
        self.treemap.set_root_node(node)
        self.btn_up.setEnabled(self._focus_path is not None)
        label = self._focus_path or "Toàn bộ thư mục quản lý"
        self.lbl_crumb.setText(f"Đang xem: {label}  ({format_size(node.size_bytes)} · {node.file_count} tệp)")

    def refresh(self) -> None:
        self._refresh_treemap()
        disk = self.controller.storage_analyzer.get_total_disk_summary()
        self.drives.set_drives(disk["drives"])
        self.donut.set_data(self.controller.repo.get_category_breakdown())
        self.history.set_snapshots(self.controller.storage_analyzer.get_storage_history())

        fc = self.controller.storage_analyzer.forecast_disk_full()
        self.lbl_forecast.setText(fc.message)

        dedup_reclaim = self.controller.repo.get_deduplicated_reclaimable_bytes()
        self.lbl_reclaim.setText(
            f"Tổng dung lượng đề xuất giải phóng thực tế (đã chống tính trùng giữa Rác & Trùng lặp): {format_size(dedup_reclaim)}."
        )

        anomalies = self.controller.storage_analyzer.detect_growth_anomalies()
        if not anomalies:
            self.lbl_anomalies.setText("Chưa phát hiện thư mục nào tăng dung lượng đột biến so với mốc ghi nhận trước.")
        else:
            self.lbl_anomalies.setText("\n".join(f"• {a.message}" for a in anomalies[:5]))

        self._folder_rows = self.controller.storage_analyzer.get_recursive_folder_sizes(base_path=self._focus_path, limit=30)
        self.tbl_folders.setRowCount(len(self._folder_rows))
        for i, d in enumerate(self._folder_rows):
            self.tbl_folders.setItem(i, 0, QTableWidgetItem(d["folder_name"]))
            self.tbl_folders.setItem(i, 1, QTableWidgetItem(format_size(int(d["total_bytes"]))))
            self.tbl_folders.setItem(i, 2, QTableWidgetItem(str(d["file_count"])))
            self.tbl_folders.setItem(i, 3, QTableWidgetItem(d["folder_path"]))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_up.setIcon(get_svg_icon("arrow_up", p.text_primary, 14))
        self.btn_snapshot.setIcon(get_svg_icon("refresh", p.text_primary, 14))
        self.treemap.apply_theme(p)
        self.donut.apply_theme(p)
        self.drives.apply_theme(p)
        self.history.apply_theme(p)
