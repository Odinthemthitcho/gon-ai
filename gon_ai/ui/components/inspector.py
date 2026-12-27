"""Thanh thông tin chi tiết bên phải (Inspector Panel) có thể đóng/mở linh hoạt."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import CATEGORY_LABELS_VI, COLOR_TAGS, format_size
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import category_icon_name, get_svg_icon, get_svg_pixmap


class FileInspectorPanel(QWidget):
    """Hiển thị xem trước nội dung, đường dẫn đầy đủ, metadata, thẻ màu, phân tích AI và tài liệu liên quan."""

    related_file_clicked = Signal(int)

    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.setObjectName("InspectorPanel")
        self.setFixedWidth(296)
        self.setAutoFillBackground(True)
        self._current_file: dict | None = None
        self._palette: ThemePalette | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Header
        head = QWidget()
        head.setFixedHeight(44)
        h_lay = QHBoxLayout(head)
        h_lay.setContentsMargins(14, 8, 10, 8)
        lbl_h = QLabel("Chi tiết tệp")
        lbl_h.setObjectName("SectionTitle")
        self.btn_close = QPushButton()
        self.btn_close.setObjectName("GhostButton")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.clicked.connect(self.hide)
        h_lay.addWidget(lbl_h)
        h_lay.addStretch()
        h_lay.addWidget(self.btn_close)
        outer.addWidget(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.b_lay = QVBoxLayout(self.body)
        self.b_lay.setContentsMargins(14, 6, 14, 16)
        self.b_lay.setSpacing(12)

        # Empty placeholder
        self.lbl_empty = QLabel("Chọn một tệp bất kỳ để xem trước nội dung, metadata, phân tích AI và các tài liệu liên quan.")
        self.lbl_empty.setObjectName("MutedLabel")
        self.lbl_empty.setWordWrap(True)
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.b_lay.addWidget(self.lbl_empty)

        # Content container (khóa maxWidth vừa khít Inspector 296px để không bao giờ tràn nút ra mép phải)
        self.detail_box = QWidget()
        self.detail_box.setMaximumWidth(266)
        d_lay = QVBoxLayout(self.detail_box)
        d_lay.setContentsMargins(0, 0, 0, 0)
        d_lay.setSpacing(10)

        # File header + actions
        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        self.lbl_icon = QLabel()
        self.lbl_icon.setFixedSize(36, 36)
        self.lbl_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_name = QLabel()
        self.lbl_name.setWordWrap(True)
        self.lbl_name.setStyleSheet("font-size: 14.5px; font-weight: 700;")
        top_row.addWidget(self.lbl_icon, 0, Qt.AlignmentFlag.AlignTop)
        top_row.addWidget(self.lbl_name, 1)
        d_lay.addLayout(top_row)

        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.btn_open = QPushButton(" Mở tệp")
        self.btn_open.setObjectName("PrimaryButton")
        self.btn_open.setStyleSheet("QPushButton { padding: 5px 8px; }")
        self.btn_open.clicked.connect(self._open_file)
        self.btn_explorer = QPushButton(" Explorer")
        self.btn_explorer.setStyleSheet("QPushButton { padding: 5px 8px; }")
        self.btn_explorer.clicked.connect(self._open_explorer)
        self.btn_fav = QPushButton()
        self.btn_fav.setFixedSize(32, 30)
        self.btn_fav.setStyleSheet("QPushButton { padding: 2px; }")
        self.btn_fav.setToolTip("Đánh dấu yêu thích")
        self.btn_fav.clicked.connect(self._toggle_fav)
        act_row.addWidget(self.btn_open, 1)
        act_row.addWidget(self.btn_explorer, 1)
        act_row.addWidget(self.btn_fav)
        d_lay.addLayout(act_row)

        # Thẻ màu nhanh
        tag_row = QHBoxLayout()
        tag_row.setSpacing(5)
        tag_lbl = QLabel("Thẻ màu:")
        tag_lbl.setObjectName("MutedLabel")
        tag_row.addWidget(tag_lbl)
        self._tag_btns: dict[str, QPushButton] = {}
        for key, label, hex_c in COLOR_TAGS:
            tb = QPushButton()
            tb.setFixedSize(18, 18)
            tb.setToolTip(label)
            tb.setCursor(Qt.CursorShape.PointingHandCursor)
            tb.setStyleSheet(
                f"QPushButton {{ background-color: {hex_c}; border-radius: 9px; border: 1.5px solid transparent; padding: 0; }}"
            )
            tb.clicked.connect(lambda checked=False, k=key: self._set_tag(k))
            tag_row.addWidget(tb)
            self._tag_btns[key] = tb
        tag_row.addStretch()
        d_lay.addLayout(tag_row)

        # Khung xem trước nội dung (Ảnh / PDF trang 1 / Văn bản / Archive)
        self.preview_card = QFrame()
        self.preview_card.setObjectName("SubtleCard")
        pv_lay = QVBoxLayout(self.preview_card)
        pv_lay.setContentsMargins(8, 8, 8, 8)
        self.lbl_img_preview = QLabel()
        self.lbl_img_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_img_preview.hide()
        self.txt_preview = QPlainTextEdit()
        self.txt_preview.setReadOnly(True)
        self.txt_preview.setMaximumHeight(145)
        self.txt_preview.setStyleSheet("QPlainTextEdit { border: none; background: transparent; font-size: 12px; }")
        pv_lay.addWidget(self.lbl_img_preview)
        pv_lay.addWidget(self.txt_preview)
        d_lay.addWidget(self.preview_card)

        # Đường dẫn đầy đủ
        d_lay.addWidget(QLabel("Đường dẫn đầy đủ"))
        self.lbl_path = QLabel()
        self.lbl_path.setObjectName("MonoLabel")
        self.lbl_path.setWordWrap(True)
        self.lbl_path.setMaximumWidth(260)
        self.lbl_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        d_lay.addWidget(self.lbl_path)

        # Thông tin Metadata
        meta_card = QFrame()
        meta_card.setObjectName("SubtleCard")
        m_lay = QVBoxLayout(meta_card)
        m_lay.setContentsMargins(10, 8, 10, 8)
        m_lay.setSpacing(4)
        self.lbl_meta = QLabel()
        self.lbl_meta.setWordWrap(True)
        self.lbl_meta.setObjectName("SecondaryLabel")
        m_lay.addWidget(self.lbl_meta)
        d_lay.addWidget(meta_card)

        # Phân tích AI
        ai_head = QLabel("Phân tích nội dung AI")
        ai_head.setStyleSheet("font-weight: 600;")
        d_lay.addWidget(ai_head)
        ai_card = QFrame()
        ai_card.setObjectName("SubtleCard")
        a_lay = QVBoxLayout(ai_card)
        a_lay.setContentsMargins(10, 8, 10, 8)
        self.lbl_ai = QLabel()
        self.lbl_ai.setWordWrap(True)
        self.lbl_ai.setObjectName("SecondaryLabel")
        a_lay.addWidget(self.lbl_ai)
        d_lay.addWidget(ai_card)

        # Tài liệu liên quan
        rel_head = QLabel("Tài liệu liên quan")
        rel_head.setStyleSheet("font-weight: 600;")
        d_lay.addWidget(rel_head)
        self.rel_list = QListWidget()
        self.rel_list.setMaximumHeight(130)
        self.rel_list.itemClicked.connect(self._on_related_clicked)
        d_lay.addWidget(self.rel_list)

        d_lay.addStretch()
        self.detail_box.hide()
        self.b_lay.addWidget(self.detail_box, 1)

        scroll.setWidget(self.body)
        outer.addWidget(scroll, 1)

    def inspect_file(self, file_or_id: int | dict | None) -> None:
        if file_or_id is None:
            self._current_file = None
            self.detail_box.hide()
            self.lbl_empty.show()
            return

        if isinstance(file_or_id, int):
            frow = self.controller.repo.get_file_by_id(file_or_id)
        elif isinstance(file_or_id, dict):
            fid = file_or_id.get("id") or file_or_id.get("file_id")
            if fid:
                frow = self.controller.repo.get_file_by_id(int(fid))
            elif file_or_id.get("path"):
                frow = self.controller.repo.get_file_by_path(file_or_id["path"])
            else:
                frow = None
        else:
            frow = None

        if not frow:
            return

        self._current_file = frow
        self.lbl_empty.hide()
        self.detail_box.show()

        self.lbl_name.setText(frow["name"])
        self.lbl_path.setText(frow["path"])
        if self._palette:
            self.lbl_icon.setStyleSheet(
                f"background-color: {self._palette.accent_soft}; border-radius: 10px;"
            )
            self.lbl_icon.setPixmap(get_svg_pixmap(category_icon_name(frow["category"]), self._palette.accent_primary, 20))
            fav_color = self._palette.warning if frow.get("is_favorite") else self._palette.text_muted
            self.btn_fav.setIcon(get_svg_icon("favorites", fav_color, 16))

        # Highlight active color tag
        cur_tag = frow.get("color_tag") or "none"
        for k, _, hex_c in COLOR_TAGS:
            border = f"2px solid {self._palette.text_primary}" if (k == cur_tag and self._palette) else "1.5px solid transparent"
            self._tag_btns[k].setStyleSheet(
                f"QPushButton {{ background-color: {hex_c}; border-radius: 9px; border: {border}; padding: 0; }}"
            )

        # Metadata
        mtime_s = datetime.fromtimestamp(int(frow["mtime_ns"]) / 1e9).strftime("%d/%m/%Y %H:%M") if frow.get("mtime_ns") else "-"
        cat_vi = CATEGORY_LABELS_VI.get(frow["category"], frow["category"])
        prot = "Được bảo vệ (Dự án/Cloud)" if frow.get("is_protected") else "Trong phạm vi quản lý"
        meta_lines = [
            f"Loại tệp: {cat_vi} ({frow['extension'] or 'không đuôi'})",
            f"Dung lượng: {format_size(int(frow['size_bytes']))}",
            f"Sửa đổi: {mtime_s}",
            f"Trạng thái: {prot}",
        ]
        if frow.get("sha256"):
            meta_lines.append(f"SHA-256: {frow['sha256'][:20]}…")
        if frow.get("metadata_json"):
            try:
                m = json.loads(frow["metadata_json"])
                if m.get("pages"):
                    meta_lines.append(f"Số trang PDF: {m['pages']}" + (" (có OCR)" if m.get("is_scanned_pdf") else ""))
                if m.get("width") and m.get("height"):
                    meta_lines.append(f"Kích thước ảnh: {m['width']} × {m['height']} px")
                if m.get("slides"):
                    meta_lines.append(f"Số slide: {m['slides']}")
                if m.get("sheets"):
                    meta_lines.append(f"Trang tính: {', '.join(m['sheets'][:4])}")
                if m.get("entry_count"):
                    meta_lines.append(f"Mục trong tệp nén: {m['entry_count']}")
                if m.get("duration_sec"):
                    meta_lines.append(f"Thời lượng: {m['duration_sec']} giây")
            except Exception:
                pass
        self.lbl_meta.setText("\n".join(meta_lines))

        # Xem trước nội dung thực tế
        self._render_preview(frow)

        # Phân tích AI
        ai_lines = []
        if frow.get("ai_title"):
            ai_lines.append(f"Tiêu đề: {frow['ai_title']}")
        if frow.get("ai_topic"):
            ai_lines.append(f"Chủ đề: {frow['ai_topic']}")
        if frow.get("ai_project"):
            ai_lines.append(f"Dự án: {frow['ai_project']}")
        if frow.get("ai_subject"):
            ai_lines.append(f"Môn học: {frow['ai_subject']}")
        if frow.get("ai_version"):
            ai_lines.append(f"Phiên bản: {frow['ai_version']}")
        if frow.get("ai_keywords_json"):
            try:
                kws = json.loads(frow["ai_keywords_json"])
                if kws:
                    ai_lines.append(f"Từ khóa: {', '.join(kws[:6])}")
            except Exception:
                pass
        if frow.get("ai_summary"):
            ai_lines.append(f"\n{frow['ai_summary'][:240]}")
        self.lbl_ai.setText("\n".join(ai_lines) if ai_lines else "Chưa có phân tích AI cho tệp này.")

        # Tài liệu liên quan
        self.rel_list.clear()
        related = self.controller.repo.get_related_files(int(frow["id"]), limit=6)
        if not related:
            self.rel_list.addItem("Chưa tìm thấy tài liệu liên quan.")
        else:
            for r in related:
                it = QListWidgetItem(f"{r['name']} ({format_size(int(r['size_bytes']))})")
                it.setData(Qt.ItemDataRole.UserRole, int(r["id"]))
                self.rel_list.addItem(it)

    def _render_preview(self, frow: dict) -> None:
        path = frow["path"]
        ext = frow["extension"].lower()
        self.lbl_img_preview.hide()
        self.txt_preview.show()

        if frow["category"] == "image" and os.path.isfile(path):
            pm = QPixmap(path)
            if not pm.isNull():
                self.lbl_img_preview.setPixmap(
                    pm.scaled(270, 160, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                )
                self.lbl_img_preview.show()
                ocr_txt = (frow.get("extracted_text") or "").strip()
                if ocr_txt:
                    self.txt_preview.setPlainText(f"[Văn bản OCR]\n{ocr_txt[:800]}")
                else:
                    self.txt_preview.hide()
                return

        if ext == ".pdf" and os.path.isfile(path):
            try:
                import pymupdf
                with pymupdf.open(path) as doc:
                    if len(doc) > 0:
                        pix = doc[0].get_pixmap(dpi=72)
                        pm = QPixmap()
                        pm.loadFromData(pix.tobytes("png"))
                        if not pm.isNull():
                            self.lbl_img_preview.setPixmap(
                                pm.scaled(260, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                            )
                            self.lbl_img_preview.show()
            except Exception:
                pass

        txt = (frow.get("extracted_text") or "").strip()
        if txt:
            self.txt_preview.setPlainText(txt[:1600])
        else:
            self.txt_preview.setPlainText("Không có văn bản xem trước cho định dạng nhị phân này.")

    def _open_file(self) -> None:
        if self._current_file:
            self.controller.open_file_default(self._current_file["path"], int(self._current_file["id"]))

    def _open_explorer(self) -> None:
        if self._current_file:
            self.controller.open_in_explorer(self._current_file["path"])

    def _toggle_fav(self) -> None:
        if not self._current_file:
            return
        fid = int(self._current_file["id"])
        new_val = not bool(self._current_file.get("is_favorite"))
        self.controller.repo.set_favorite(fid, new_val)
        self.inspect_file(fid)
        self.controller.data_changed.emit()

    def _set_tag(self, tag_key: str) -> None:
        if not self._current_file:
            return
        fid = int(self._current_file["id"])
        self.controller.repo.set_color_tag(fid, tag_key)
        self.inspect_file(fid)
        self.controller.data_changed.emit()

    def _on_related_clicked(self, item: QListWidgetItem) -> None:
        fid = item.data(Qt.ItemDataRole.UserRole)
        if fid:
            self.inspect_file(int(fid))
            self.related_file_clicked.emit(int(fid))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_close.setIcon(get_svg_icon("x", p.text_secondary, 15))
        self.btn_open.setIcon(get_svg_icon("external", "#FFFFFF", 14))
        self.btn_explorer.setIcon(get_svg_icon("files", p.text_primary, 14))
        if self._current_file:
            self.inspect_file(int(self._current_file["id"]))
