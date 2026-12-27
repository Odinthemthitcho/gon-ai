"""Biểu đồ trực quan High-DPI vẽ bằng QPainter: Donut phân bố loại tệp, Ổ đĩa, Xu hướng thời gian & Treemap đi sâu."""

from __future__ import annotations

from dataclasses import dataclass
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from gon_ai.constants import CATEGORY_LABELS_VI, format_size
from gon_ai.core.storage_analyzer import DriveInfo, TreemapNode
from gon_ai.ui.design_system import CATEGORY_COLORS, LIGHT_PALETTE, ThemePalette


class DonutBreakdownChart(QWidget):
    """Biểu đồ vòng Donut phân bố dung lượng theo loại tệp kèm chú giải sắc nét."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._items: list[dict] = []
        self._palette: ThemePalette = LIGHT_PALETTE
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, breakdown: list[dict]) -> None:
        self._items = [b for b in breakdown if int(b.get("total_bytes", 0)) > 0]
        self.update()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette
        is_dark = p.name == "dark"

        w, h = self.width(), self.height()
        total = sum(int(i["total_bytes"]) for i in self._items)
        if total <= 0:
            painter.setPen(QColor(p.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chưa có dữ liệu phân bố theo loại tệp")
            painter.end()
            return

        # Vẽ Donut bên trái, chú giải bên phải
        diameter = min(h - 24, int(w * 0.44), 170)
        diameter = max(diameter, 90)
        cx = 16 + diameter / 2
        cy = h / 2
        rect = QRectF(cx - diameter / 2, cy - diameter / 2, diameter, diameter)
        thickness = max(18.0, diameter * 0.22)

        # Vẽ vòng nền tinh tế phía sau Donut
        arc_rect = rect.adjusted(thickness / 2, thickness / 2, -thickness / 2, -thickness / 2)
        painter.setPen(QPen(QColor(p.bg_subtle), thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
        painter.drawEllipse(arc_rect)

        visible_items = self._items[:7]
        gap_deg = 2.0 if len(visible_items) > 1 else 0.0
        start_angle = 90.0 * 16.0
        for item in visible_items:
            cat = item["category"]
            val = int(item["total_bytes"])
            raw_deg = (val / total) * 360.0
            draw_deg = max(raw_deg - gap_deg, 1.5)
            span = -draw_deg * 16.0
            c_pair = CATEGORY_COLORS.get(cat, ("#64748B", "#94A3B8"))
            color = QColor(c_pair[1] if is_dark else c_pair[0])
            pen = QPen(color, thickness, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawArc(arc_rect, int(start_angle), int(span))
            start_angle -= raw_deg * 16.0

        # Tổng dung lượng 2 dòng sắc nét ở tâm vòng
        painter.setPen(QColor(p.text_primary))
        f_bold = QFont(self.font())
        f_bold.setPointSize(11)
        f_bold.setBold(True)
        painter.setFont(f_bold)
        painter.drawText(rect.adjusted(0, -10, 0, -6), Qt.AlignmentFlag.AlignCenter, format_size(total))
        painter.setPen(QColor(p.text_muted))
        f_lbl = QFont(self.font())
        f_lbl.setPointSize(8)
        painter.setFont(f_lbl)
        painter.drawText(rect.adjusted(0, 14, 0, 10), Qt.AlignmentFlag.AlignCenter, "Tổng dữ liệu")

        # Chú giải bên phải
        lx = int(rect.right() + 22)
        ly = max(14, int((h - len(self._items[:7]) * 24) / 2))
        f_norm = QFont(self.font())
        f_norm.setPointSize(9)
        painter.setFont(f_norm)
        for item in self._items[:7]:
            cat = item["category"]
            val = int(item["total_bytes"])
            pct = val / total * 100.0
            c_pair = CATEGORY_COLORS.get(cat, ("#64748B", "#94A3B8"))
            color = QColor(c_pair[1] if is_dark else c_pair[0])

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(lx, ly + 4, 10, 10, 3, 3)

            label = CATEGORY_LABELS_VI.get(cat, cat)
            painter.setPen(QColor(p.text_primary))
            painter.drawText(lx + 16, ly, max(w - lx - 105, 60), 18, Qt.AlignmentFlag.AlignVCenter, label)

            painter.setPen(QColor(p.text_secondary))
            right_txt = f"{format_size(val)} ({pct:.0f}%)"
            painter.drawText(lx + 16, ly, max(w - lx - 24, 90), 18, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, right_txt)
            ly += 24
        painter.end()


class DriveMetersWidget(QWidget):
    """Hiển thị thanh dung lượng thực của từng ổ đĩa Windows."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 4, 0, 4)
        self._lay.setSpacing(10)
        self._palette = LIGHT_PALETTE
        self._drives: list[DriveInfo] = []

    def set_drives(self, drives: list[DriveInfo]) -> None:
        self._drives = drives
        self._rebuild()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self._rebuild()

    def _rebuild(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self._drives:
            lbl = QLabel("Không phát hiện ổ đĩa cục bộ.")
            lbl.setObjectName("MutedLabel")
            self._lay.addWidget(lbl)
            return

        p = self._palette
        for d in self._drives:
            row = QWidget()
            r_lay = QVBoxLayout(row)
            r_lay.setContentsMargins(0, 0, 0, 0)
            r_lay.setSpacing(4)

            top = QHBoxLayout()
            l_name = QLabel(f"Ổ đĩa {d.drive}")
            l_name.setStyleSheet("font-weight: 600;")
            l_stat = QLabel(
                f"Đã dùng {format_size(d.used_bytes)} / {format_size(d.total_bytes)}  ·  Trống {format_size(d.free_bytes)} ({d.used_percent:.1f}%)"
            )
            l_stat.setObjectName("SecondaryLabel")
            top.addWidget(l_name)
            top.addStretch()
            top.addWidget(l_stat)
            r_lay.addLayout(top)

            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(d.used_percent * 10))
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            if d.used_percent >= 88:
                grad_css = f"qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p.danger}, stop:1 #F43F5E)"
            elif d.used_percent >= 75:
                grad_css = f"qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p.warning}, stop:1 #F59E0B)"
            else:
                grad_css = f"qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {p.accent_primary}, stop:1 #38BDF8)"
            bar.setStyleSheet(
                f"QProgressBar {{ background-color: {p.bg_subtle}; border-radius: 5px; }}"
                f"QProgressBar::chunk {{ background: {grad_css}; border-radius: 5px; }}"
            )
            r_lay.addWidget(bar)
            self._lay.addWidget(row)
        self._lay.addStretch()


class StorageHistoryChart(QWidget):
    """Biểu đồ đường & vùng thể hiện thay đổi dung lượng ổ đĩa theo thời gian."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._snapshots: list[dict] = []
        self._palette: ThemePalette = LIGHT_PALETTE
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_snapshots(self, snapshots: list[dict]) -> None:
        self._snapshots = snapshots
        self.update()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        if not self._snapshots:
            painter.setPen(QColor(p.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chưa có lịch sử ảnh chụp dung lượng")
            painter.end()
            return

        w, h = self.width(), self.height()
        ml, mr, mt, mb = 58, 16, 16, 26
        pw, ph = max(w - ml - mr, 20), max(h - mt - mb, 20)

        vals = [int(s["used_bytes"]) / (1024**3) for s in self._snapshots]
        vmin = min(vals)
        vmax = max(vals)
        span = max(vmax - vmin, 1.0)
        y_low = max(0.0, vmin - span * 0.15)
        y_high = vmax + span * 0.15

        # Lưới ngang tối giản
        grid_pen = QPen(QColor(p.border_subtle), 1, Qt.PenStyle.DashLine)
        f_small = QFont(self.font())
        f_small.setPointSize(8)
        painter.setFont(f_small)
        for step in range(4):
            frac = step / 3.0
            y = mt + ph * (1.0 - frac)
            val_gb = y_low + (y_high - y_low) * frac
            painter.setPen(grid_pen)
            painter.drawLine(ml, int(y), w - mr, int(y))
            painter.setPen(QColor(p.text_muted))
            painter.drawText(4, int(y - 8), ml - 8, 16, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{val_gb:.1f} GB")

        # Tọa độ điểm
        n = len(vals)
        pts: list[QPointF] = []
        for i, v in enumerate(vals):
            x = ml + (pw * i / max(n - 1, 1)) if n > 1 else ml + pw / 2
            y = mt + ph * (1.0 - (v - y_low) / max(y_high - y_low, 0.001))
            pts.append(QPointF(x, y))

        # Tô vùng dịu phía dưới đường
        accent = QColor(p.accent_primary)
        if len(pts) >= 2:
            area = QPainterPath()
            area.moveTo(pts[0].x(), mt + ph)
            for pt in pts:
                area.lineTo(pt)
            area.lineTo(pts[-1].x(), mt + ph)
            area.closeSubpath()
            grad = QLinearGradient(0, mt, 0, mt + ph)
            c1 = QColor(accent)
            c1.setAlpha(60)
            c2 = QColor(accent)
            c2.setAlpha(4)
            grad.setColorAt(0.0, c1)
            grad.setColorAt(1.0, c2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.fillPath(area, QBrush(grad))

            line_path = QPainterPath()
            line_path.moveTo(pts[0])
            for pt in pts[1:]:
                line_path.lineTo(pt)
            painter.setPen(QPen(accent, 2.2))
            painter.drawPath(line_path)

        # Điểm mốc
        painter.setBrush(QColor(p.bg_surface))
        painter.setPen(QPen(accent, 2.0))
        for pt in pts:
            painter.drawEllipse(pt, 3.5, 3.5)

        # Nhãn mốc đầu / cuối
        painter.setPen(QColor(p.text_muted))
        t_first = str(self._snapshots[0].get("captured_at", ""))[5:16]
        t_last = str(self._snapshots[-1].get("captured_at", ""))[5:16]
        painter.drawText(ml, h - 20, 120, 18, Qt.AlignmentFlag.AlignLeft, t_first)
        if n > 1:
            painter.drawText(w - mr - 120, h - 20, 120, 18, Qt.AlignmentFlag.AlignRight, t_last)
        painter.end()


@dataclass
class _TreemapRect:
    rect: QRectF
    node: TreemapNode
    color: QColor


class InteractiveTreemapWidget(QWidget):
    """Bản đồ dung lượng Treemap tương tác: hover xem chi tiết, nhấp đúp để đi sâu vào thư mục."""

    node_clicked = Signal(object)       # TreemapNode
    folder_drilled = Signal(str)        # folder_path

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._root: TreemapNode | None = None
        self._palette: ThemePalette = LIGHT_PALETTE
        self._rects: list[_TreemapRect] = []
        self._hover_idx: int = -1
        self.setMouseTracking(True)
        self.setMinimumHeight(230)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_root_node(self, node: TreemapNode) -> None:
        self._root = node
        self._hover_idx = -1
        self._layout_rects()
        self.update()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self._layout_rects()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_rects()

    def _layout_rects(self) -> None:
        self._rects.clear()
        if not self._root or not self._root.children:
            return
        items = [c for c in self._root.children if c.size_bytes > 0]
        if not items:
            return
        bounds = QRectF(4, 4, max(self.width() - 8, 10), max(self.height() - 8, 10))
        self._slice_and_dice(items, bounds)

    def _slice_and_dice(self, items: list[TreemapNode], bounds: QRectF) -> None:
        """Chia hình chữ nhật cân đối theo tỷ lệ diện tích (Binary Split Treemap cho hình dáng đẹp, dễ đọc)."""
        if not items or bounds.width() < 4 or bounds.height() < 4:
            return
        if len(items) == 1:
            node = items[0]
            pal = self._palette.chart_palette
            idx = len(self._rects) % len(pal)
            base_col = QColor(pal[idx])
            self._rects.append(_TreemapRect(bounds.adjusted(2, 2, -2, -2), node, base_col))
            return

        total = sum(n.size_bytes for n in items)
        if total <= 0:
            return

        # Tách danh sách thành 2 nửa cân bằng tổng diện tích nhất
        half = total / 2.0
        accum = 0
        split_idx = 1
        for i, n in enumerate(items[:-1], start=1):
            accum += n.size_bytes
            split_idx = i
            if accum >= half:
                break

        first = items[:split_idx]
        second = items[split_idx:]
        ratio = sum(n.size_bytes for n in first) / total

        if bounds.width() >= bounds.height():
            w1 = bounds.width() * ratio
            r1 = QRectF(bounds.left(), bounds.top(), w1, bounds.height())
            r2 = QRectF(bounds.left() + w1, bounds.top(), bounds.width() - w1, bounds.height())
        else:
            h1 = bounds.height() * ratio
            r1 = QRectF(bounds.left(), bounds.top(), bounds.width(), h1)
            r2 = QRectF(bounds.left(), bounds.top() + h1, bounds.width(), bounds.height() - h1)

        self._slice_and_dice(first, r1)
        self._slice_and_dice(second, r2)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette

        if not self._rects:
            painter.setPen(QColor(p.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chưa có dữ liệu Treemap — hãy thêm thư mục để phân tích")
            painter.end()
            return

        f_name = QFont(self.font())
        f_name.setPointSize(9)
        f_name.setBold(True)
        f_size = QFont(self.font())
        f_size.setPointSize(8)

        for idx, tr in enumerate(self._rects):
            col = QColor(tr.color)
            if idx == self._hover_idx:
                col = col.lighter(115)
            grad = QLinearGradient(tr.rect.topLeft(), tr.rect.bottomRight())
            top_c = QColor(col).lighter(112)
            top_c.setAlpha(242 if idx == self._hover_idx else 228)
            bot_c = QColor(col).darker(110)
            bot_c.setAlpha(248 if idx == self._hover_idx else 235)
            grad.setColorAt(0.0, top_c)
            grad.setColorAt(1.0, bot_c)
            painter.setBrush(QBrush(grad))
            border_c = QColor("#FFFFFF") if idx == self._hover_idx else QColor(p.bg_surface)
            painter.setPen(QPen(border_c, 2.0 if idx == self._hover_idx else 1.2))
            painter.drawRoundedRect(tr.rect, 9, 9)

            if tr.rect.width() >= 68 and tr.rect.height() >= 34:
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(f_name)
                text_rect = tr.rect.adjusted(7, 6, -7, -6)
                elided = painter.fontMetrics().elidedText(tr.node.name, Qt.TextElideMode.ElideRight, int(text_rect.width()))
                painter.drawText(text_rect, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, elided)
                if tr.rect.height() >= 48:
                    painter.setFont(f_size)
                    painter.setPen(QColor(255, 255, 255, 220))
                    sub_txt = f"{format_size(tr.node.size_bytes)}" + (f" · {tr.node.file_count} tệp" if tr.node.is_dir else "")
                    elided_sub = painter.fontMetrics().elidedText(sub_txt, Qt.TextElideMode.ElideRight, int(text_rect.width()))
                    painter.drawText(text_rect.adjusted(0, 17, 0, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, elided_sub)
        painter.end()

    def _hit_test(self, pos: QPointF) -> int:
        for idx, tr in enumerate(self._rects):
            if tr.rect.contains(pos):
                return idx
        return -1

    def mouseMoveEvent(self, event) -> None:
        idx = self._hit_test(event.position())
        if idx != self._hover_idx:
            self._hover_idx = idx
            self.setCursor(Qt.CursorShape.PointingHandCursor if idx >= 0 else Qt.CursorShape.ArrowCursor)
            self.update()
        if idx >= 0:
            n = self._rects[idx].node
            tip = (
                f"{n.name}\nDung lượng: {format_size(n.size_bytes)}\n"
                + (f"Số tệp: {n.file_count} (Nhấp đúp để đi sâu)" if n.is_dir else f"Đường dẫn: {n.path}")
            )
            QToolTip.showText(event.globalPosition().toPoint(), tip, self)

    def mousePressEvent(self, event) -> None:
        idx = self._hit_test(event.position())
        if idx >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.node_clicked.emit(self._rects[idx].node)

    def mouseDoubleClickEvent(self, event) -> None:
        idx = self._hit_test(event.position())
        if idx >= 0:
            n = self._rects[idx].node
            if n.is_dir and n.path:
                self.folder_drilled.emit(n.path)
