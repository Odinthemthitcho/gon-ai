"""6. Dọn dẹp hệ thống — Phân tích file rác chuyên sâu theo đúng 4 nhóm, xem chi tiết, bỏ qua và chuyển Recycle Bin."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.core.junk_detector import TIER_LABELS_VI
from gon_ai.transactions.manager import PlannedOperation
from gon_ai.ui.components.widgets import ConfirmCleanupDialog
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon

_RISK_VI = {"low": "Thấp", "medium": "Trung bình", "high": "Cao", "protected": "Được bảo vệ"}


class CleanupView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._tier_tables: dict[int, QTableWidget] = {}
        self._tier_data: dict[int, list[dict]] = {1: [], 2: [], 3: [], 4: []}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        # Header (Hàng 1: Tiêu đề; Hàng 2: Thanh hành động — không bị cắt chữ ở 1366px)
        lbl = QLabel("Dọn dẹp hệ thống thông minh")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Phân loại 4 nhóm theo bằng chứng thực tế — không đánh giá tệp là rác chỉ vì cũ, lớn hay ít dùng.")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        lay.addWidget(lbl)
        lay.addWidget(sub)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_scan = QPushButton(" Phân tích tệp rác")
        self.btn_scan.setObjectName("PrimaryButton")
        self.btn_scan.clicked.connect(self.run_junk_scan)

        self.btn_ignore = QPushButton(" Bỏ qua && Giữ lại")
        self.btn_ignore.clicked.connect(self.ignore_selected)

        self.btn_clean = QPushButton(" Dọn mục đã chọn (Thùng rác)")
        self.btn_clean.setObjectName("DangerButton")
        self.btn_clean.clicked.connect(self.clean_selected)

        act_row.addWidget(self.btn_scan)
        act_row.addWidget(self.btn_ignore)
        act_row.addWidget(self.btn_clean)
        act_row.addStretch()
        lay.addLayout(act_row)

        # Thanh tóm tắt 4 nhóm
        self.lbl_summary = QLabel("Chưa có dữ liệu phân tích. Nhấn 'Phân tích tệp rác' để kiểm tra các thư mục quản lý.")
        self.lbl_summary.setObjectName("SecondaryLabel")
        lay.addWidget(self.lbl_summary)

        # 4 Tab tương ứng 4 Nhóm bắt buộc
        self.tabs = QTabWidget()
        for tier in (1, 2, 3, 4):
            tab = QWidget()
            tl = QVBoxLayout(tab)
            tl.setContentsMargins(10, 10, 10, 10)
            tl.setSpacing(8)

            top_bar = QHBoxLayout()
            btn_sel = QPushButton("Chọn toàn bộ nhóm này")
            btn_sel.setObjectName("GhostButton")
            btn_sel.setEnabled(tier in (1, 2))
            btn_sel.clicked.connect(lambda checked=False, t=tier: self._select_tier(t, True))
            btn_unsel = QPushButton("Bỏ chọn")
            btn_unsel.setObjectName("GhostButton")
            btn_unsel.setEnabled(tier in (1, 2))
            btn_unsel.clicked.connect(lambda checked=False, t=tier: self._select_tier(t, False))
            top_bar.addWidget(QLabel(TIER_LABELS_VI[tier]))
            top_bar.addStretch()
            if tier in (1, 2):
                top_bar.addWidget(btn_sel)
                top_bar.addWidget(btn_unsel)
            tl.addLayout(top_bar)

            tbl = QTableWidget(0, 9)
            tbl.verticalHeader().setVisible(False)
            tbl.setHorizontalHeaderLabels([
                "Chọn", "Tên tệp", "Dung lượng", "Ngày sửa", "Lý do phát hiện",
                "Tin cậy", "Nguy cơ", "Giải phóng", "Đề xuất",
            ])
            tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
            tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
            tbl.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.Interactive)
            tbl.setColumnWidth(1, 135)
            tbl.setColumnWidth(4, 215)
            tbl.setColumnWidth(8, 130)
            tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
            tbl.setAlternatingRowColors(True)
            tbl.cellClicked.connect(lambda r, c, t=tier: self._on_row_clicked(t, r))
            tl.addWidget(tbl, 1)

            self._tier_tables[tier] = tbl
            short_names = {
                1: "Nhóm 1: Đề xuất dọn dẹp",
                2: "Nhóm 2: Cần xem xét",
                3: "Nhóm 3: Có thể lưu trữ",
                4: "Nhóm 4: Được bảo vệ",
            }
            self.tabs.addTab(tab, short_names[tier])

        lay.addWidget(self.tabs, 1)

    def run_junk_scan(self) -> None:
        self.btn_scan.setEnabled(False)
        self.lbl_summary.setText("Đang phân tích sâu tệp rác trên các thư mục được cấp phép…")

        def _work():
            self.controller.dup_detector.scan_all()
            return self.controller.junk_detector.analyze()

        def _done(_findings):
            self.btn_scan.setEnabled(True)
            self.refresh()
            self.controller.data_changed.emit()

        self.controller.run_async(_work, on_done=_done)

    def refresh(self) -> None:
        all_rows = self.controller.junk_detector.list_findings(include_ignored=False)
        by_tier: dict[int, list[dict]] = {1: [], 2: [], 3: [], 4: []}
        for r in all_rows:
            t = int(r["tier"])
            if t in by_tier:
                by_tier[t].append(r)
        self._tier_data = by_tier

        t1_b = sum(int(x["reclaimable_bytes"]) for x in by_tier[1])
        t2_b = sum(int(x["reclaimable_bytes"]) for x in by_tier[2])
        self.lbl_summary.setText(
            f"Nhóm 1 (An toàn): {len(by_tier[1])} mục ({format_size(t1_b)})  ·  "
            f"Nhóm 2 (Xem xét): {len(by_tier[2])} mục ({format_size(t2_b)})  ·  "
            f"Nhóm 3 (Lưu trữ): {len(by_tier[3])} mục  ·  "
            f"Nhóm 4 (Bảo vệ): {len(by_tier[4])} mục"
        )

        short_titles = {
            1: f"Nhóm 1: Đề xuất ({len(by_tier[1])})",
            2: f"Nhóm 2: Xem xét ({len(by_tier[2])})",
            3: f"Nhóm 3: Lưu trữ ({len(by_tier[3])})",
            4: f"Nhóm 4: Bảo vệ ({len(by_tier[4])})",
        }
        for tier in (1, 2, 3, 4):
            self.tabs.setTabText(tier - 1, short_titles[tier])
            tbl = self._tier_tables[tier]
            rows = by_tier[tier]
            tbl.setRowCount(len(rows))
            for i, r in enumerate(rows):
                chk = QTableWidgetItem()
                if tier in (1, 2):
                    chk.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                    chk.setCheckState(Qt.CheckState.Checked if tier == 1 else Qt.CheckState.Unchecked)
                else:
                    chk.setFlags(Qt.ItemFlag.ItemIsEnabled)
                    chk.setText("—")
                tbl.setItem(i, 0, chk)

                it_name = QTableWidgetItem(r["file_name"])
                it_name.setToolTip(r["target_path"])
                tbl.setItem(i, 1, it_name)
                tbl.setItem(i, 2, QTableWidgetItem(format_size(int(r["size_bytes"]))))
                tbl.setItem(i, 3, QTableWidgetItem(r["mtime_iso"]))
                tbl.setItem(i, 4, QTableWidgetItem(r["reason"]))
                tbl.setItem(i, 5, QTableWidgetItem(f"{int(float(r['confidence']) * 100)}%"))
                tbl.setItem(i, 6, QTableWidgetItem(_RISK_VI.get(r["risk_level"], r["risk_level"])))
                tbl.setItem(i, 7, QTableWidgetItem(format_size(int(r["reclaimable_bytes"]))))
                tbl.setItem(i, 8, QTableWidgetItem(r["recommended_action"]))

    def _on_row_clicked(self, tier: int, row: int) -> None:
        rows = self._tier_data.get(tier, [])
        if 0 <= row < len(rows):
            r = rows[row]
            if r.get("file_id"):
                self.controller.file_selected.emit(int(r["file_id"]))

    def _select_tier(self, tier: int, checked: bool) -> None:
        tbl = self._tier_tables[tier]
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(tbl.rowCount()):
            it = tbl.item(i, 0)
            if it and (it.flags() & Qt.ItemFlag.ItemIsUserCheckable):
                it.setCheckState(state)

    def _collect_checked_rows(self) -> list[dict]:
        chosen: list[dict] = []
        for tier in (1, 2):
            tbl = self._tier_tables[tier]
            rows = self._tier_data.get(tier, [])
            for i in range(min(tbl.rowCount(), len(rows))):
                it = tbl.item(i, 0)
                if it and it.checkState() == Qt.CheckState.Checked:
                    chosen.append(rows[i])
        return chosen

    def ignore_selected(self) -> None:
        cur_tier = self.tabs.currentIndex() + 1
        tbl = self._tier_tables[cur_tier]
        rows = self._tier_data.get(cur_tier, [])
        sel_indices = sorted({idx.row() for idx in tbl.selectionModel().selectedRows()})
        targets = [rows[i] for i in sel_indices if 0 <= i < len(rows)]
        if not targets:
            targets = self._collect_checked_rows()
        if not targets:
            self.controller.toast_requested.emit("Hãy chọn ít nhất một mục để bỏ qua và giữ lại.", "info", None)
            return
        for r in targets:
            self.controller.junk_detector.ignore_finding(r["target_path"], also_learn_keep=True)
        self.refresh()
        self.controller.toast_requested.emit(
            f"Đã bỏ qua và ghi nhớ giữ lại {len(targets)} mục trong bộ nhớ AI.",
            "success",
            None,
        )

    def clean_selected(self) -> None:
        chosen = self._collect_checked_rows()
        if not chosen or not self._palette:
            self.controller.toast_requested.emit("Chưa chọn mục nào thuộc Nhóm 1 hoặc Nhóm 2 để dọn.", "info", None)
            return

        dlg_items = [
            {
                "name": r["file_name"],
                "size_bytes": int(r["size_bytes"]),
                "reason": r["reason"],
                "path": r["target_path"],
            }
            for r in chosen
            if os.path.exists(r["target_path"])
        ]
        if not dlg_items:
            self.refresh()
            return

        dlg = ConfirmCleanupDialog(dlg_items, self._palette, parent=self)
        if dlg.exec() != dlg.DialogCode.Accepted:
            return

        ops = [
            PlannedOperation(
                action="trash",
                old_path=r["target_path"],
                expected_size=int(r["size_bytes"]) if not r["is_dir"] else None,
                reason=r["reason"],
            )
            for r in chosen
            if os.path.exists(r["target_path"])
        ]
        self.controller.execute_operations(
            "cleanup",
            f"Dọn dẹp {len(ops)} tệp rác vào Windows Recycle Bin",
            ops,
            on_done=lambda _res: self.refresh(),
        )

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_scan.setIcon(get_svg_icon("cleanup", "#FFFFFF", 15))
        self.btn_ignore.setIcon(get_svg_icon("shield", p.text_primary, 15))
        self.btn_clean.setIcon(get_svg_icon("trash", p.danger, 15))
