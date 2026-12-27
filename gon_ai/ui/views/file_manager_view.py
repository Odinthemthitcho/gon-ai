"""2. Trình quản lý file nâng cao — List (Virtualized), Grid, Tree, Multi-Tab, Split-Pane, Drag&Drop, Batch Rename, Tags, Undo/Redo."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import time

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QAction, QColor, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabBar,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import CATEGORY_LABELS_VI, COLOR_TAGS, format_size
from gon_ai.transactions.manager import PlannedOperation
from gon_ai.ui.components.widgets import BatchRenameDialog, ConfirmCleanupDialog, StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import category_icon_name, get_svg_icon

_TAG_HEX = {k: h for k, _, h in COLOR_TAGS}


class VirtualFileTableModel(QAbstractTableModel):
    """Virtual Scrolling TableModel chịu tải hàng trăm nghìn bản ghi không đơ giao diện."""

    HEADERS = ["Tên tệp", "Loại", "Dung lượng", "Ngày sửa đổi", "Thẻ", "Chủ đề AI", "Thư mục"]

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._rows: list[dict] = []
        self._palette: ThemePalette | None = None

    def set_rows(self, rows: list[dict]) -> None:
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def set_palette(self, p: ThemePalette) -> None:
        self._palette = p
        self.layoutChanged.emit()

    def rowCount(self, parent=QModelIndex()) -> int:
        return len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return len(self.HEADERS)

    def row_at(self, row: int) -> dict | None:
        if 0 <= row < len(self._rows):
            return self._rows[row]
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.HEADERS[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        r = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                star = "★ " if r.get("is_favorite") else ""
                return f"{star}{r['name']}"
            if col == 1:
                return CATEGORY_LABELS_VI.get(r["category"], r["category"])
            if col == 2:
                return format_size(int(r["size_bytes"]))
            if col == 3:
                ns = int(r.get("mtime_ns") or 0)
                return datetime.fromtimestamp(ns / 1e9).strftime("%d/%m/%Y %H:%M") if ns else "—"
            if col == 4:
                tag = r.get("color_tag") or "none"
                return "" if tag == "none" else next((lbl for k, lbl, _ in COLOR_TAGS if k == tag), tag)
            if col == 5:
                return r.get("ai_topic") or "—"
            if col == 6:
                return r.get("parent_dir") or ""

        if role == Qt.ItemDataRole.DecorationRole and col == 0 and self._palette:
            return get_svg_icon(category_icon_name(r["category"]), self._palette.accent_primary, 16)

        if role == Qt.ItemDataRole.ForegroundRole and col == 4:
            tag = r.get("color_tag") or "none"
            if tag != "none" and tag in _TAG_HEX:
                return QColor(_TAG_HEX[tag])

        if role == Qt.ItemDataRole.ToolTipRole:
            return r["path"]

        return None


class FileExplorerPane(QWidget):
    """Một khung duyệt tệp độc lập (hỗ trợ List/Grid/Tree, lọc, sắp xếp, kéo thả & context menu)."""

    file_clicked = Signal(int)
    status_updated = Signal(str)

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._current_root_id: int | None = None
        self._current_dir: str | None = None
        self._view_mode = "list"  # list, grid, tree
        self._rows: list[dict] = []
        self.setAcceptDrops(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        # Thanh lọc & đường dẫn của khung
        bar = QHBoxLayout()
        bar.setSpacing(6)
        self.cmb_root = QComboBox()
        self.cmb_root.setMinimumWidth(145)
        self.cmb_root.currentIndexChanged.connect(self._on_root_changed)

        self.cmb_cat = QComboBox()
        self.cmb_cat.addItem("Mọi loại", "all")
        for k, v in CATEGORY_LABELS_VI.items():
            self.cmb_cat.addItem(v, k)
        self.cmb_cat.currentIndexChanged.connect(self.refresh)

        self.cmb_date = QComboBox()
        self.cmb_date.addItem("Mọi thời gian", 0)
        self.cmb_date.addItem("7 ngày qua", 7)
        self.cmb_date.addItem("30 ngày qua", 30)
        self.cmb_date.addItem("90 ngày qua", 90)
        self.cmb_date.currentIndexChanged.connect(self.refresh)

        self.cmb_size = QComboBox()
        self.cmb_size.addItem("Mọi dung lượng", "all")
        self.cmb_size.addItem("> 1 MB", "gt1m")
        self.cmb_size.addItem("> 50 MB", "gt50m")
        self.cmb_size.addItem("< 1 MB", "lt1m")
        self.cmb_size.currentIndexChanged.connect(self.refresh)

        self.cmb_sort = QComboBox()
        self.cmb_sort.addItem("Mới nhất", ("mtime_ns", True))
        self.cmb_sort.addItem("Tên A→Z", ("name", False))
        self.cmb_sort.addItem("Lớn nhất", ("size_bytes", True))
        self.cmb_sort.addItem("Loại tệp", ("category", False))
        self.cmb_sort.currentIndexChanged.connect(self.refresh)

        self.ed_filter = QLineEdit()
        self.ed_filter.setPlaceholderText("Lọc tên hoặc đuôi (.pdf, .docx)…")
        self.ed_filter.textChanged.connect(self.refresh)

        bar.addWidget(self.cmb_root)
        bar.addWidget(self.cmb_cat)
        bar.addWidget(self.cmb_date)
        bar.addWidget(self.cmb_size)
        bar.addWidget(self.cmb_sort)
        bar.addWidget(self.ed_filter, 1)
        lay.addLayout(bar)

        # Đường dẫn đầy đủ hiện hành
        self.lbl_path = QLabel("Tất cả thư mục đang quản lý")
        self.lbl_path.setObjectName("MonoLabel")
        lay.addWidget(self.lbl_path)

        # 3 chế độ hiển thị: List (TableView) / Grid (ListWidget) / Tree (TreeWidget)
        self.stack = QStackedWidget()

        # 0: List (Virtual scrolling)
        self.model = VirtualFileTableModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.table.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.clicked.connect(self._on_table_clicked)
        self.table.doubleClicked.connect(self._on_table_double_clicked)
        self.stack.addWidget(self.table)

        # 1: Grid
        self.grid_list = QListWidget()
        self.grid_list.setViewMode(QListView.ViewMode.IconMode)
        self.grid_list.setIconSize(QSize(40, 40))
        self.grid_list.setGridSize(QSize(132, 92))
        self.grid_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.grid_list.setWordWrap(True)
        self.grid_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid_list.customContextMenuRequested.connect(self._show_context_menu)
        self.grid_list.itemClicked.connect(self._on_grid_clicked)
        self.grid_list.itemDoubleClicked.connect(self._on_grid_double_clicked)
        self.stack.addWidget(self.grid_list)

        # 2: Tree
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Thư mục / Tệp", "Dung lượng", "Loại"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.tree.itemClicked.connect(self._on_tree_clicked)
        self.tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        self.stack.addWidget(self.tree)

        # 3: Empty state
        self.empty_state = StateBanner(
            "files",
            "Không có tệp nào khớp điều kiện",
            "Thêm thư mục quản lý hoặc xóa bộ lọc hiện tại để xem dữ liệu.",
            "Xóa bộ lọc",
        )
        self.empty_state.action_clicked.connect(self.reset_filters)
        self.stack.addWidget(self.empty_state)

        lay.addWidget(self.stack, 1)

    def reload_roots(self) -> None:
        prev = self.cmb_root.currentData()
        self.cmb_root.blockSignals(True)
        self.cmb_root.clear()
        self.cmb_root.addItem("Tất cả thư mục", None)
        for r in self.controller.repo.list_roots():
            self.cmb_root.addItem(r["display_name"], int(r["id"]))
        if prev is not None:
            idx = self.cmb_root.findData(prev)
            if idx >= 0:
                self.cmb_root.setCurrentIndex(idx)
        self.cmb_root.blockSignals(False)
        self._current_root_id = self.cmb_root.currentData()

    def _on_root_changed(self) -> None:
        self._current_root_id = self.cmb_root.currentData()
        self._current_dir = None
        self.refresh()

    def set_view_mode(self, mode: str) -> None:
        self._view_mode = mode
        self._render_current_mode()

    def reset_filters(self) -> None:
        self.cmb_cat.setCurrentIndex(0)
        self.cmb_date.setCurrentIndex(0)
        self.cmb_size.setCurrentIndex(0)
        self.ed_filter.clear()
        self.refresh()

    def refresh(self) -> None:
        cat = self.cmb_cat.currentData()
        days = int(self.cmb_date.currentData() or 0)
        mod_after = int((time.time() - days * 86400) * 1e9) if days > 0 else None

        size_mode = self.cmb_size.currentData()
        min_sz, max_sz = None, None
        if size_mode == "gt1m":
            min_sz = 1024 * 1024
        elif size_mode == "gt50m":
            min_sz = 50 * 1024 * 1024
        elif size_mode == "lt1m":
            max_sz = 1024 * 1024

        sort_by, sort_desc = self.cmb_sort.currentData() or ("mtime_ns", True)
        q_txt = self.ed_filter.text().strip()
        ext_filter = q_txt if q_txt.startswith(".") and " " not in q_txt else None
        name_q = "" if ext_filter else q_txt

        self._rows = self.controller.repo.list_files(
            root_id=self._current_root_id,
            parent_dir=self._current_dir,
            category=cat,
            extension=ext_filter,
            min_size=min_sz,
            max_size=max_sz,
            modified_after_ns=mod_after,
            name_query=name_q,
            sort_by=sort_by,
            sort_desc=sort_desc,
            limit=5000,
        )
        root_label = self.cmb_root.currentText()
        self.lbl_path.setText(self._current_dir or f"Phạm vi: {root_label} ({len(self._rows)} tệp)")
        self._render_current_mode()
        self.status_updated.emit(f"{len(self._rows)} tệp")

    def _render_current_mode(self) -> None:
        if not self._rows:
            self.stack.setCurrentWidget(self.empty_state)
            return

        if self._view_mode == "list":
            self.model.set_rows(self._rows)
            self.stack.setCurrentWidget(self.table)
        elif self._view_mode == "grid":
            self.grid_list.clear()
            accent = self._palette.accent_primary if self._palette else "#0F766E"
            for r in self._rows[:600]:
                it = QListWidgetItem(get_svg_icon(category_icon_name(r["category"]), accent, 36), r["name"])
                it.setData(Qt.ItemDataRole.UserRole, r)
                it.setToolTip(f"{r['path']}\n{format_size(int(r['size_bytes']))}")
                self.grid_list.addItem(it)
            self.stack.setCurrentWidget(self.grid_list)
        else:  # tree
            self.tree.clear()
            dir_nodes: dict[str, QTreeWidgetItem] = {}
            accent = self._palette.accent_primary if self._palette else "#0F766E"
            for r in self._rows[:1500]:
                pdir = r["parent_dir"]
                if pdir not in dir_nodes:
                    d_item = QTreeWidgetItem([Path(pdir).name or pdir, "", "Thư mục"])
                    d_item.setToolTip(0, pdir)
                    d_item.setIcon(0, get_svg_icon("files", accent, 16))
                    self.tree.addTopLevelItem(d_item)
                    dir_nodes[pdir] = d_item
                f_item = QTreeWidgetItem([r["name"], format_size(int(r["size_bytes"])), CATEGORY_LABELS_VI.get(r["category"], r["category"])])
                f_item.setData(0, Qt.ItemDataRole.UserRole, r)
                f_item.setIcon(0, get_svg_icon(category_icon_name(r["category"]), accent, 15))
                dir_nodes[pdir].addChild(f_item)
            self.tree.expandToDepth(0)
            self.stack.setCurrentWidget(self.tree)

    def get_selected_files(self) -> list[dict]:
        if self._view_mode == "list":
            rows = sorted({idx.row() for idx in self.table.selectionModel().selectedRows()})
            return [r for r in (self.model.row_at(i) for i in rows) if r]
        if self._view_mode == "grid":
            return [it.data(Qt.ItemDataRole.UserRole) for it in self.grid_list.selectedItems() if it.data(Qt.ItemDataRole.UserRole)]
        out = []
        for it in self.tree.selectedItems():
            d = it.data(0, Qt.ItemDataRole.UserRole)
            if isinstance(d, dict):
                out.append(d)
        return out

    def _on_table_clicked(self, index: QModelIndex) -> None:
        r = self.model.row_at(index.row())
        if r:
            self.file_clicked.emit(int(r["id"]))

    def _on_table_double_clicked(self, index: QModelIndex) -> None:
        r = self.model.row_at(index.row())
        if r:
            self.controller.open_file_default(r["path"], int(r["id"]))

    def _on_grid_clicked(self, item: QListWidgetItem) -> None:
        r = item.data(Qt.ItemDataRole.UserRole)
        if r:
            self.file_clicked.emit(int(r["id"]))

    def _on_grid_double_clicked(self, item: QListWidgetItem) -> None:
        r = item.data(Qt.ItemDataRole.UserRole)
        if r:
            self.controller.open_file_default(r["path"], int(r["id"]))

    def _on_tree_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        r = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(r, dict):
            self.file_clicked.emit(int(r["id"]))

    def _on_tree_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        r = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(r, dict):
            self.controller.open_file_default(r["path"], int(r["id"]))

    # ---------- Drag & Drop hỗ trợ kéo thả file/thư mục ----------
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if not urls:
            return
        roots = self.controller.repo.list_roots()
        target_dir = self._current_dir
        if not target_dir and self._current_root_id:
            match = next((r["path"] for r in roots if int(r["id"]) == self._current_root_id), None)
            target_dir = match
        if not target_dir and roots:
            target_dir = roots[0]["path"]
        if not target_dir:
            # Nếu kéo thả thư mục khi chưa có root nào, thêm luôn làm thư mục quản lý
            if os.path.isdir(urls[0]):
                ok, msg = self.controller.add_managed_folder(urls[0])
                self.controller.toast_requested.emit(msg, "success" if ok else "warning", None)
            return

        ops = []
        for src in urls:
            if not os.path.exists(src):
                continue
            dst = os.path.join(target_dir, os.path.basename(src))
            if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(dst)):
                continue
            action = "move" if self.controller.permissions.is_within_allowed_roots(src) else "copy"
            ops.append(PlannedOperation(action=action, old_path=src, new_path=dst, reason="Kéo thả vào thư mục"))
        if ops:
            self.controller.execute_operations("drag_drop", f"Kéo thả {len(ops)} mục vào {Path(target_dir).name}", ops)

    # ---------- Menu chuột phải chuyên nghiệp ----------
    def _show_context_menu(self, pos) -> None:
        selected = self.get_selected_files()
        if not selected:
            return
        menu = QMenu(self)
        first = selected[0]

        act_open = menu.addAction("Mở tệp")
        act_explorer = menu.addAction("Mở vị trí trong Windows Explorer")
        menu.addSeparator()
        act_rename = menu.addAction("Đổi tên (F2)")
        act_batch = menu.addAction(f"Đổi tên hàng loạt ({len(selected)} tệp)…")
        act_move = menu.addAction("Di chuyển tới thư mục…")
        act_copy = menu.addAction("Sao chép tới thư mục…")
        menu.addSeparator()
        act_fav = menu.addAction("Bỏ yêu thích" if first.get("is_favorite") else "Đánh dấu yêu thích")

        tag_menu = menu.addMenu("Gắn thẻ màu")
        tag_actions = {}
        for k, lbl, _ in COLOR_TAGS:
            tag_actions[tag_menu.addAction(lbl)] = k

        menu.addSeparator()
        act_trash = menu.addAction("Chuyển vào Thùng rác Windows (Delete)")

        chosen = menu.exec(self.sender().viewport().mapToGlobal(pos) if hasattr(self.sender(), "viewport") else self.mapToGlobal(pos))
        if not chosen:
            return
        if chosen == act_open:
            self.controller.open_file_default(first["path"], int(first["id"]))
        elif chosen == act_explorer:
            self.controller.open_in_explorer(first["path"])
        elif chosen == act_rename:
            self.action_rename_selected()
        elif chosen == act_batch:
            self.action_batch_rename()
        elif chosen == act_move:
            self.action_transfer_selected("move")
        elif chosen == act_copy:
            self.action_transfer_selected("copy")
        elif chosen == act_fav:
            new_val = not bool(first.get("is_favorite"))
            for f in selected:
                self.controller.repo.set_favorite(int(f["id"]), new_val)
            self.controller.data_changed.emit()
        elif chosen in tag_actions:
            tk = tag_actions[chosen]
            for f in selected:
                self.controller.repo.set_color_tag(int(f["id"]), tk)
            self.controller.data_changed.emit()
        elif chosen == act_trash:
            self.action_trash_selected()

    def action_rename_selected(self) -> None:
        sel = self.get_selected_files()
        if not sel:
            return
        f = sel[0]
        new_name, ok = QInputDialog.getText(self, "Đổi tên tệp", "Tên tệp mới:", text=f["name"])
        if not ok or not new_name.strip() or new_name.strip() == f["name"]:
            return
        new_path = os.path.join(f["parent_dir"], new_name.strip())
        self.controller.habit_learner.record_naming_feedback(f["name"], new_name.strip())
        op = PlannedOperation(
            action="rename",
            old_path=f["path"],
            new_path=new_path,
            expected_size=int(f["size_bytes"]),
            expected_mtime_ns=int(f["mtime_ns"]),
            reason="Đổi tên thủ công",
        )
        self.controller.execute_operations("rename", f"Đổi tên '{f['name']}' -> '{new_name.strip()}'", [op])

    def action_batch_rename(self) -> None:
        sel = self.get_selected_files()
        if not sel:
            self.controller.toast_requested.emit("Hãy chọn ít nhất 1 tệp để đổi tên hàng loạt.", "info", None)
            return
        dlg = BatchRenameDialog(sel, parent=self)
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        ops = []
        for f, new_name in dlg.rename_pairs:
            if new_name != f["name"]:
                ops.append(
                    PlannedOperation(
                        action="rename",
                        old_path=f["path"],
                        new_path=os.path.join(f["parent_dir"], new_name),
                        expected_size=int(f["size_bytes"]),
                        expected_mtime_ns=int(f["mtime_ns"]),
                        reason="Đổi tên hàng loạt",
                    )
                )
        if ops:
            self.controller.execute_operations("batch_rename", f"Đổi tên hàng loạt {len(ops)} tệp", ops)

    def action_transfer_selected(self, mode: str) -> None:
        sel = self.get_selected_files()
        if not sel:
            self.controller.toast_requested.emit("Hãy chọn tệp cần thao tác.", "info", None)
            return
        dest_dir = QFileDialog.getExistingDirectory(self, "Chọn thư mục đích")
        if not dest_dir:
            return
        ops = [
            PlannedOperation(
                action=mode,
                old_path=f["path"],
                new_path=os.path.join(dest_dir, f["name"]),
                expected_size=int(f["size_bytes"]),
                expected_mtime_ns=int(f["mtime_ns"]),
                reason=f"{'Di chuyển' if mode == 'move' else 'Sao chép'} thủ công",
            )
            for f in sel
        ]
        verb = "Di chuyển" if mode == "move" else "Sao chép"
        self.controller.execute_operations(mode, f"{verb} {len(ops)} tệp sang {Path(dest_dir).name}", ops)

    def action_trash_selected(self) -> None:
        sel = self.get_selected_files()
        if not sel or not self._palette:
            return
        dlg_items = [
            {"name": f["name"], "size_bytes": f["size_bytes"], "reason": "Người dùng chọn xóa từ Trình quản lý file", "path": f["path"]}
            for f in sel
        ]
        dlg = ConfirmCleanupDialog(dlg_items, self._palette, parent=self)
        if dlg.exec() != dlg.DialogCode.Accepted:
            return
        ops = [
            PlannedOperation(
                action="trash",
                old_path=f["path"],
                expected_size=int(f["size_bytes"]),
                expected_mtime_ns=int(f["mtime_ns"]),
                reason="Người dùng chuyển vào Thùng rác",
            )
            for f in sel
        ]
        self.controller.execute_operations("trash", f"Chuyển {len(ops)} tệp vào Thùng rác", ops)

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.model.set_palette(p)
        self.empty_state.apply_theme(p)
        self._render_current_mode()


class FileManagerView(QWidget):
    """Trình quản lý file đa tab + chia đôi cửa sổ + thanh công cụ đầy đủ."""

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._split_enabled = False
        self._view_mode = "list"

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        # Thanh tiêu đề (Hàng 1) & Công cụ (Hàng 2) — không bị cắt chữ ở 1366x768
        top = QHBoxLayout()
        top.setSpacing(6)
        lbl = QLabel("Trình quản lý file")
        lbl.setObjectName("PageTitle")
        top.addWidget(lbl)
        top.addStretch()

        self.btn_list = QPushButton(" Danh sách")
        self.btn_list.setObjectName("PillButton")
        self.btn_list.clicked.connect(lambda: self._set_mode("list"))

        self.btn_grid = QPushButton(" Lưới")
        self.btn_grid.setObjectName("PillButton")
        self.btn_grid.clicked.connect(lambda: self._set_mode("grid"))

        self.btn_tree = QPushButton(" Cây")
        self.btn_tree.setObjectName("PillButton")
        self.btn_tree.clicked.connect(lambda: self._set_mode("tree"))

        self.btn_split = QPushButton(" Chia đôi")
        self.btn_split.setObjectName("PillButton")
        self.btn_split.setToolTip("Chia đôi cửa sổ quản lý file (Ctrl+\\)")
        self.btn_split.clicked.connect(self.toggle_split_view)

        for b in (self.btn_list, self.btn_grid, self.btn_tree, self.btn_split):
            top.addWidget(b)
        lay.addLayout(top)

        act_bar = QHBoxLayout()
        act_bar.setSpacing(6)
        self.btn_batch = QPushButton(" Đổi tên hàng loạt")
        self.btn_batch.clicked.connect(lambda: self.current_pane().action_batch_rename())

        self.btn_move = QPushButton(" Di chuyển")
        self.btn_move.clicked.connect(lambda: self.current_pane().action_transfer_selected("move"))

        self.btn_undo = QPushButton(" Hoàn tác")
        self.btn_undo.clicked.connect(self.controller.undo_latest_action)

        self.btn_redo = QPushButton(" Làm lại")
        self.btn_redo.clicked.connect(self.controller.redo_latest_action)

        for b in (self.btn_batch, self.btn_move, self.btn_undo, self.btn_redo):
            act_bar.addWidget(b)
        act_bar.addStretch()
        lay.addLayout(act_bar)

        # Thanh đa Tab (Multi-tab)
        tab_row = QHBoxLayout()
        tab_row.setSpacing(4)
        self.tab_bar = QTabBar()
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setExpanding(False)
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_bar.tabCloseRequested.connect(self._close_tab)

        self.btn_new_tab = QPushButton("+ Tab mới")
        self.btn_new_tab.setObjectName("GhostButton")
        self.btn_new_tab.setToolTip("Mở thêm tab quản lý file (Ctrl+T)")
        self.btn_new_tab.clicked.connect(self.add_new_tab)

        tab_row.addWidget(self.tab_bar, 1)
        tab_row.addWidget(self.btn_new_tab)
        lay.addLayout(tab_row)

        # Vùng chia đôi: Trái = Stack các tab; Phải = Khung thứ 2 khi bật Split-pane
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.tab_stack = QStackedWidget()
        self.secondary_pane = FileExplorerPane(controller)
        self.secondary_pane.file_clicked.connect(self.controller.file_selected.emit)
        self.secondary_pane.hide()

        self.splitter.addWidget(self.tab_stack)
        self.splitter.addWidget(self.secondary_pane)
        lay.addWidget(self.splitter, 1)

        self._panes: list[FileExplorerPane] = []
        self.add_new_tab()
        self._set_mode("list")

    def add_new_tab(self) -> None:
        pane = FileExplorerPane(self.controller)
        pane.file_clicked.connect(self.controller.file_selected.emit)
        pane.set_view_mode(self._view_mode)
        if self._palette:
            pane.apply_theme(self._palette)
        pane.reload_roots()
        pane.refresh()
        idx = self.tab_stack.addWidget(pane)
        self._panes.append(pane)
        tab_idx = self.tab_bar.addTab(f"Tab {len(self._panes)}")
        self.tab_bar.setCurrentIndex(tab_idx)
        self.tab_stack.setCurrentIndex(idx)

    def _close_tab(self, index: int) -> None:
        if len(self._panes) <= 1:
            return
        pane = self._panes.pop(index)
        self.tab_stack.removeWidget(pane)
        pane.deleteLater()
        self.tab_bar.removeTab(index)

    def _on_tab_changed(self, index: int) -> None:
        if 0 <= index < self.tab_stack.count():
            self.tab_stack.setCurrentIndex(index)

    def current_pane(self) -> FileExplorerPane:
        idx = self.tab_stack.currentIndex()
        if 0 <= idx < len(self._panes):
            return self._panes[idx]
        return self._panes[0]

    def _set_mode(self, mode: str) -> None:
        self._view_mode = mode
        for key, btn in (("list", self.btn_list), ("grid", self.btn_grid), ("tree", self.btn_tree)):
            btn.setProperty("active", key == mode)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        for p in self._panes:
            p.set_view_mode(mode)
        self.secondary_pane.set_view_mode(mode)

    def toggle_split_view(self) -> None:
        self._split_enabled = not self._split_enabled
        self.secondary_pane.setVisible(self._split_enabled)
        self.btn_split.setProperty("active", self._split_enabled)
        self.btn_split.style().unpolish(self.btn_split)
        self.btn_split.style().polish(self.btn_split)
        if self._split_enabled:
            self.secondary_pane.reload_roots()
            self.secondary_pane.refresh()

    def refresh(self) -> None:
        for p in self._panes:
            p.reload_roots()
            p.refresh()
        if self._split_enabled:
            self.secondary_pane.reload_roots()
            self.secondary_pane.refresh()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_list.setIcon(get_svg_icon("list", p.text_secondary, 14))
        self.btn_grid.setIcon(get_svg_icon("grid", p.text_secondary, 14))
        self.btn_tree.setIcon(get_svg_icon("tree", p.text_secondary, 14))
        self.btn_split.setIcon(get_svg_icon("split", p.text_secondary, 14))
        self.btn_batch.setIcon(get_svg_icon("edit", p.text_primary, 14))
        self.btn_move.setIcon(get_svg_icon("move", p.text_primary, 14))
        self.btn_undo.setIcon(get_svg_icon("undo", p.text_primary, 14))
        self.btn_redo.setIcon(get_svg_icon("redo", p.text_primary, 14))
        for pane in self._panes:
            pane.apply_theme(p)
        self.secondary_pane.apply_theme(p)
