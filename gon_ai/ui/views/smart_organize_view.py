"""3. Sắp xếp thông minh 2.0 — Cloud AI (Gemini 2.5 + Vision) tự phân tích, sắp xếp 1 chạm hoặc xem Trước/Sau theo yêu cầu tiếng Việt."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.ai.classifier import OrganizePlan, OrganizeProposalItem
from gon_ai.transactions.manager import PlannedOperation
from gon_ai.ui.components.widgets import SkeletonLoader, StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon


class SmartOrganizeView(QWidget):
    _progress_signal = Signal(str)

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._plans: list[OrganizePlan] = []
        self._flat_items: list[tuple[OrganizePlan, OrganizeProposalItem]] = []
        self._last_txn_ids: list[int] = []
        self._updating_table = False

        self._progress_signal.connect(self._on_progress_text)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        # Header + trạng thái Cloud AI trực tiếp
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Sắp xếp thông minh bằng AI")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Cloud AI (Gemini 2.5 + Vision) trực tiếp đọc tài liệu, nhìn hình ảnh, tự thiết kế cây thư mục & sắp xếp an toàn có Hoàn tác.")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        t_col.addWidget(lbl)
        t_col.addWidget(sub)

        self.btn_ai_badge = QPushButton(" Cloud AI")
        self.btn_ai_badge.setObjectName("PillButton")
        self.btn_ai_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_badge.setToolTip("Nhấn để kiểm tra hoặc đổi cấu hình Cloud AI")
        self.btn_ai_badge.clicked.connect(lambda: self.controller.navigate_requested.emit("settings"))

        hdr.addLayout(t_col, 1)
        hdr.addWidget(self.btn_ai_badge, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(hdr)

        # Bảng điều khiển AI 3 hàng gọn gàng
        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        c_outer = QVBoxLayout(ctrl_card)
        c_outer.setContentsMargins(16, 12, 16, 12)
        c_outer.setSpacing(10)

        # Hàng 1: Chọn thư mục + 2 chế độ AI (Tự làm 1 chạm / Đề xuất xem trước) + Áp dụng + Hoàn tác
        c_row1 = QHBoxLayout()
        c_row1.setSpacing(8)
        self.cmb_root = QComboBox()
        self.cmb_root.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_root.setMinimumWidth(190)

        self.btn_auto_ai = QPushButton(" AI tự sắp xếp ngay")
        self.btn_auto_ai.setObjectName("PrimaryButton")
        self.btn_auto_ai.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_auto_ai.setToolTip("Quét tệp mới -> Cloud AI + Vision đọc hiểu -> Tự động sắp xếp ngay (có Hoàn tác 1 chạm)")
        self.btn_auto_ai.clicked.connect(self.run_ai_auto_organize)

        self.btn_analyze = QPushButton(" AI đề xuất trước")
        self.btn_analyze.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_analyze.setToolTip("Để AI phân tích và hiện bảng Trước → Sau cho bạn duyệt hoặc sửa trước khi chạy")
        self.btn_analyze.clicked.connect(self.run_analysis)

        self.btn_apply = QPushButton(" Áp dụng đã chọn")
        self.btn_apply.setObjectName("PrimaryButton")
        self.btn_apply.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_apply.setEnabled(False)
        self.btn_apply.hide()
        self.btn_apply.clicked.connect(self.apply_selected_plan)

        self.btn_undo_ai = QPushButton(" Hoàn tác vừa sắp")
        self.btn_undo_ai.setObjectName("PillButton")
        self.btn_undo_ai.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo_ai.hide()
        self.btn_undo_ai.clicked.connect(self._undo_last_ai_run)

        c_row1.addWidget(QLabel("Thư mục:"))
        c_row1.addWidget(self.cmb_root, 1)
        c_row1.addWidget(self.btn_auto_ai)
        c_row1.addWidget(self.btn_analyze)
        c_row1.addWidget(self.btn_apply)
        c_row1.addWidget(self.btn_undo_ai)
        c_outer.addLayout(c_row1)

        # Hàng 2: Yêu cầu tùy chỉnh bằng tiếng Việt cho AI (tùy chọn)
        c_row2 = QHBoxLayout()
        c_row2.setSpacing(8)
        self.ed_instruction = QLineEdit()
        self.ed_instruction.setPlaceholderText(
            "Yêu cầu riêng cho AI (tùy chọn) — VD: Gom tài liệu theo từng môn học, tách riêng ảnh biên lai và bộ cài phần mềm…"
        )
        self.ed_instruction.returnPressed.connect(self.run_ai_auto_organize)
        c_row2.addWidget(QLabel("Chỉ dẫn AI:"))
        c_row2.addWidget(self.ed_instruction, 1)
        c_outer.addLayout(c_row2)

        # Hàng 3: Tùy chọn xử lý (ngắn gọn, không bị cắt ở 1366px)
        c_row3 = QHBoxLayout()
        c_row3.setSpacing(16)
        self.chk_rename = QCheckBox("AI tự đổi tên tệp vô nghĩa")
        self.chk_rename.setToolTip("Chỉ đổi tên tệp chung chung như Document (12), z59..., 123456; giữ nguyên tên tệp đã có ý nghĩa")
        self.chk_rename.setChecked(True)
        self.chk_rescan = QCheckBox("Quét tệp mới trước khi gọi AI")
        self.chk_rescan.setChecked(True)
        self.chk_unclassified = QCheckBox("Chỉ tệp chưa phân loại")
        self.chk_unclassified.setChecked(False)
        c_row3.addWidget(self.chk_rename)
        c_row3.addWidget(self.chk_rescan)
        c_row3.addWidget(self.chk_unclassified)
        c_row3.addStretch()
        c_outer.addLayout(c_row3)
        lay.addWidget(ctrl_card)

        # Thanh tiến trình trực tiếp khi AI đang đọc hiểu & sắp xếp
        self.progress_row = QFrame()
        self.progress_row.setObjectName("SubtleCard")
        pr_lay = QHBoxLayout(self.progress_row)
        pr_lay.setContentsMargins(14, 8, 14, 8)
        pr_lay.setSpacing(12)
        self.prog_bar = QProgressBar()
        self.prog_bar.setRange(0, 0)
        self.prog_bar.setFixedWidth(130)
        self.prog_bar.setFixedHeight(7)
        self.prog_bar.setTextVisible(False)
        self.lbl_progress = QLabel("AI đang khởi động…")
        self.lbl_progress.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        pr_lay.addWidget(self.prog_bar)
        pr_lay.addWidget(self.lbl_progress, 1)
        self.progress_row.hide()
        lay.addWidget(self.progress_row)

        self.lbl_summary = QLabel("Nhấn 'AI tự sắp xếp ngay' để Cloud AI tự đọc hiểu, đổi tên và gom gọn toàn bộ thư mục — hoặc nhấn 'AI đề xuất trước' để xem bảng Trước → Sau.")
        self.lbl_summary.setObjectName("SecondaryLabel")
        self.lbl_summary.setWordWrap(True)
        lay.addWidget(self.lbl_summary)

        self.skeleton = SkeletonLoader(rows=5)
        self.skeleton.hide()
        lay.addWidget(self.skeleton)

        self.empty_banner = StateBanner(
            "organize",
            "Sẵn sàng để AI tự sắp xếp toàn bộ thư mục",
            "Cloud AI (Gemini 2.5 Flash + Vision) sẽ đọc văn bản PDF/Word/Excel/Slide và nhìn trực tiếp ảnh Zalo, biên lai, chụp màn hình để phân loại chuẩn xác — luôn bảo vệ dự án lập trình và có nút Hoàn tác 1 chạm.",
            "AI tự sắp xếp ngay",
        )
        self.empty_banner.action_clicked.connect(self.run_ai_auto_organize)
        lay.addWidget(self.empty_banner)

        # Vùng kết quả Trước & Sau: Trái = Cây thư mục; Phải = Bảng chi tiết từng tệp
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.hide()

        left_box = QFrame()
        left_box.setObjectName("Card")
        l_lay = QVBoxLayout(left_box)
        l_lay.setContentsMargins(14, 12, 14, 12)
        l_lay.setSpacing(8)
        self.lbl_tree_title = QLabel("Cây thư mục AI")
        self.lbl_tree_title.setObjectName("SectionTitle")
        l_lay.addWidget(self.lbl_tree_title)
        self.tree_folders = QTreeWidget()
        self.tree_folders.setIndentation(14)
        self.tree_folders.setHeaderLabels(["Nhóm thư mục", "Loại"])
        self.tree_folders.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree_folders.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        l_lay.addWidget(self.tree_folders, 1)

        right_box = QFrame()
        right_box.setObjectName("Card")
        r_lay = QVBoxLayout(right_box)
        r_lay.setContentsMargins(14, 12, 14, 12)
        r_lay.setSpacing(8)
        r_head = QHBoxLayout()
        self.lbl_tbl_title = QLabel("Xem trước Trước → Sau (nhấp đúp để sửa)")
        self.lbl_tbl_title.setObjectName("SectionTitle")
        r_head.addWidget(self.lbl_tbl_title, 1)
        self.btn_sel_all = QPushButton("Chọn tất cả")
        self.btn_sel_all.setObjectName("GhostButton")
        self.btn_sel_all.clicked.connect(lambda: self._set_all_checked(True))
        self.btn_sel_none = QPushButton("Bỏ chọn")
        self.btn_sel_none.setObjectName("GhostButton")
        self.btn_sel_none.clicked.connect(lambda: self._set_all_checked(False))
        r_head.addWidget(self.btn_sel_all)
        r_head.addWidget(self.btn_sel_none)
        r_lay.addLayout(r_head)

        self.tbl = QTableWidget(0, 6)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(34)
        self.tbl.setShowGrid(False)
        self.tbl.setHorizontalHeaderLabels(["Chọn", "Tệp hiện tại", "Thư mục đích", "Tên mới", "Tin cậy", "Lý do AI"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.tbl.setColumnWidth(1, 145)
        self.tbl.setColumnWidth(2, 155)
        self.tbl.setColumnWidth(3, 155)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.itemChanged.connect(self._on_item_edited)
        self.tbl.cellClicked.connect(self._on_row_clicked)
        r_lay.addWidget(self.tbl, 1)

        self.splitter.addWidget(left_box)
        self.splitter.addWidget(right_box)
        self.splitter.setSizes([270, 750])
        lay.addWidget(self.splitter, 1)

    def refresh(self) -> None:
        prev = self.cmb_root.currentData()
        self.cmb_root.clear()
        roots = self.controller.repo.list_roots()
        if len(roots) > 1:
            self.cmb_root.addItem(f"Tất cả thư mục đang quản lý ({len(roots)} thư mục)", -1)
        for r in roots:
            self.cmb_root.addItem(f"{r['display_name']}  ({r['path']})", int(r["id"]))
        if prev is not None:
            idx = self.cmb_root.findData(prev)
            if idx >= 0:
                self.cmb_root.setCurrentIndex(idx)

        st = self.controller.ai_provider.probe_status()
        ai_txt = f" {st.label}" + (" + Vision" if st.vision_available else "")
        self.btn_ai_badge.setText(ai_txt)
        self.btn_ai_badge.setProperty("active", st.active_backend in ("gemini", "openai_compat"))
        self.btn_ai_badge.style().unpolish(self.btn_ai_badge)
        self.btn_ai_badge.style().polish(self.btn_ai_badge)

    def _on_progress_text(self, msg: str) -> None:
        self.lbl_progress.setText(msg)
        self.lbl_summary.setText(msg)

    def _selected_roots(self) -> list[dict]:
        roots = self.controller.repo.list_roots()
        sel_id = self.cmb_root.currentData()
        if sel_id is None:
            return []
        if int(sel_id) == -1:
            return roots
        return [r for r in roots if int(r["id"]) == int(sel_id)]

    def _set_busy(self, busy: bool) -> None:
        self.btn_auto_ai.setEnabled(not busy)
        self.btn_analyze.setEnabled(not busy)
        self.cmb_root.setEnabled(not busy)
        self.ed_instruction.setEnabled(not busy)
        if busy:
            self.btn_apply.setEnabled(False)
            self.empty_banner.hide()
            self.splitter.hide()
            self.progress_row.show()
            self.skeleton.show()
        else:
            self.progress_row.hide()
            self.skeleton.hide()

    def run_analysis(self) -> None:
        """Chế độ AI đề xuất trước (xem & chỉnh sửa Trước → Sau rồi duyệt)."""
        self._start_ai_organize_flow(auto_execute=False)

    def run_ai_auto_organize(self) -> None:
        """Chế độ 1 chạm: Quét tệp mới -> Cloud AI + Vision đọc hiểu -> Tự động sắp xếp ngay (có Hoàn tác)."""
        self._start_ai_organize_flow(auto_execute=True)

    def _start_ai_organize_flow(self, *, auto_execute: bool) -> None:
        target_roots = self._selected_roots()
        if not target_roots:
            self.controller.toast_requested.emit("Hãy thêm ít nhất một thư mục trước khi cho AI sắp xếp.", "warning", None)
            return

        self._set_busy(True)
        self.btn_undo_ai.hide()
        rename_gen = self.chk_rename.isChecked()
        rescan_first = self.chk_rescan.isChecked()
        only_uncl = self.chk_unclassified.isChecked()
        instruction = self.ed_instruction.text().strip()

        def _work():
            plans: list[OrganizePlan] = []
            txn_ids: list[int] = []
            moved_total = 0

            for idx, r in enumerate(target_roots, start=1):
                rid = int(r["id"])
                rname = r["display_name"]
                if rescan_first:
                    self._progress_signal.emit(f"Đang quét nhanh tệp mới trong '{rname}' ({idx}/{len(target_roots)})…")
                    self.controller.indexer.index_root(
                        rid,
                        r["path"],
                        run_ocr=self.controller.settings.ai.enable_ocr,
                        use_llm=False,
                    )

                self._progress_signal.emit(f"AI đang đọc hiểu & phân loại '{rname}' ({idx}/{len(target_roots)})…")
                plan = self.controller.organizer.build_plan(
                    rid,
                    rename_generic_files=rename_gen,
                    only_unclassified=only_uncl,
                    use_llm=True,
                    custom_instruction=instruction,
                    on_progress=self._progress_signal.emit,
                )
                plans.append(plan)

                if auto_execute:
                    actionable = [it for it in plan.items if it.action != "keep"]
                    if actionable:
                        self._progress_signal.emit(
                            f"AI đang tự động sắp xếp {len(actionable)} tệp trong '{rname}'…"
                        )
                        ops = [
                            PlannedOperation(
                                action="rename" if it.action == "rename" else "move",
                                old_path=it.old_path,
                                new_path=it.new_path,
                                expected_size=it.size_bytes,
                                expected_mtime_ns=it.mtime_ns,
                                reason=it.reason,
                            )
                            for it in actionable
                        ]
                        res = self.controller.txn_manager.execute_batch(
                            "organize",
                            f"AI tự sắp xếp {len(ops)} tệp trong '{rname}'",
                            ops,
                            mark_classified=True,
                        )
                        if res.succeeded > 0:
                            txn_ids.append(res.transaction_id)
                            moved_total += res.succeeded

            return plans, txn_ids, moved_total, auto_execute

        def _done(result):
            plans, txn_ids, moved_total, was_auto = result
            self._set_busy(False)
            self._plans = plans
            self._last_txn_ids = txn_ids
            self._render_plans(plans, executed=was_auto, moved_total=moved_total)
            if was_auto and moved_total > 0:
                self.controller.data_changed.emit()
                self.controller.notifications_changed.emit()
                self.btn_undo_ai.show()
                self.controller.toast_requested.emit(
                    f"AI đã tự động sắp xếp xong {moved_total} tệp gọn gàng!",
                    "success",
                    txn_ids[-1] if txn_ids else None,
                )
            elif was_auto:
                self.controller.toast_requested.emit(
                    "Thư mục đã gọn gàng sẵn — không cần di chuyển thêm tệp nào.",
                    "info",
                    None,
                )

        def _err(msg: str):
            self._set_busy(False)
            self.lbl_summary.setText(f"Lỗi khi AI sắp xếp: {msg}")
            self.controller.toast_requested.emit(f"Lỗi khi AI sắp xếp: {msg}", "danger", None)

        self.controller.run_async(_work, on_done=_done, on_error=_err)

    def _render_plans(self, plans: list[OrganizePlan], *, executed: bool = False, moved_total: int = 0) -> None:
        self._flat_items = []
        all_folders: list[str] = []
        reused: set[str] = set()
        models: list[str] = []
        total_analyzed = 0
        total_protected = 0

        for pl in plans:
            total_analyzed += pl.total_analyzed
            total_protected += pl.skipped_protected
            if pl.model_used and pl.model_used not in models:
                models.append(pl.model_used)
            root_prefix = Path(pl.root_path).name if len(plans) > 1 else ""
            for f in pl.proposed_folders:
                full_f = os.path.join(root_prefix, f) if root_prefix else f
                if full_f not in all_folders:
                    all_folders.append(full_f)
            for rf in pl.reused_folders:
                reused.add(os.path.join(root_prefix, rf) if root_prefix else rf)
            for it in pl.items:
                self._flat_items.append((pl, it))

        model_str = " · ".join(models) or "Cloud AI"
        actionable_count = sum(1 for _, it in self._flat_items if it.action != "keep")

        if executed:
            self.lbl_summary.setText(
                f"Đã hoàn tất: AI tự động sắp xếp {moved_total} tệp vào {len(all_folders)} nhóm thư mục "
                f"(bảo vệ nguyên vẹn {total_protected} tệp hệ thống/dự án). [{model_str}]"
            )
        else:
            self.lbl_summary.setText(
                f"Đã phân tích {total_analyzed} tệp (bảo vệ {total_protected} tệp hệ thống/dự án). "
                f"AI đề xuất tổ chức {actionable_count} tệp vào {len(all_folders)} nhóm thư mục. [{model_str}]"
            )

        if not self._flat_items:
            self.empty_banner.set_state(
                "check",
                "Thư mục đã gọn gàng hoặc thuộc vùng bảo vệ",
                self.lbl_summary.text(),
                "AI tự sắp xếp ngay",
                self._palette,
            )
            self.empty_banner.show()
            self.splitter.hide()
            self.btn_apply.hide()
            return

        self.empty_banner.hide()
        self.splitter.show()
        self.btn_apply.setVisible(not executed and actionable_count > 0)
        self.btn_apply.setEnabled(not executed and actionable_count > 0)
        self.btn_sel_all.setVisible(not executed)
        self.btn_sel_none.setVisible(not executed)
        self.lbl_tbl_title.setText(
            "Nhật ký các tệp AI vừa sắp xếp xong"
            if executed
            else "Xem trước Trước → Sau (nhấp đúp để sửa)"
        )

        # Cây thư mục AI thiết kế
        self.tree_folders.clear()
        accent = self._palette.accent_primary if self._palette else "#0D9488"
        node_map: dict[str, QTreeWidgetItem] = {}
        for rel in sorted(all_folders):
            parts = Path(rel).parts
            parent_item = None
            acc = ""
            for p_seg in parts:
                acc = os.path.join(acc, p_seg) if acc else p_seg
                if acc not in node_map:
                    status = "Có sẵn" if acc in reused else ("Đã tạo" if executed else "Mới")
                    it = QTreeWidgetItem([p_seg, status])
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
        self.tbl.setRowCount(len(self._flat_items))
        self.tbl.setHorizontalHeaderLabels(
            ["Trạng thái" if executed else "Chọn", "Tệp gốc", "Thư mục đích", "Tên mới", "Tin cậy", "Lý do AI"]
        )
        for i, (pl, it) in enumerate(self._flat_items):
            if executed:
                st_txt = "Đã sắp ✓" if it.action != "keep" else "Giữ nguyên"
                c0 = QTableWidgetItem(st_txt)
                c0.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                self.tbl.setItem(i, 0, c0)
            else:
                chk_item = QTableWidgetItem()
                chk_item.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
                chk_item.setCheckState(Qt.CheckState.Checked if it.selected else Qt.CheckState.Unchecked)
                self.tbl.setItem(i, 0, chk_item)

            old_it = QTableWidgetItem(it.old_name)
            old_it.setToolTip(it.old_path)
            old_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 1, old_it)

            rel_display = (
                f"{Path(pl.root_path).name}\\{it.target_rel_folder}" if len(plans) > 1 else it.target_rel_folder
            )
            folder_it = QTableWidgetItem(rel_display)
            if executed:
                folder_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 2, folder_it)

            new_it = QTableWidgetItem(it.new_name)
            if executed:
                new_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 3, new_it)

            conf_it = QTableWidgetItem(f"{int(it.confidence * 100)}%")
            conf_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 4, conf_it)

            reason_it = QTableWidgetItem(it.reason)
            reason_it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
            self.tbl.setItem(i, 5, reason_it)
        self._updating_table = False

    def _on_row_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._flat_items):
            self.controller.file_selected.emit(self._flat_items[row][1].file_id)

    def _on_item_edited(self, item: QTableWidgetItem) -> None:
        if self._updating_table:
            return
        row = item.row()
        col = item.column()
        if not (0 <= row < len(self._flat_items)):
            return
        plan, prop = self._flat_items[row]
        if col == 0:
            prop.selected = item.checkState() == Qt.CheckState.Checked
        elif col == 2:
            new_rel = item.text().strip().strip("\\/")
            if new_rel and new_rel != prop.target_rel_folder:
                prop.target_rel_folder = new_rel
                prop.new_path = os.path.join(plan.root_path, new_rel, prop.new_name)
                prop.action = "move_and_rename" if prop.old_name != prop.new_name else "move"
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
                prop.new_path = os.path.join(plan.root_path, prop.target_rel_folder, new_name)
                self.controller.habit_learner.record_naming_feedback(prop.old_name, new_name)

    def _set_all_checked(self, checked: bool) -> None:
        self._updating_table = True
        for i, (_pl, prop) in enumerate(self._flat_items):
            if prop.action != "keep":
                prop.selected = checked
                it0 = self.tbl.item(i, 0)
                if it0:
                    it0.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        self._updating_table = False

    def apply_selected_plan(self) -> None:
        chosen = [(pl, it) for pl, it in self._flat_items if it.selected and it.action != "keep"]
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
            for _pl, it in chosen
        ]
        self.btn_apply.setEnabled(False)

        def _after_apply(res):
            self._last_txn_ids = [res.transaction_id] if res.succeeded > 0 else []
            self._render_plans(self._plans, executed=True, moved_total=res.succeeded)
            if self._last_txn_ids:
                self.btn_undo_ai.show()

        self.controller.execute_operations(
            "organize",
            f"Sắp xếp thông minh {len(ops)} tệp bằng AI",
            ops,
            mark_classified=True,
            on_done=_after_apply,
        )

    def _undo_last_ai_run(self) -> None:
        if not self._last_txn_ids:
            return
        total_undone = 0
        for tid in reversed(self._last_txn_ids):
            res = self.controller.txn_manager.undo_transaction(tid)
            total_undone += res.succeeded
        self._last_txn_ids = []
        self.btn_undo_ai.hide()
        self.controller.data_changed.emit()
        self.controller.toast_requested.emit(
            f"Đã hoàn tác {total_undone} tệp về vị trí cũ an toàn.",
            "success",
            None,
        )

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_ai_badge.setIcon(get_svg_icon("cpu", p.accent_primary, 15))
        self.btn_auto_ai.setIcon(get_svg_icon("organize", "#FFFFFF", 15))
        self.btn_analyze.setIcon(get_svg_icon("search", p.text_primary, 15))
        self.btn_apply.setIcon(get_svg_icon("check", "#FFFFFF", 15))
        self.btn_undo_ai.setIcon(get_svg_icon("undo", p.text_primary, 14))
        self.skeleton.apply_theme(p)
        self.empty_banner.apply_theme(p)
