"""7. File trùng lặp — Phát hiện 4 cấp độ, so sánh song song 2 tệp, đề xuất bản giữ & chống xóa sạch bản gốc."""

from __future__ import annotations

from datetime import datetime
import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.core.duplicate_detector import DuplicateGroupInfo, DuplicateMemberInfo
from gon_ai.transactions.manager import PlannedOperation
from gon_ai.ui.components.widgets import CompareFilesDialog, ConfirmCleanupDialog
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon

_DUP_TABS: list[tuple[str, str]] = [
    ("exact", "Trùng hoàn toàn (SHA-256)"),
    ("similar_doc", "Tài liệu tương tự"),
    ("similar_image", "Ảnh gần giống"),
    ("version_cluster", "Các phiên bản khác nhau"),
    ("same_name_diff", "Cùng tên, khác nội dung"),
]


class DuplicatesView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._trees: dict[str, QTreeWidget] = {}
        self._groups_by_type: dict[str, list[DuplicateGroupInfo]] = {}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        lbl = QLabel("Phát hiện tệp trùng lặp 4 cấp độ")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Xác minh SHA-256 + byte trước khi kết luận, tách biệt hardlink, so sánh song song và luôn giữ ít nhất 1 bản.")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        lay.addWidget(lbl)
        lay.addWidget(sub)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_scan = QPushButton(" Quét trùng lặp")
        self.btn_scan.setObjectName("PrimaryButton")
        self.btn_scan.clicked.connect(self.run_scan)

        self.btn_compare = QPushButton(" So sánh song song")
        self.btn_compare.clicked.connect(self.compare_current_group)

        self.btn_smart_sel = QPushButton(" Chọn bản dư an toàn")
        self.btn_smart_sel.clicked.connect(self.smart_select_exact)

        self.btn_clean = QPushButton(" Dọn bản đã chọn (Thùng rác)")
        self.btn_clean.setObjectName("DangerButton")
        self.btn_clean.clicked.connect(self.clean_checked)

        act_row.addWidget(self.btn_scan)
        act_row.addWidget(self.btn_compare)
        act_row.addWidget(self.btn_smart_sel)
        act_row.addWidget(self.btn_clean)
        act_row.addStretch()
        lay.addLayout(act_row)

        self.lbl_summary = QLabel("Nhấn 'Quét trùng lặp' để phân tích toàn bộ 4 cấp độ trùng lặp.")
        self.lbl_summary.setObjectName("SecondaryLabel")
        lay.addWidget(self.lbl_summary)

        self.tabs = QTabWidget()
        for key, title in _DUP_TABS:
            tree = QTreeWidget()
            tree.setHeaderLabels(["Tệp / Nhóm", "Dung lượng", "Độ tương đồng", "Đề xuất AI", "Đường dẫn"])
            tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
            tree.header().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
            tree.header().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
            tree.setColumnWidth(0, 260)
            tree.itemClicked.connect(self._on_tree_clicked)
            self._trees[key] = tree
            self.tabs.addTab(tree, title)

        lay.addWidget(self.tabs, 1)

    def run_scan(self) -> None:
        self.btn_scan.setEnabled(False)
        self.lbl_summary.setText("Đang quét trùng lặp Cấp 1 → Cấp 4 (Kích thước → Partial → SHA-256 + Byte → Ngữ nghĩa/dHash)…")

        def _work():
            return self.controller.dup_detector.scan_all()

        def _done(_res):
            self.btn_scan.setEnabled(True)
            self.refresh()
            self.controller.data_changed.emit()

        self.controller.run_async(_work, on_done=_done)

    def refresh(self) -> None:
        total_reclaim = 0
        counts = {}
        for idx, (key, title) in enumerate(_DUP_TABS):
            groups = self.controller.dup_detector.list_groups(key)
            self._groups_by_type[key] = groups
            counts[key] = len(groups)
            if key == "exact":
                total_reclaim = sum(g.reclaimable_bytes for g in groups)
            self.tabs.setTabText(idx, f"{title} ({len(groups)})")

            tree = self._trees[key]
            tree.clear()
            for g in groups:
                reclaim_txt = f" · Giải phóng {format_size(g.reclaimable_bytes)}" if g.reclaimable_bytes > 0 else ""
                g_item = QTreeWidgetItem([
                    f"Nhóm #{g.group_id} ({len(g.members)} tệp{reclaim_txt})",
                    format_size(g.total_size),
                    "",
                    "Nhấp đúp hoặc nhấn 'So sánh song song'",
                    g.signature,
                ])
                g_item.setData(0, Qt.ItemDataRole.UserRole, ("group", g))
                tree.addTopLevelItem(g_item)

                for m in g.members:
                    badge = "[GIỮ] " if m.is_recommended_keep else ("[Hardlink] " if m.is_hardlink_shared else "")
                    c_item = QTreeWidgetItem([
                        f"{badge}{m.name}",
                        format_size(m.size_bytes),
                        f"{int(m.similarity * 100)}%",
                        m.keep_reason,
                        m.path,
                    ])
                    c_item.setData(0, Qt.ItemDataRole.UserRole, ("member", g, m))
                    # Không cho tích tự động trên nhóm tương tự/phiên bản/cùng tên; vẫn cho người dùng tự cân nhắc tích từng mục trừ hardlink
                    if not m.is_hardlink_shared:
                        c_item.setFlags(c_item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                        c_item.setCheckState(0, Qt.CheckState.Unchecked)
                    g_item.addChild(c_item)
                g_item.setExpanded(True)

        self.lbl_summary.setText(
            f"Trùng hoàn toàn: {counts.get('exact', 0)} nhóm (giải phóng {format_size(total_reclaim)})  ·  "
            f"Tương tự: {counts.get('similar_doc', 0) + counts.get('similar_image', 0)} nhóm  ·  "
            f"Phiên bản: {counts.get('version_cluster', 0)} nhóm  ·  "
            f"Cùng tên khác nội dung: {counts.get('same_name_diff', 0)} nhóm"
        )

    def _on_tree_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == "member":
            m: DuplicateMemberInfo = data[2]
            self.controller.file_selected.emit(m.file_id)

    def smart_select_exact(self) -> None:
        """Chỉ tự động chọn bản dư trong tab Trùng hoàn toàn (SHA-256), LUÔN giữ lại bản chính!"""
        self.tabs.setCurrentIndex(0)
        tree = self._trees["exact"]
        selected_cnt = 0
        for gi in range(tree.topLevelItemCount()):
            g_item = tree.topLevelItem(gi)
            for ci in range(g_item.childCount()):
                c_item = g_item.child(ci)
                data = c_item.data(0, Qt.ItemDataRole.UserRole)
                if not data or data[0] != "member":
                    continue
                m: DuplicateMemberInfo = data[2]
                if not m.is_recommended_keep and not m.is_hardlink_shared:
                    c_item.setCheckState(0, Qt.CheckState.Checked)
                    selected_cnt += 1
                else:
                    c_item.setCheckState(0, Qt.CheckState.Unchecked)
        self.controller.toast_requested.emit(
            f"Đã chọn {selected_cnt} bản sao trùng hoàn toàn (luôn giữ lại bản chính của mỗi nhóm).",
            "info",
            None,
        )

    def compare_current_group(self) -> None:
        key = _DUP_TABS[self.tabs.currentIndex()][0]
        tree = self._trees[key]
        cur = tree.currentItem()
        group: DuplicateGroupInfo | None = None
        if cur:
            data = cur.data(0, Qt.ItemDataRole.UserRole)
            if data:
                group = data[1]
        if group is None:
            groups = self._groups_by_type.get(key, [])
            group = groups[0] if groups else None
        if not group or len(group.members) < 2:
            self.controller.toast_requested.emit("Chọn một nhóm có ít nhất 2 tệp để so sánh song song.", "info", None)
            return

        comp = self.controller.dup_detector.compare_two_files(group.members[0].file_id, group.members[1].file_id)
        if "error" in comp:
            self.controller.toast_requested.emit(comp["error"], "warning", None)
            return
        dlg = CompareFilesDialog(comp, parent=self)
        dlg.exec()

    def clean_checked(self) -> None:
        if not self._palette:
            return
        key = _DUP_TABS[self.tabs.currentIndex()][0]
        tree = self._trees[key]
        ops: list[PlannedOperation] = []
        dlg_items: list[dict] = []

        for gi in range(tree.topLevelItemCount()):
            g_item = tree.topLevelItem(gi)
            checked_in_group: list[DuplicateMemberInfo] = []
            total_in_group = g_item.childCount()
            for ci in range(total_in_group):
                c_item = g_item.child(ci)
                if c_item.checkState(0) == Qt.CheckState.Checked:
                    data = c_item.data(0, Qt.ItemDataRole.UserRole)
                    if data and data[0] == "member":
                        checked_in_group.append(data[2])

            # Quy tắc an toàn bắt buộc: trong nhóm trùng hoàn toàn, KHÔNG BAO GIỜ xóa toàn bộ các bản!
            if key == "exact" and len(checked_in_group) >= total_in_group and total_in_group > 0:
                self.controller.toast_requested.emit(
                    "An toàn dữ liệu: Bạn phải giữ lại ít nhất 1 bản trong mỗi nhóm trùng lặp hoàn toàn!",
                    "warning",
                    None,
                )
                return

            for m in checked_in_group:
                if os.path.exists(m.path):
                    dlg_items.append(
                        {"name": m.name, "size_bytes": m.size_bytes, "reason": m.keep_reason, "path": m.path}
                    )
                    ops.append(
                        PlannedOperation(
                            action="trash",
                            old_path=m.path,
                            expected_size=m.size_bytes,
                            expected_mtime_ns=m.mtime_ns,
                            reason=m.keep_reason,
                        )
                    )

        if not ops:
            self.controller.toast_requested.emit("Chưa chọn bản trùng lặp nào để dọn.", "info", None)
            return

        dlg = ConfirmCleanupDialog(dlg_items, self._palette, parent=self)
        if dlg.exec() != dlg.DialogCode.Accepted:
            return

        self.controller.execute_operations(
            "dedup",
            f"Dọn {len(ops)} bản trùng lặp vào Windows Recycle Bin",
            ops,
            on_done=lambda _res: self.run_scan(),
        )

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_scan.setIcon(get_svg_icon("duplicates", "#FFFFFF", 15))
        self.btn_compare.setIcon(get_svg_icon("split", p.text_primary, 15))
        self.btn_smart_sel.setIcon(get_svg_icon("check", p.accent_primary, 15))
        self.btn_clean.setIcon(get_svg_icon("trash", p.danger, 15))
