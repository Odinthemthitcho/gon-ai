"""6. Dọn dẹp hệ thống 2.0 — Cloud AI thẩm định 4 nhóm theo bằng chứng thực tế, tự dọn an toàn 1 chạm vào Windows Recycle Bin."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QProgressBar,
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
    _progress_signal = Signal(str)

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._tier_tables: dict[int, QTableWidget] = {}
        self._tier_data: dict[int, list[dict]] = {1: [], 2: [], 3: [], 4: []}

        self._progress_signal.connect(self._on_progress_text)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        # Header + trạng thái Cloud AI trực tiếp
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Dọn dẹp hệ thống bằng AI")
        lbl.setObjectName("PageTitle")
        sub = QLabel(
            "Cloud AI thẩm định từng tệp nghi rác theo 4 nhóm bằng chứng thực tế — chỉ chuyển vào Windows Recycle Bin, tuyệt đối không xóa vĩnh viễn."
        )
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

        # Bảng điều khiển AI dọn dẹp (2 hàng thoáng rộng ở 1366px)
        ctrl_card = QFrame()
        ctrl_card.setObjectName("Card")
        c_outer = QVBoxLayout(ctrl_card)
        c_outer.setContentsMargins(16, 12, 16, 12)
        c_outer.setSpacing(10)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_ai_auto_clean = QPushButton(" AI tự quét && dọn an toàn")
        self.btn_ai_auto_clean.setObjectName("PrimaryButton")
        self.btn_ai_auto_clean.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ai_auto_clean.setToolTip(
            "Quét tệp mới -> Cloud AI thẩm định 4 nhóm -> Tự động chuyển các mục rác Nhóm 1 an toàn vào Windows Recycle Bin"
        )
        self.btn_ai_auto_clean.clicked.connect(self.run_ai_auto_cleanup)

        self.btn_scan = QPushButton(" AI phân tích trước")
        self.btn_scan.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_scan.setToolTip("Để Cloud AI phân tích 4 nhóm rác và hiển thị cho bạn xem kỹ trước khi dọn")
        self.btn_scan.clicked.connect(self.run_junk_scan)

        self.btn_ignore = QPushButton(" Bỏ qua && Giữ lại")
        self.btn_ignore.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ignore.clicked.connect(self.ignore_selected)

        self.btn_clean = QPushButton(" Dọn mục đã chọn")
        self.btn_clean.setObjectName("DangerButton")
        self.btn_clean.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clean.clicked.connect(self.clean_selected)

        act_row.addWidget(self.btn_ai_auto_clean)
        act_row.addWidget(self.btn_scan)
        act_row.addWidget(self.btn_ignore)
        act_row.addWidget(self.btn_clean)
        act_row.addStretch()
        c_outer.addLayout(act_row)

        instr_row = QHBoxLayout()
        instr_row.setSpacing(8)
        self.ed_instruction = QLineEdit()
        self.ed_instruction.setPlaceholderText(
            "Chỉ dẫn cho AI dọn dẹp (tùy chọn) — VD: Giữ lại toàn bộ tệp PDF và bộ cài VSCode, chỉ dọn file tạm & bản trùng…"
        )
        self.ed_instruction.returnPressed.connect(self.run_ai_auto_cleanup)
        instr_row.addWidget(QLabel("Chỉ dẫn AI:"))
        instr_row.addWidget(self.ed_instruction, 1)
        c_outer.addLayout(instr_row)
        lay.addWidget(ctrl_card)

        # Thanh tiến trình trực tiếp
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
        self.lbl_progress = QLabel("AI đang kiểm tra…")
        self.lbl_progress.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        pr_lay.addWidget(self.prog_bar)
        pr_lay.addWidget(self.lbl_progress, 1)
        self.progress_row.hide()
        lay.addWidget(self.progress_row)

        # Thẻ nhận định tóm tắt từ Cloud AI
        self.ai_note_card = QFrame()
        self.ai_note_card.setObjectName("SubtleCard")
        an_lay = QHBoxLayout(self.ai_note_card)
        an_lay.setContentsMargins(14, 9, 14, 9)
        an_lay.setSpacing(10)
        self.lbl_ai_note = QLabel()
        self.lbl_ai_note.setWordWrap(True)
        self.lbl_ai_note.setStyleSheet("font-size: 12.5px; font-weight: 500;")
        self.btn_open_trash = QPushButton("Xem Thùng rác")
        self.btn_open_trash.setObjectName("PillButton")
        self.btn_open_trash.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_trash.clicked.connect(lambda: self.controller.navigate_requested.emit("trash"))
        an_lay.addWidget(self.lbl_ai_note, 1)
        an_lay.addWidget(self.btn_open_trash)
        self.ai_note_card.hide()
        lay.addWidget(self.ai_note_card)

        # Thanh tóm tắt 4 nhóm
        self.lbl_summary = QLabel("Nhấn 'AI tự quét & dọn an toàn' để AI tự kiểm tra & dọn rác vào Thùng rác, hoặc nhấn 'AI phân tích trước' để xem 4 nhóm.")
        self.lbl_summary.setObjectName("SecondaryLabel")
        self.lbl_summary.setWordWrap(True)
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
            tbl.verticalHeader().setDefaultSectionSize(34)
            tbl.setShowGrid(False)
            tbl.setHorizontalHeaderLabels([
                "Chọn", "Tên tệp", "Dung lượng", "Ngày sửa", "Lý do AI / Bằng chứng",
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
            tbl.horizontalHeader().setSectionResizeMode(8, QHeaderView.ResizeMode.Stretch)
            tbl.setColumnWidth(1, 135)
            tbl.setColumnWidth(4, 235)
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

    def _on_progress_text(self, msg: str) -> None:
        self.lbl_progress.setText(msg)
        self.lbl_summary.setText(msg)

    def _set_busy(self, busy: bool) -> None:
        self.btn_ai_auto_clean.setEnabled(not busy)
        self.btn_scan.setEnabled(not busy)
        self.btn_ignore.setEnabled(not busy)
        self.btn_clean.setEnabled(not busy)
        self.ed_instruction.setEnabled(not busy)
        self.progress_row.setVisible(busy)

    def run_junk_scan(self) -> None:
        """Chế độ AI phân tích & thẩm định 4 nhóm trước (chưa xóa ngay)."""
        self._start_ai_cleanup_flow(auto_clean_safe=False)

    def run_ai_auto_cleanup(self) -> None:
        """Chế độ 1 chạm: Quét mới -> Cloud AI thẩm định 4 nhóm -> Tự chuyển Nhóm 1 an toàn vào Windows Recycle Bin."""
        self._start_ai_cleanup_flow(auto_clean_safe=True)

    def _start_ai_cleanup_flow(self, *, auto_clean_safe: bool) -> None:
        roots = self.controller.repo.list_roots()
        if not roots:
            self.controller.toast_requested.emit("Hãy thêm ít nhất một thư mục trước khi cho AI dọn dẹp.", "warning", None)
            return

        self._set_busy(True)
        instruction = self.ed_instruction.text().strip()

        def _work():
            # 1. Quét nhanh cập nhật tệp mới trên các thư mục được cấp phép
            for idx, r in enumerate(roots, start=1):
                self._progress_signal.emit(f"Đang quét nhanh tệp mới trong '{r['display_name']}' ({idx}/{len(roots)})…")
                self.controller.indexer.index_root(
                    int(r["id"]),
                    r["path"],
                    run_ocr=False,
                    use_llm=False,
                )

            # 2. Quét trùng lặp 4 cấp + bằng chứng rác 4 nhóm + Cloud AI thẩm định
            self._progress_signal.emit("Đang xác minh trùng lặp SHA-256 & 4 nhóm tệp rác…")
            self.controller.dup_detector.scan_all()
            findings = self.controller.junk_detector.analyze(
                use_llm=True,
                custom_instruction=instruction,
                on_progress=self._progress_signal.emit,
            )
            ai_summary = self.controller.junk_detector.last_ai_summary
            ai_model = self.controller.junk_detector.last_ai_model

            cleaned_count = 0
            reclaimed_bytes = 0

            # 3. Nếu người dùng chọn 1 chạm "AI tự quét & dọn an toàn" -> chuyển Nhóm 1 rủi ro thấp vào Recycle Bin
            if auto_clean_safe:
                safe_targets = [
                    f for f in findings
                    if f.tier == 1
                    and f.risk_level == "low"
                    and not f.is_ignored
                    and os.path.exists(f.target_path)
                ]
                if safe_targets:
                    self._progress_signal.emit(
                        f"AI đang chuyển an toàn {len(safe_targets)} mục rác Nhóm 1 vào Windows Recycle Bin…"
                    )
                    ops = [
                        PlannedOperation(
                            action="trash",
                            old_path=f.target_path,
                            expected_size=f.size_bytes if not f.is_dir else None,
                            reason=f.reason,
                        )
                        for f in safe_targets
                    ]
                    res = self.controller.txn_manager.execute_batch(
                        "cleanup",
                        f"AI tự dọn an toàn {len(ops)} tệp rác vào Windows Recycle Bin",
                        ops,
                    )
                    cleaned_count = res.succeeded
                    reclaimed_bytes = res.reclaimed_bytes
                    # Cập nhật lại chỉ mục rác sau khi dọn
                    self.controller.junk_detector.analyze(use_llm=False)

            return cleaned_count, reclaimed_bytes, ai_summary, ai_model, auto_clean_safe

        def _done(result):
            cleaned_count, reclaimed_bytes, ai_summary, ai_model, was_auto = result
            self._set_busy(False)
            self.refresh()
            self.controller.data_changed.emit()
            self.controller.notifications_changed.emit()

            if was_auto and cleaned_count > 0:
                note = (
                    f"[{ai_model}] AI đã dọn an toàn {cleaned_count} mục ({format_size(reclaimed_bytes)}) "
                    f"vào Windows Recycle Bin (có thể khôi phục bất kỳ lúc nào)."
                )
                if ai_summary:
                    note = f"{note} {ai_summary}"
                self.lbl_ai_note.setText(note)
                self.ai_note_card.show()
                self.controller.toast_requested.emit(
                    f"AI đã dọn an toàn {cleaned_count} tệp rác ({format_size(reclaimed_bytes)}) vào Thùng rác Windows!",
                    "success",
                    None,
                )
            elif was_auto:
                note = f"[{ai_model}] {ai_summary}" if ai_summary else f"[{ai_model}] Không phát hiện thêm mục rác Nhóm 1 an toàn nào cần dọn."
                self.lbl_ai_note.setText(note)
                self.ai_note_card.show()
                self.controller.toast_requested.emit(
                    "Máy bạn đã sạch tệp rác an toàn Nhóm 1! (Kiểm tra Nhóm 2 nếu muốn xem mục cần duyệt tay).",
                    "info",
                    None,
                )
            else:
                if ai_summary:
                    self.lbl_ai_note.setText(f"[{ai_model}] {ai_summary}")
                    self.ai_note_card.show()
                self.controller.toast_requested.emit(
                    f"AI đã hoàn tất thẩm định 4 nhóm tệp rác [{ai_model}].",
                    "info",
                    None,
                )

        def _err(msg: str):
            self._set_busy(False)
            self.lbl_summary.setText(f"Lỗi khi AI dọn dẹp: {msg}")
            self.controller.toast_requested.emit(f"Lỗi khi AI dọn dẹp: {msg}", "danger", None)

        self.controller.run_async(_work, on_done=_done, on_error=_err)

    def refresh(self) -> None:
        st = self.controller.ai_provider.probe_status()
        self.btn_ai_badge.setText(f" {st.label}")
        self.btn_ai_badge.setProperty("active", st.active_backend in ("gemini", "openai_compat"))
        self.btn_ai_badge.style().unpolish(self.btn_ai_badge)
        self.btn_ai_badge.style().polish(self.btn_ai_badge)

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
            f"Nhóm 3 (Lưu trữ / Giữ): {len(by_tier[3])} mục  ·  "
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
        self.btn_ai_badge.setIcon(get_svg_icon("cpu", p.accent_primary, 15))
        self.btn_ai_auto_clean.setIcon(get_svg_icon("cleanup", "#FFFFFF", 15))
        self.btn_scan.setIcon(get_svg_icon("search", p.text_primary, 15))
        self.btn_ignore.setIcon(get_svg_icon("shield", p.text_primary, 15))
        self.btn_clean.setIcon(get_svg_icon("trash", p.danger, 15))
