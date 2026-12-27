"""Các thành phần cơ bản: MetricCard, StateBanner, SkeletonLoader, ToastManager & các hộp thoại chuyên dụng."""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import re

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.security.file_guard import sanitize_windows_filename
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon, get_svg_pixmap


class MetricCard(QFrame):
    """Thẻ chỉ số KPI 2.0 kèm huy hiệu biểu tượng màu ngữ nghĩa và hiệu ứng nổi tinh tế."""

    clicked = Signal()

    def __init__(
        self,
        label: str,
        value: str = "0",
        subtitle: str = "",
        icon_name: str = "dashboard",
        tone: str = "accent",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        self.icon_name = icon_name
        self.tone = tone
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(124)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(15, 11, 15, 11)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.lbl_title = QLabel(label)
        self.lbl_title.setObjectName("KpiLabel")
        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(30, 30)
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.lbl_title, 1)
        top.addWidget(self.lbl_icon)
        lay.addLayout(top)

        self.lbl_value = QLabel(value)
        self.lbl_value.setObjectName("KpiValue")
        self.lbl_value.setFixedHeight(30)
        lay.addWidget(self.lbl_value)

        self.lbl_sub = QLabel(subtitle)
        self.lbl_sub.setObjectName("MutedLabel")
        self.lbl_sub.setWordWrap(True)
        lay.addWidget(self.lbl_sub)
        lay.addStretch()

    def set_data(self, value: str, subtitle: str = "") -> None:
        self.lbl_value.setText(value)
        if subtitle:
            self.lbl_sub.setText(subtitle)
            self.lbl_sub.show()
        else:
            self.lbl_sub.hide()

    def apply_theme(self, p: ThemePalette, accent_override: str | None = None) -> None:
        is_dark = p.name == "dark"
        tone_map = {
            "accent": (p.accent_primary, p.accent_soft),
            "info": (p.info, p.info_soft),
            "success": (p.success, p.success_soft),
            "warning": (p.warning, p.warning_soft),
            "danger": (p.danger, p.danger_soft),
            "violet": ("#A78BFA" if is_dark else "#7C3AED", "#251E40" if is_dark else "#F3E8FF"),
        }
        fg, bg = tone_map.get(self.tone, (p.accent_primary, p.accent_soft))
        if accent_override:
            fg = accent_override
        self.lbl_icon.setStyleSheet(f"background-color: {bg}; border-radius: 9px;")
        self.lbl_icon.setPixmap(get_svg_pixmap(self.icon_name, fg, 16))

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class StateBanner(QFrame):
    """Trạng thái chuẩn cho: Chưa có dữ liệu, Đang quét, Không có kết quả, hoặc Lỗi."""

    action_clicked = Signal()

    def __init__(
        self,
        icon_name: str,
        title: str,
        description: str,
        action_text: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._icon_name = icon_name

        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(32, 36, 32, 36)
        lay.setSpacing(10)

        self.lbl_icon = QLabel()
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_icon)

        self.lbl_title = QLabel(title)
        self.lbl_title.setObjectName("SectionTitle")
        self.lbl_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_title)

        self.lbl_desc = QLabel(description)
        self.lbl_desc.setObjectName("PageSubtitle")
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setMaximumWidth(480)
        self.lbl_desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_desc)

        self.btn_action = QPushButton(action_text)
        self.btn_action.setObjectName("PrimaryButton")
        self.btn_action.clicked.connect(self.action_clicked.emit)
        if not action_text:
            self.btn_action.hide()
        lay.addWidget(self.btn_action, 0, Qt.AlignmentFlag.AlignCenter)

    def set_state(self, icon_name: str, title: str, description: str, action_text: str = "", palette: ThemePalette | None = None) -> None:
        self._icon_name = icon_name
        self.lbl_title.setText(title)
        self.lbl_desc.setText(description)
        if action_text:
            self.btn_action.setText(action_text)
            self.btn_action.show()
        else:
            self.btn_action.hide()
        if palette:
            self.apply_theme(palette)

    def apply_theme(self, p: ThemePalette) -> None:
        self.lbl_icon.setFixedSize(62, 62)
        self.lbl_icon.setStyleSheet(f"background-color: {p.accent_soft}; border-radius: 31px;")
        self.lbl_icon.setPixmap(get_svg_pixmap(self._icon_name, p.accent_primary, 30))


class SkeletonLoader(QWidget):
    """Hiệu ứng loading skeleton nhẹ nhàng khi tác vụ đang xử lý."""

    def __init__(self, rows: int = 4, parent=None) -> None:
        super().__init__(parent)
        self._rows = rows
        self._phase = 0.0
        self._base_color = QColor("#E2E6ED")
        self._hi_color = QColor("#F1F3F6")
        self.setMinimumHeight(rows * 34 + 16)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._timer.start(45)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def apply_theme(self, p: ThemePalette) -> None:
        self._base_color = QColor(p.bg_subtle)
        self._hi_color = QColor(p.bg_hover)
        self.update()

    def _tick(self) -> None:
        self._phase = (self._phase + 0.06) % 2.0
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = abs(1.0 - self._phase)
        r = int(self._base_color.red() + (self._hi_color.red() - self._base_color.red()) * t)
        g = int(self._base_color.green() + (self._hi_color.green() - self._base_color.green()) * t)
        b = int(self._base_color.blue() + (self._hi_color.blue() - self._base_color.blue()) * t)
        col = QColor(r, g, b)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(col)

        w = self.width()
        for i in range(self._rows):
            y = 8 + i * 34
            bar_w = int(w * (0.92 if i % 2 == 0 else 0.72))
            painter.drawRoundedRect(8, y, max(bar_w - 16, 40), 20, 6, 6)
        painter.end()


class ToastBanner(QFrame):
    """Thông báo nổi nhẹ ở góc dưới phải, có nút Hoàn tác nhanh khi phù hợp."""

    undo_clicked = Signal(int)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("ToastBanner")
        self._undo_txn_id: int | None = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)

        self.lbl_icon = QLabel()
        self.lbl_msg = QLabel()
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setMaximumWidth(360)

        self.btn_undo = QPushButton("Hoàn tác")
        self.btn_undo.setObjectName("GhostButton")
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_undo.hide()

        self.btn_close = QPushButton()
        self.btn_close.setObjectName("GhostButton")
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.clicked.connect(self.hide)

        lay.addWidget(self.lbl_icon)
        lay.addWidget(self.lbl_msg, 1)
        lay.addWidget(self.btn_undo)
        lay.addWidget(self.btn_close)

        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._anim = QPropertyAnimation(self._effect, b"opacity", self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self.hide()

    def _on_undo(self) -> None:
        if self._undo_txn_id is not None:
            self.undo_clicked.emit(self._undo_txn_id)
        self.hide()

    def show_toast(self, message: str, level: str, palette: ThemePalette, undo_txn_id: int | None = None) -> None:
        colors = {
            "success": (palette.success, palette.success_soft, "check"),
            "warning": (palette.warning, palette.warning_soft, "alert"),
            "danger": (palette.danger, palette.danger_soft, "alert"),
            "info": (palette.accent_primary, palette.bg_elevated, "organize"),
        }
        fg, bg, icon_name = colors.get(level, colors["info"])
        self.setStyleSheet(
            f"QFrame#ToastBanner {{ background-color: {bg}; border: 1px solid {fg}; border-radius: 9px; }}"
        )
        self.lbl_icon.setPixmap(get_svg_pixmap(icon_name, fg, 18))
        self.btn_close.setIcon(get_svg_icon("x", palette.text_muted, 14))
        self.lbl_msg.setText(message)
        self._undo_txn_id = undo_txn_id
        if undo_txn_id:
            self.btn_undo.show()
        else:
            self.btn_undo.hide()

        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._anim.stop()
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.start()
        self._hide_timer.start(4800)

    def reposition(self) -> None:
        p = self.parentWidget()
        if not p:
            return
        self.adjustSize()
        x = max(16, p.width() - self.width() - 24)
        y = max(16, p.height() - self.height() - 24)
        self.move(x, y)


class ConfirmCleanupDialog(QDialog):
    """Hộp thoại xác nhận dọn dẹp BẮT BUỘC: hiển thị danh sách tệp, dung lượng, lý do & cơ chế Recycle Bin."""

    def __init__(self, items: list[dict], palette: ThemePalette, title: str = "Xác nhận chuyển vào Thùng rác Windows", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(780, 460)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        total_bytes = sum(int(i.get("size_bytes", 0)) for i in items)
        header = QLabel(f"Bạn sắp chuyển {len(items)} mục ({format_size(total_bytes)}) vào Windows Recycle Bin")
        header.setObjectName("SectionTitle")
        lay.addWidget(header)

        safety_box = QFrame()
        safety_box.setObjectName("SubtleCard")
        s_lay = QHBoxLayout(safety_box)
        s_lay.setContentsMargins(12, 8, 12, 8)
        s_icon = QLabel()
        s_icon.setPixmap(get_svg_pixmap("shield", palette.accent_primary, 18))
        s_txt = QLabel(
            "Bảo vệ dữ liệu: Mọi tệp được chuyển an toàn vào Windows Recycle Bin (có thể khôi phục). "
            "Nếu Recycle Bin không khả dụng, hệ thống sẽ dừng ngay và tuyệt đối KHÔNG xóa vĩnh viễn."
        )
        s_txt.setWordWrap(True)
        s_lay.addWidget(s_icon)
        s_lay.addWidget(s_txt, 1)
        lay.addWidget(safety_box)

        table = QTableWidget(len(items), 4)
        table.setHorizontalHeaderLabels(["Tên tệp / Thư mục", "Dung lượng", "Lý do phát hiện", "Đường dẫn"])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)

        for idx, it in enumerate(items):
            table.setItem(idx, 0, QTableWidgetItem(str(it.get("name", ""))))
            table.setItem(idx, 1, QTableWidgetItem(format_size(int(it.get("size_bytes", 0)))))
            table.setItem(idx, 2, QTableWidgetItem(str(it.get("reason", ""))))
            table.setItem(idx, 3, QTableWidgetItem(str(it.get("path", ""))))
        lay.addWidget(table, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        btn_cancel = QPushButton("Hủy bỏ")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton(f"Chuyển {len(items)} mục vào Thùng rác")
        btn_ok.setObjectName("DangerButton")
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)


class BatchRenameDialog(QDialog):
    """Hộp thoại đổi tên hàng loạt có xem trước trực tiếp (Tiền tố, Hậu tố, Tìm & Thay thế, Đánh số)."""

    def __init__(self, files: list[dict], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Đổi tên hàng loạt")
        self.resize(720, 480)
        self._files = files
        self.rename_pairs: list[tuple[dict, str]] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        row1 = QHBoxLayout()
        self.ed_find = QLineEdit()
        self.ed_find.setPlaceholderText("Tìm chuỗi...")
        self.ed_replace = QLineEdit()
        self.ed_replace.setPlaceholderText("Thay bằng...")
        row1.addWidget(QLabel("Tìm:"))
        row1.addWidget(self.ed_find, 1)
        row1.addWidget(QLabel("Thay:"))
        row1.addWidget(self.ed_replace, 1)
        lay.addLayout(row1)

        row2 = QHBoxLayout()
        self.ed_prefix = QLineEdit()
        self.ed_prefix.setPlaceholderText("Tiền tố (VD: 2026_)")
        self.ed_suffix = QLineEdit()
        self.ed_suffix.setPlaceholderText("Hậu tố (VD: _final)")
        self.chk_seq = QCheckBox("Đánh số thứ tự")
        self.spn_start = QSpinBox()
        self.spn_start.setRange(1, 9999)
        self.spn_start.setValue(1)
        row2.addWidget(QLabel("Tiền tố:"))
        row2.addWidget(self.ed_prefix, 1)
        row2.addWidget(QLabel("Hậu tố:"))
        row2.addWidget(self.ed_suffix, 1)
        row2.addWidget(self.chk_seq)
        row2.addWidget(self.spn_start)
        lay.addLayout(row2)

        self.table = QTableWidget(len(files), 2)
        self.table.setHorizontalHeaderLabels(["Tên hiện tại", "Tên mới (Xem trước)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.table, 1)

        for w in (self.ed_find, self.ed_replace, self.ed_prefix, self.ed_suffix):
            w.textChanged.connect(self._update_preview)
        self.chk_seq.toggled.connect(self._update_preview)
        self.spn_start.valueChanged.connect(self._update_preview)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("Áp dụng đổi tên")
        btns.button(QDialogButtonBox.StandardButton.Ok).setObjectName("PrimaryButton")
        btns.button(QDialogButtonBox.StandardButton.Cancel).setText("Hủy")
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self._update_preview()

    def _update_preview(self) -> None:
        find_s = self.ed_find.text()
        rep_s = self.ed_replace.text()
        pref = self.ed_prefix.text()
        suff = self.ed_suffix.text()
        use_seq = self.chk_seq.isChecked()
        start_num = self.spn_start.value()

        self.rename_pairs.clear()
        for idx, f in enumerate(self._files):
            old_name = f["name"]
            p = Path(old_name)
            stem = p.stem
            ext = p.suffix
            if find_s:
                stem = stem.replace(find_s, rep_s)
            stem = f"{pref}{stem}{suff}"
            if use_seq:
                stem = f"{stem}_{start_num + idx:02d}"
            new_name = sanitize_windows_filename(stem, fallback=p.stem) + ext
            self.rename_pairs.append((f, new_name))
            self.table.setItem(idx, 0, QTableWidgetItem(old_name))
            self.table.setItem(idx, 1, QTableWidgetItem(new_name))


class CompareFilesDialog(QDialog):
    """Giao diện so sánh song song 2 tệp (metadata, hình ảnh hoặc diff nội dung văn bản)."""

    def __init__(self, comp: dict, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("So sánh song song hai tệp")
        self.resize(960, 620)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        left = comp["left"]
        right = comp["right"]

        badge_text = (
            "Nội dung giống hệt nhau (SHA-256 trùng khớp 100%)"
            if comp.get("identical_content")
            else f"Chênh lệch dung lượng: {format_size(abs(comp.get('size_diff_bytes', 0)))}"
        )
        lbl_head = QLabel(badge_text)
        lbl_head.setObjectName("SectionTitle")
        lay.addWidget(lbl_head)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        for side_label, f in (("Tệp A (Trái)", left), ("Tệp B (Phải)", right)):
            panel = QFrame()
            panel.setObjectName("Card")
            p_lay = QVBoxLayout(panel)
            p_lay.setContentsMargins(12, 12, 12, 12)
            p_lay.setSpacing(6)

            t = QLabel(f"{side_label}: {f['name']}")
            t.setObjectName("SectionTitle")
            t.setWordWrap(True)
            p_lay.addWidget(t)

            mtime_s = datetime.fromtimestamp(int(f["mtime_ns"]) / 1e9).strftime("%Y-%m-%d %H:%M") if f.get("mtime_ns") else "-"
            meta_lbl = QLabel(
                f"Đường dẫn: {f['path']}\n"
                f"Dung lượng: {format_size(int(f['size_bytes']))}  ·  Sửa đổi: {mtime_s}\n"
                f"SHA-256: {(f.get('sha256') or 'Chưa tính')[:28]}"
            )
            meta_lbl.setObjectName("SecondaryLabel")
            meta_lbl.setWordWrap(True)
            p_lay.addWidget(meta_lbl)

            if f["category"] == "image" and os.path.isfile(f["path"]):
                img_lbl = QLabel()
                img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                pm = QPixmap(f["path"])
                if not pm.isNull():
                    img_lbl.setPixmap(pm.scaled(400, 260, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                p_lay.addWidget(img_lbl, 1)
            else:
                txt = QPlainTextEdit()
                txt.setReadOnly(True)
                txt.setPlainText((f.get("extracted_text") or "(Không có nội dung văn bản)")[:8000])
                p_lay.addWidget(txt, 1)
            splitter.addWidget(panel)

        lay.addWidget(splitter, 1)

        if comp.get("diff_lines"):
            lay.addWidget(QLabel("Khác biệt chi tiết (Unified Diff):"))
            diff_box = QPlainTextEdit()
            diff_box.setReadOnly(True)
            diff_box.setMaximumHeight(160)
            diff_box.setPlainText("\n".join(comp["diff_lines"]))
            lay.addWidget(diff_box)

        btn_close = QPushButton("Đóng")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, 0, Qt.AlignmentFlag.AlignRight)
