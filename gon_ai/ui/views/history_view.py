"""12. Lịch sử hoạt động — Nhật ký giao dịch nguyên tử (đường dẫn cũ -> mới), Hoàn tác/Làm lại & Phục hồi sự cố."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon

_STATUS_VI = {
    "COMPLETED": "Hoàn tất",
    "PARTIAL_FAILED": "Hoàn tất một phần",
    "FAILED": "Thất bại",
    "UNDONE": "Đã hoàn tác",
    "PARTIAL_UNDONE": "Hoàn tác một phần",
    "IN_PROGRESS": "Đang xử lý",
    "PENDING": "Chờ thực thi",
    "RECOVERED": "Đã phục hồi sau gián đoạn",
    "ROLLED_BACK": "Đã hoàn nguyên",
    "INTERRUPTED": "Bị gián đoạn",
}


class HistoryView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._txns: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Lịch sử hoạt động & Nhật ký giao dịch")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Mọi thao tác di chuyển, đổi tên và dọn dẹp đều được ghi nhật ký đầy đủ để Hoàn tác và phục hồi sau mất điện.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl)
        t_col.addWidget(sub)

        self.btn_undo = QPushButton(" Hoàn tác giao dịch đang chọn")
        self.btn_undo.setObjectName("PrimaryButton")
        self.btn_undo.clicked.connect(self._undo_selected)

        self.btn_redo = QPushButton(" Làm lại")
        self.btn_redo.clicked.connect(self.controller.redo_latest_action)

        self.btn_recover = QPushButton(" Kiểm tra phục hồi")
        self.btn_recover.clicked.connect(self._run_recovery_check)

        hdr.addLayout(t_col, 1)
        hdr.addWidget(self.btn_undo)
        hdr.addWidget(self.btn_redo)
        hdr.addWidget(self.btn_recover)
        lay.addLayout(hdr)

        splitter = QSplitter(Qt.Orientation.Vertical)

        # Bảng trên: Danh sách phiên giao dịch
        self.tbl_txns = QTableWidget(0, 6)
        self.tbl_txns.setHorizontalHeaderLabels(["Mã #", "Thời gian", "Loại", "Mô tả", "Kết quả", "Trạng thái"])
        self.tbl_txns.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl_txns.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_txns.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_txns.setAlternatingRowColors(True)
        self.tbl_txns.cellClicked.connect(self._on_txn_selected)
        splitter.addWidget(self.tbl_txns)

        # Bảng dưới: Chi tiết đường dẫn cũ -> đường dẫn mới từng mục
        self.tbl_items = QTableWidget(0, 5)
        self.tbl_items.setHorizontalHeaderLabels(["Hành động", "Đường dẫn cũ", "Đường dẫn mới", "Dung lượng", "Trạng thái / Lỗi"])
        self.tbl_items.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_items.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_items.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_items.setAlternatingRowColors(True)
        splitter.addWidget(self.tbl_items)
        splitter.setSizes([300, 260])
        lay.addWidget(splitter, 1)

    def refresh(self) -> None:
        self._txns = self.controller.txn_manager.list_transactions(limit=100)
        self.tbl_txns.setRowCount(len(self._txns))
        for i, t in enumerate(self._txns):
            self.tbl_txns.setItem(i, 0, QTableWidgetItem(f"#{t['id']}"))
            self.tbl_txns.setItem(i, 1, QTableWidgetItem(str(t["created_at"])))
            self.tbl_txns.setItem(i, 2, QTableWidgetItem(str(t["batch_type"])))
            self.tbl_txns.setItem(i, 3, QTableWidgetItem(str(t["description"])))
            rec_s = f" · {format_size(int(t['bytes_reclaimed']))}" if int(t.get("bytes_reclaimed") or 0) > 0 else ""
            self.tbl_txns.setItem(i, 4, QTableWidgetItem(f"{t['completed_items']}/{t['total_items']}{rec_s}"))
            self.tbl_txns.setItem(i, 5, QTableWidgetItem(_STATUS_VI.get(t["status"], t["status"])))
        if self._txns:
            self._show_txn_items(int(self._txns[0]["id"]))
        else:
            self.tbl_items.setRowCount(0)

    def _on_txn_selected(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._txns):
            self._show_txn_items(int(self._txns[row]["id"]))

    def _show_txn_items(self, txn_id: int) -> None:
        items = self.controller.txn_manager.get_transaction_items(txn_id)
        self.tbl_items.setRowCount(len(items))
        for i, it in enumerate(items):
            self.tbl_items.setItem(i, 0, QTableWidgetItem(str(it["action"])))
            self.tbl_items.setItem(i, 1, QTableWidgetItem(str(it["old_path"])))
            self.tbl_items.setItem(i, 2, QTableWidgetItem(str(it["new_path"] or "(Windows Recycle Bin)")))
            self.tbl_items.setItem(i, 3, QTableWidgetItem(format_size(int(it["file_size"]))))
            st_txt = _STATUS_VI.get(it["status"], it["status"])
            if it.get("error_message"):
                st_txt += f" — {it['error_message']}"
            self.tbl_items.setItem(i, 4, QTableWidgetItem(st_txt))

    def _undo_selected(self) -> None:
        row = self.tbl_txns.currentRow()
        if not (0 <= row < len(self._txns)):
            self.controller.undo_latest_action()
            return
        txn_id = int(self._txns[row]["id"])
        res = self.controller.txn_manager.undo_transaction(txn_id)
        self.controller.data_changed.emit()
        self.refresh()
        if res.succeeded > 0:
            self.controller.toast_requested.emit(f"Đã hoàn tác {res.succeeded} mục của giao dịch #{txn_id}.", "success", None)
        else:
            self.controller.toast_requested.emit("; ".join(res.errors) or "Không thể hoàn tác giao dịch này.", "warning", None)

    def _run_recovery_check(self) -> None:
        report = self.controller.recovery_mgr.recover_all(strategy="reconcile")
        self.refresh()
        if report.interrupted_batches == 0:
            self.controller.toast_requested.emit("Hệ thống nhất quán — không có giao dịch dang dở nào.", "success", None)
        else:
            self.controller.toast_requested.emit(
                f"Đã phục hồi {report.interrupted_batches} phiên bị gián đoạn.", "warning", None
            )

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_undo.setIcon(get_svg_icon("undo", "#FFFFFF", 14))
        self.btn_redo.setIcon(get_svg_icon("redo", p.text_primary, 14))
        self.btn_recover.setIcon(get_svg_icon("shield", p.accent_primary, 14))
