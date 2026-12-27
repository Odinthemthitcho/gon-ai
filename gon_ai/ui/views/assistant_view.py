"""4. Trợ lý AI — Giao diện hội thoại tiếng Việt, truy vấn chỉ mục thực tế & duyệt kế hoạch thao tác an toàn."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gon_ai.ai.assistant import AssistantActionPlan, AssistantResponse
from gon_ai.constants import format_size
from gon_ai.ui.components.widgets import ConfirmCleanupDialog
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon

QUICK_PROMPTS: list[str] = [
    "Tìm file liên quan đồ án của tôi",
    "Tìm bản báo cáo hoàn chỉnh mới nhất",
    "Tìm các file chiếm nhiều dung lượng nhất",
    "Kiểm tra xem máy tôi có file rác nào",
    "Tìm những file đã tải nhiều lần",
    "Phân loại toàn bộ thư mục giúp tôi",
]


class AssistantView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 18)
        lay.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Trợ lý AI tiếng Việt")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Hỏi đáp trực tiếp trên dữ liệu đã lập chỉ mục — mọi kế hoạch chỉnh sửa đều yêu cầu bạn duyệt rõ ràng.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl)
        t_col.addWidget(sub)
        btn_clear = QPushButton("Cuộc trò chuyện mới")
        btn_clear.setObjectName("GhostButton")
        btn_clear.clicked.connect(self._clear_chat)
        hdr.addLayout(t_col, 1)
        hdr.addWidget(btn_clear)
        lay.addLayout(hdr)

        # Gợi ý câu lệnh nhanh (2 hàng x 3 chip gọn gàng, không bị cắt ở 1366px)
        for chunk in (QUICK_PROMPTS[:3], QUICK_PROMPTS[3:6]):
            chips_wrap = QWidget()
            c_lay = QHBoxLayout(chips_wrap)
            c_lay.setContentsMargins(0, 0, 0, 0)
            c_lay.setSpacing(6)
            for prompt in chunk:
                b = QPushButton(prompt)
                b.setObjectName("PillButton")
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda checked=False, q=prompt: self.send_message(q))
                c_lay.addWidget(b)
            c_lay.addStretch()
            lay.addWidget(chips_wrap)

        # Luồng hội thoại
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.chat_container = QWidget()
        self.chat_lay = QVBoxLayout(self.chat_container)
        self.chat_lay.setContentsMargins(4, 8, 8, 8)
        self.chat_lay.setSpacing(12)
        self.chat_lay.addStretch()
        self.scroll.setWidget(self.chat_container)
        lay.addWidget(self.scroll, 1)

        # Thanh nhập câu hỏi
        input_card = QFrame()
        input_card.setObjectName("Card")
        i_lay = QHBoxLayout(input_card)
        i_lay.setContentsMargins(12, 8, 10, 8)
        i_lay.setSpacing(8)
        self.ed_input = QLineEdit()
        self.ed_input.setPlaceholderText("Nhập câu hỏi bằng tiếng Việt (VD: Tìm báo cáo đồ án mới nhất, Kiểm tra file rác)…")
        self.ed_input.setStyleSheet("QLineEdit { border: none; background: transparent; font-size: 13px; }")
        self.ed_input.returnPressed.connect(self._on_send_clicked)
        self.btn_send = QPushButton(" Gửi")
        self.btn_send.setObjectName("PrimaryButton")
        self.btn_send.clicked.connect(self._on_send_clicked)
        i_lay.addWidget(self.ed_input, 1)
        i_lay.addWidget(self.btn_send)
        lay.addWidget(input_card)

        self._add_welcome()

    def _clear_chat(self) -> None:
        while self.chat_lay.count() > 1:
            it = self.chat_lay.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self._add_welcome()

    def _add_welcome(self) -> None:
        self._append_assistant_card(
            AssistantResponse(
                reply_text=(
                    "Xin chào! Tôi là **Trợ lý GỌN AI**. Tôi có thể tìm tệp bằng ngữ nghĩa tiếng Việt, "
                    "kiểm tra tệp rác, lọc bản trùng lặp, đề xuất giải phóng dung lượng hoặc lập kế hoạch sắp xếp thư mục.\n\n"
                    "Hãy chọn một gợi ý phía trên hoặc nhập yêu cầu của bạn bên dưới."
                )
            )
        )

    def _on_send_clicked(self) -> None:
        q = self.ed_input.text().strip()
        if q:
            self.ed_input.clear()
            self.send_message(q)

    def send_message(self, text: str) -> None:
        self._append_user_bubble(text)
        self.btn_send.setEnabled(False)

        def _work():
            return self.controller.assistant.ask(text)

        def _done(resp: AssistantResponse):
            self.btn_send.setEnabled(True)
            self._append_assistant_card(resp)

        def _err(msg: str):
            self.btn_send.setEnabled(True)
            self._append_assistant_card(AssistantResponse(f"Không thể xử lý yêu cầu: {msg}"))

        self.controller.run_async(_work, on_done=_done, on_error=_err)

    def _append_user_bubble(self, text: str) -> None:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(72, 0, 0, 0)
        row.addStretch()
        bubble = QFrame()
        bubble.setObjectName("UserChatBubble")
        p = self._palette
        if p:
            bubble.setStyleSheet(
                f"QFrame#UserChatBubble {{ background-color: {p.accent_soft}; border: 1px solid {p.accent_primary}; border-radius: 14px; }}"
            )
        b_lay = QVBoxLayout(bubble)
        b_lay.setContentsMargins(15, 10, 15, 10)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setStyleSheet("font-weight: 600;")
        b_lay.addWidget(lbl)
        row.addWidget(bubble)
        self.chat_lay.insertWidget(self.chat_lay.count() - 1, wrap)
        self._scroll_bottom()

    def _append_assistant_card(self, resp: AssistantResponse) -> None:
        card = QFrame()
        card.setObjectName("Card")
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(18, 14, 18, 14)
        c_lay.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        lbl_ai = QLabel("GỌN AI")
        lbl_ai.setStyleSheet("font-weight: 700; font-size: 13.5px;")
        lbl_model = QLabel(resp.model_used)
        p = self._palette
        if p:
            lbl_model.setStyleSheet(
                f"background-color: {p.bg_subtle}; color: {p.text_muted}; border-radius: 8px; padding: 2px 8px; font-size: 11px; font-weight: 600;"
            )
        else:
            lbl_model.setObjectName("MutedLabel")
        head.addWidget(lbl_ai)
        head.addStretch()
        head.addWidget(lbl_model)
        c_lay.addLayout(head)

        body = QLabel(resp.reply_text)
        body.setTextFormat(Qt.TextFormat.MarkdownText)
        body.setWordWrap(True)
        c_lay.addWidget(body)

        # Danh sách tệp tương tác trực tiếp
        if resp.files:
            files_box = QFrame()
            files_box.setObjectName("SubtleCard")
            fl = QVBoxLayout(files_box)
            fl.setContentsMargins(10, 8, 10, 8)
            fl.setSpacing(5)
            for f in resp.files[:10]:
                frow = QHBoxLayout()
                frow.setSpacing(8)
                btn_name = QPushButton(str(f.get("name", "")))
                btn_name.setObjectName("GhostButton")
                btn_name.setCursor(Qt.CursorShape.PointingHandCursor)
                btn_name.setStyleSheet("QPushButton { text-align: left; font-weight: 500; }")
                btn_name.clicked.connect(lambda checked=False, item=f: self.controller.file_selected.emit(item))

                lbl_sz = QLabel(format_size(int(f.get("size_bytes", 0))))
                lbl_sz.setObjectName("MutedLabel")
                btn_exp = QPushButton("Explorer")
                btn_exp.setObjectName("GhostButton")
                btn_exp.clicked.connect(lambda checked=False, path=f.get("path", ""): self.controller.open_in_explorer(path))

                frow.addWidget(btn_name, 1)
                frow.addWidget(lbl_sz)
                frow.addWidget(btn_exp)
                fl.addLayout(frow)
            c_lay.addWidget(files_box)

        # Thẻ kế hoạch hành động có kiểm duyệt
        if resp.action_plan:
            plan = resp.action_plan
            p_box = QFrame()
            p_box.setObjectName("SubtleCard")
            pl = QHBoxLayout(p_box)
            pl.setContentsMargins(12, 10, 12, 10)
            p_col = QVBoxLayout()
            p_t = QLabel(plan.title)
            p_t.setStyleSheet("font-weight: 600;")
            p_d = QLabel(plan.description)
            p_d.setObjectName("SecondaryLabel")
            p_d.setWordWrap(True)
            p_col.addWidget(p_t)
            p_col.addWidget(p_d)

            btn_approve = QPushButton("Duyệt & Thực thi")
            btn_approve.setObjectName("PrimaryButton")
            btn_approve.clicked.connect(lambda checked=False, pln=plan, btn=btn_approve: self._approve_plan(pln, btn))
            pl.addLayout(p_col, 1)
            pl.addWidget(btn_approve)
            c_lay.addWidget(p_box)

        self.chat_lay.insertWidget(self.chat_lay.count() - 1, card)
        self._scroll_bottom()

    def _approve_plan(self, plan: AssistantActionPlan, btn: QPushButton) -> None:
        if plan.batch_type in ("cleanup", "dedup") and self._palette:
            dlg_items = [
                {
                    "name": op.old_path.split("\\")[-1],
                    "size_bytes": op.expected_size or 0,
                    "reason": op.reason,
                    "path": op.old_path,
                }
                for op in plan.operations
            ]
            dlg = ConfirmCleanupDialog(dlg_items, self._palette, parent=self)
            if dlg.exec() != dlg.DialogCode.Accepted:
                return

        btn.setEnabled(False)
        btn.setText("Đang thực thi…")
        self.controller.execute_operations(
            plan.batch_type,
            plan.title,
            plan.operations,
            mark_classified=(plan.batch_type == "organize"),
            on_done=lambda res: btn.setText(f"Đã thực thi ({res.succeeded}/{res.total})"),
        )

    def _scroll_bottom(self) -> None:
        sb = self.scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def refresh(self) -> None:
        pass

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_send.setIcon(get_svg_icon("send", "#FFFFFF", 15))
