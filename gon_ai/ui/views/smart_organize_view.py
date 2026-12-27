"""3. Sắp xếp thông minh — AI suy luận cấu trúc thư mục động, xem Trước/Sau, học từ chỉnh sửa & thực thi an toàn."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.ai.classifier import OrganizePlan
from gon_ai.transactions.manager import PlannedOperation
from gon_ai.ui.components.widgets import SkeletonLoader, StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon


class SmartOrganizeView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._plan: OrganizePlan | None = None
        self._updating_table = False

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Sắp xếp thông minh bằng AI")
        lbl.setObjectName("PageTitle")
        sub = QLabel("AI đọc nội dung thực tế, tự suy luận cấu trúc thư mục động và đặt tên chuẩn mà không đụng dự án lập trình.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl)
        t_col.addWidget(sub)
        hdr.addLayout(t_col, 1)
        lay.addLayout(hdr)

        # Thanh điều khiển 2 hàng thoáng rộng ở 1366x768
        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        c_outer = QVBoxLayout(ctrl_card)
        c_outer.setContentsMargins(14, 10, 14, 10)
        c_outer.setSpacing(8)

        c_row1 = QHBoxLayout()
        c_row1.setSpacing(10)
        self.cmb_root = QComboBox()
        self.cmb_root.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_root.setMinimumWidth(180)

        self.btn_analyze = QPushButton(" Phân tích && Đề xuất cấu trúc")
        self.btn_analyze.setObjectName("PrimaryButton")
        self.btn_analyze.clicked.connect(self.run_analysis)

        self.btn_apply = QPushButton(" Áp dụng mục đã chọn")
        self.btn_apply.setObjectName("PrimaryButton")
        self.btn_apply.setEnabled(False)
        self.btn_apply.clicked.connect(self.apply_selected_plan)

        c_row1.addWidget(QLabel("Thư mục:"))
        c_row1.addWidget(self.cmb_root, 1)
        c_row1.addWidget(self.btn_analyze)
        c_row1.addWidget(self.btn_apply)
        c_outer.addLayout(c_row1)

        c_row2 = QHBoxLayout()
        c_row2.setSpacing(16)
        self.chk_rename = QCheckBox("Đặt tên lại tệp có tên chung chung")
        self.chk_rename.setChecked(True)
        self.chk_unclassified = QCheckBox("Chỉ xử lý tệp chưa phân loại")
        self.chk_unclassified.setChecked(False)
        c_row2.addWidget(self.chk_rename)
        c_row2.addWidget(self.chk_unclassified)
        c_row2.addStretch()
        c_outer.addLayout(c_row2)
        lay.addWidget(ctrl_card)

        self.lbl_summary = QLabel("Chọn thư mục và nhấn 'Phân tích & Đề xuất cấu trúc' để xem trước kết quả Trước → Sau.")
        self.lbl_summary.setObjectName("SecondaryLabel")
        lay.addWidget(self.lbl_summary)

        self.skeleton = SkeletonLoader(rows=5)
        self.skeleton.hide()
        lay.addWidget(self.skeleton)

        self.empty_banner = StateBanner(
            "organize",
            "Sẵn sàng phân tích cấu trúc thư mục tối ưu",
            "Bạn có thể sửa trực tiếp cột 'Thư mục đích' hoặc 'Tên mới' trong bảng xem trước — GỌN AI sẽ tự học thói quen của bạn cho các lần sau.",
        )
        lay.addWidget(self.empty_banner)

        # Vùng kết quả Trước & Sau: Trái = Cây thư mục đề xuất; Phải = Bảng chi tiết từng tệp
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.hide()

        left_box = QFrame()
        left_box.setObjectName("Card")
        l_lay = QVBoxLayout(left_box)
        l_lay.setContentsMargins(12, 10, 12, 10)
        l_lay.addWidget(QLabel("Cấu trúc thư mục AI đề xuất"))
        self.tree_folders = QTreeWidget()
        self.tree_folders.setHeaderLabels(["Nhóm thư mục", "Trạng thái"])
        self.tree_folders.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree_folders.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        l_lay.addWidget(self.tree_folders, 1)

        right_box = QFrame()
        right_box.setObjectName("Card")
        r_lay = QVBoxLayout(right_box)
        r_lay.setContentsMargins(12, 10, 12, 10)
        r_head = QHBoxLayout()
        r_head.addWidget(QLabel("Xem trước Trước → Sau (nhấp đúp Thư mục đích / Tên mới để chỉnh sửa)"))
        r_head.addStretch()
        btn_sel_all = QPushButton("Chọn tất cả")
        btn_sel_all.setObjectName("GhostButton")
        btn_sel_all.clicked.connect(lambda: self._set_all_checked(True))
        btn_sel_none = QPushButton("Bỏ chọn")
        btn_sel_none.setObjectName("GhostButton")
        btn_sel_none.clicked.connect(lambda: self._set_all_checked(False))
        r_head.addWidget(btn_sel_all)
        r_head.addWidget(btn_sel_none)
        r_lay.addLayout(r_head)

        self.tbl = QTableWidget(0, 6)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setHorizontalHeaderLabels(["Chọn", "Tệp hiện tại", "Thư mục đích", "Tên mới", "Tin cậy", "Lý do AI"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.tbl.setColumnWidth(1, 130)
        self.tbl.setColumnWidth(2, 135)
        self.tbl.setColumnWidth(3, 145)
        self.tbl.setColumnWidth(5, 195)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.itemChanged.connect(self._on_item_edited)
        self.tbl.cellClicked.connect(self._on_row_clicked)
        r_lay.addWidget(self.tbl, 1)

        self.splitter.addWidget(left_box)
        self.splitter.addWidget(right_box)
        self.splitter.setSizes([280, 740])
        lay.addWidget(self.splitter, 1)

    def refresh(self) -> None:
        prev = self.cmb_root.currentData()
        self.cmb_root.clear()
        for r in self.controller.repo.list_roots():
            self.cmb_root.addItem(f"{r['display_name']}  ({r['path']})", int(r["id"]))
        if prev is not None:
            idx = self.cmb_root.findData(prev)
            if idx >= 0:
                self.cmb_root.setCurrentIndex(idx)

    def run_analysis(self) -> None:
        root_id = self.cmb_root.currentData()
        if not root_id:
            self.controller.toast_requested.emit("Hãy thêm ít nhất một thư mục trước khi phân tích.", "warning", None)
            return

        self.btn_analyze.setEnabled(False)
        self.btn_apply.setEnabled(False)
        self.empty_banner.hide()
        self.splitter.hide()
        self.skeleton.show()
        self.lbl_summary.setText("AI đang phân tích nội dung, gom nhóm chủ đề và thiết kế cấu trúc thư mục…")

        rename_gen = self.chk_rename.isChecked()
        only_uncl = self.chk_unclassified.isChecked()

        def _work():
            return self.controller.organizer.build_plan(
                int(root_id),
                rename_generic_files=rename_gen,
                only_unclassified=only_uncl,
            )

        def _done(plan: OrganizePlan):
            self.skeleton.hide()
            self.btn_analyze.setEnabled(True)
            self._plan = plan
            self._render_plan(plan)

        def _err(msg: str):
            self.skeleton.hide()
            self.btn_analyze.setEnabled(True)
            self.lbl_summary.setText(f"Lỗi phân tích: {msg}")

        self.controller.run_async(_work, on_done=_done, on_error=_err)

    def _render_plan(self, plan: OrganizePlan) -> None:
        self.lbl_summary.setText(f"{plan.summary}  [{plan.model_used}]")
        if not plan.items:
            self.empty_banner.set_state(
                "check",
                "Thư mục đã gọn gàng hoặc được bảo vệ",
                plan.summary,
                "",
                self._palette,
            )
            self.empty_banner.show()
            self.splitter.hide()
            self.btn_apply.setEnabled(False)
            return

        self.empty_banner.hide()
        self.splitter.show()
        self.btn_apply.setEnabled(True)

        # Cây thư mục đề xuất
        self.tree_folders.clear()
        reused = set(plan.reused_folders)
        accent = self._palette.accent_primary if self._palette else "#0F766E"
        node_map: dict[str, QTreeWidgetItem] = {}
        for rel in plan.proposed_folders:
            parts = Path(rel).parts
            parent_item = None
            acc = ""
            for p in parts:
                acc = os.path.join(acc, p) if acc else p
                if acc not in node_map:
                    status = "Tái sử dụng" if acc in reused else "Tạo mới"
                    it = QTreeWidgetItem([p, status])
                    it.setIcon(0, get_svg_icon("files", accent, 15))
                    if parent_item is None:
                        self.tree_folders.addTopLevelItem(it)
                    else:
                        parent_item.addChild(it)
                    node_map[acc] = it
                parent_item = node_map[acc]
        self.tree_folders.expandAll()

        # Bảng Trước -> Sau
        self._updating_table = True
        self.tbl.setRowCount(len(plan.items))
        for i, it in enumerate(plan.items):
            chk_item = QTableWidgetItem()
            chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            chk_item.setCheckState(Qt.CheckState.Checked if it.selected else Qt.CheckState.Unchecked)
            self.tbl.setItem(i, 0, chk_item)

            old_it = QTableWidgetItem(it.old_name)
            old_it.setToolTip(it.old_path)
            old_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 1, old_it)

            folder_it = QTableWidgetItem(it.target_rel_folder)
            self.tbl.setItem(i, 2, folder_it)

            new_it = QTableWidgetItem(it.new_name)
            self.tbl.setItem(i, 3, new_it)

            conf_it = QTableWidgetItem(f"{int(it.confidence * 100)}%")
            conf_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 4, conf_it)

            reason_it = QTableWidgetItem(it.reason)
            reason_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 5, reason_it)
        self._updating_table = False

    def _on_row_clicked(self, row: int, _col: int) -> None:
        if self._plan and 0 <= row < len(self._plan.items):
            self.controller.file_selected.emit(self._plan.items[row].file_id)

    def _on_item_edited(self, item: QTableWidgetItem) -> None:
        if self._updating_table or not self._plan:
            return
        row = item.row()
        col = item.column()
        if not (0 <= row < len(self._plan.items)):
            return
        prop = self._plan.items[row]
        if col == 0:
            prop.selected = item.checkState() == Qt.CheckState.Checked
        elif col == 2:
            new_rel = item.text().strip().strip("\\/")
            if new_rel and new_rel != prop.target_rel_folder:
                prop.target_rel_folder = new_rel
                prop.new_path = os.path.join(self._plan.root_path, new_rel, prop.new_name)
                prop.action = "move_and_rename" if prop.old_name != prop.new_name else "move"
                # Ghi nhận phản hồi sửa phân loại vào HabitLearner!
                frow = self.controller.repo.get_file_by_id(prop.file_id)
                if frow:
                    self.controller.habit_learner.record_classification_correction(
                        file_name=frow["name"],
                        ai_topic=frow.get("ai_topic") or "",
                        ai_project=frow.get("ai_project") or "",
                        ai_subject=frow.get("ai_subject") or "",
                        chosen_rel_folder=new_rel,
                    )
                    self.controller.toast_requested.emit(
                        f"GỌN AI đã ghi nhớ thói quen phân loại -> '{new_rel}'.",
                        "info",
                        None,
                    )
        elif col == 3:
            new_name = item.text().strip()
            if new_name:
                prop.new_name = new_name
                prop.new_path = os.path.join(self._plan.root_path, prop.target_rel_folder, new_name)
                self.controller.habit_learner.record_naming_feedback(prop.old_name, new_name)

    def _set_all_checked(self, checked: bool) -> None:
        if not self._plan:
            return
        self._updating_table = True
        for i, prop in enumerate(self._plan.items):
            if prop.action != "keep":
                prop.selected = checked
                self.tbl.item(i, 0).setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self._updating_table = False

    def apply_selected_plan(self) -> None:
        if not self._plan:
            return
        chosen = [it for it in self._plan.items if it.selected and it.action != "keep"]
        if not chosen:
            self.controller.toast_requested.emit("Chưa có mục thay đổi nào được chọn.", "info", None)
            return

        ops = [
            PlannedOperation(
                action="rename" if it.action == "rename" else "move",
                old_path=it.old_path,
                new_path=it.new_path,
                expected_size=it.size_bytes,
                expected_mtime_ns=it.mtime_ns,
                reason=it.reason,
            )
            for it in chosen
        ]
        self.btn_apply.setEnabled(False)
        self.controller.execute_operations(
            "organize",
            f"Sắp xếp thông minh {len(ops)} tệp trong '{Path(self._plan.root_path).name}'",
            ops,
            mark_classified=True,
            on_done=lambda _res: self.run_analysis(),
        )

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_analyze.setIcon(get_svg_icon("organize", "#FFFFFF", 15))
        self.btn_apply.setIcon(get_svg_icon("check", "#FFFFFF", 15))
        self.skeleton.apply_theme(p)
        self.empty_banner.apply_theme(p)
