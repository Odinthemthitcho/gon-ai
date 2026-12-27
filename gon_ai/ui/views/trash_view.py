"""13. Thùng rác — Theo dõi mọi tệp GỌN AI đã chuyển vào Windows Recycle Bin và mở nhanh Thùng rác hệ thống."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.ui.components.widgets import StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon, get_svg_pixmap


class TrashView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Thùng rác an toàn")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Danh sách các tệp đã được GỌN AI chuyển vào Windows Recycle Bin (tuyệt đối không xóa vĩnh viễn tự động).")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl)
        t_col.addWidget(sub)

        self.btn_open_bin = QPushButton(" Mở Windows Recycle Bin để khôi phục")
        self.btn_open_bin.setObjectName("PrimaryButton")
        self.btn_open_bin.clicked.connect(self.controller.open_windows_recycle_bin)

        hdr.addLayout(t_col, 1)
        hdr.addWidget(self.btn_open_bin)
        lay.addLayout(hdr)

        # Hộp chính sách bảo vệ
        info = QFrame()
        info.setObjectName("SubtleCard")
        il = QHBoxLayout(info)
        il.setContentsMargins(14, 10, 14, 10)
        self.lbl_shield = QLabel()
        txt = QLabel(
            "Chính sách bảo vệ bắt buộc: Mọi tệp bị dọn đều đi qua Windows Recycle Bin. "
            "Để khôi phục tệp về đúng đường dẫn gốc, hãy nhấn 'Mở Windows Recycle Bin' → chuột phải tệp → Restore."
        )
        txt.setWordWrap(True)
        il.addWidget(self.lbl_shield)
        il.addWidget(txt, 1)
        lay.addWidget(info)

        self.empty_banner = StateBanner(
            "trash",
            "Chưa có tệp nào được chuyển vào Thùng rác qua GỌN AI",
            "Khi bạn dọn tệp rác hoặc bản trùng lặp, toàn bộ lịch sử đường dẫn gốc và dung lượng sẽ hiển thị minh bạch tại đây.",
        )
        lay.addWidget(self.empty_banner)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["Tên tệp", "Đường dẫn gốc trước khi dọn", "Dung lượng", "Chiến dịch", "Thời điểm"])
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl.setAlternatingRowColors(True)
        lay.addWidget(self.tbl, 1)

    def refresh(self) -> None:
        items = self.controller.txn_manager.list_recycled_items(limit=200)
        has_data = len(items) > 0
        self.empty_banner.setVisible(not has_data)
        self.tbl.setVisible(has_data)
        self.tbl.setRowCount(len(items))
        for i, it in enumerate(items):
            self.tbl.setItem(i, 0, QTableWidgetItem(os.path.basename(it["old_path"])))
            self.tbl.setItem(i, 1, QTableWidgetItem(it["old_path"]))
            self.tbl.setItem(i, 2, QTableWidgetItem(format_size(int(it["file_size"]))))
            self.tbl.setItem(i, 3, QTableWidgetItem(it.get("batch_description") or ""))
            self.tbl.setItem(i, 4, QTableWidgetItem(str(it.get("executed_at") or it.get("batch_created_at") or "")))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_open_bin.setIcon(get_svg_icon("external", "#FFFFFF", 14))
        self.lbl_shield.setPixmap(get_svg_pixmap("shield", p.accent_primary, 18))
        self.empty_banner.apply_theme(p)
