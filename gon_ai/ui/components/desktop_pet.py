"""GonDesktopPetWidget 2.0 — Linh thú 'Bé Gọn' tạo hình mochi-ngọc 3D bóng mịn, mắt theo chuột, biểu cảm đa sắc & bong bóng kính mờ."""

from __future__ import annotations

import math
import os

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from gon_ai.core.pet_autopilot import PetMood, PetStatusUpdate
from gon_ai.ui.design_system import LIGHT_PALETTE, ThemePalette
from gon_ai.ui.icons import get_svg_icon


def _draw_four_point_star(painter: QPainter, cx: float, cy: float, r_outer: float, color: QColor) -> None:
    """Vẽ ngôi sao 4 cánh lấp lánh mềm mại."""
    r_inner = r_outer * 0.34
    path = QPainterPath()
    for i in range(8):
        ang = i * (math.pi / 4.0) - math.pi / 2.0
        r = r_outer if i % 2 == 0 else r_inner
        px = cx + math.cos(ang) * r
        py = cy + math.sin(ang) * r
        if i == 0:
            path.moveTo(px, py)
        else:
            path.lineTo(px, py)
    path.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)


def _draw_mini_heart(painter: QPainter, cx: float, cy: float, size: float, color: QColor) -> None:
    """Vẽ trái tim pastel nhỏ khi Bé Gọn vui hoặc được vuốt ve."""
    path = QPainterPath()
    s = size
    path.moveTo(cx, cy + s * 0.45)
    path.cubicTo(cx - s * 1.15, cy - s * 0.15, cx - s * 0.65, cy - s * 1.05, cx, cy - s * 0.32)
    path.cubicTo(cx + s * 0.65, cy - s * 1.05, cx + s * 1.15, cy - s * 0.15, cx, cy + s * 0.45)
    path.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawPath(path)


def render_pet_character(
    painter: QPainter,
    cx: float,
    cy: float,
    scale: float,
    *,
    mood: PetMood = PetMood.IDLE,
    tick_phase: float = 0.0,
    is_blinking: bool = False,
    hover_blend: float = 0.0,
    drag_hover: bool = False,
    autopilot_enabled: bool = True,
    look_x: float = 0.0,
    look_y: float = 0.0,
    is_dark: bool = False,
) -> None:
    """Vẽ nhân vật Bé Gọn 2.0 chất lượng cao (dùng chung cho Desktop Pet & ảnh đại diện trong Dashboard)."""
    painter.save()
    painter.translate(cx, cy)

    # Nhịp thở co giãn đàn hồi nhẹ nhàng
    breath = math.sin(tick_phase)
    sx = scale * (1.0 + hover_blend * 0.055 - breath * 0.014)
    sy = scale * (1.0 + hover_blend * 0.055 + breath * 0.018)
    painter.scale(sx, sy)

    # Bảng sắc ngọc 3D đa tầng
    if mood == PetMood.SLEEPING:
        c_hi = QColor("#A5F3FC")
        c_mid = QColor("#0D9488")
        c_deep = QColor("#115E59")
        c_edge = QColor("#0F4C5C")
    elif mood == PetMood.ALERT:
        c_hi = QColor("#FDE68A")
        c_mid = QColor("#14B8A6")
        c_deep = QColor("#0F766E")
        c_edge = QColor("#0B4F4A")
    else:
        c_hi = QColor("#99F6E4" if is_dark else "#A7F3D0")
        c_mid = QColor("#14B8A6")
        c_deep = QColor("#0D7A70")
        c_edge = QColor("#084C48")

    # 1. Hào quang năng lượng mềm phía sau Bé Gọn
    halo_active = drag_hover or hover_blend > 0.05 or mood in (PetMood.PATROLLING, PetMood.ORGANIZING, PetMood.CLEANING, PetMood.HAPPY, PetMood.ALERT)
    if halo_active:
        halo_r = 45.0 + math.sin(tick_phase * 2.0) * 3.0 + hover_blend * 3.0
        halo_grad = QRadialGradient(0.0, 0.0, halo_r)
        if mood == PetMood.ALERT:
            hc = QColor("#FBBF24")
        elif drag_hover:
            hc = QColor("#38BDF8")
        else:
            hc = QColor("#2DD4BF")
        alpha_core = int(95 if drag_hover else (58 + hover_blend * 36))
        halo_grad.setColorAt(0.0, QColor(hc.red(), hc.green(), hc.blue(), alpha_core))
        halo_grad.setColorAt(0.68, QColor(hc.red(), hc.green(), hc.blue(), int(alpha_core * 0.35)))
        halo_grad.setColorAt(1.0, QColor(hc.red(), hc.green(), hc.blue(), 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(halo_grad))
        painter.drawEllipse(QPointF(0.0, 0.0), halo_r, halo_r)

        if mood == PetMood.PATROLLING or drag_hover:
            ring_r = 39.0 + math.sin(tick_phase * 2.4) * 2.8
            ring_pen = QPen(QColor(hc.red(), hc.green(), hc.blue(), 140), 1.8, Qt.PenStyle.DashLine)
            painter.setPen(ring_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(0.0, 0.0), ring_r, ring_r)

    # 2. Ăng-ten pha lê nhỏ phát sáng trên đỉnh đầu
    ant_sway = math.sin(tick_phase * 1.6) * 2.5 + hover_blend * math.sin(tick_phase * 4.0) * 1.5
    ant_path = QPainterPath()
    ant_path.moveTo(0.0, -28.0)
    ant_path.quadTo(ant_sway * 0.5, -36.5, ant_sway, -42.0)
    painter.setPen(QPen(c_deep, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(ant_path)

    orb_color = QColor("#FDE047") if mood in (PetMood.ORGANIZING, PetMood.CLEANING, PetMood.HAPPY) else (
        QColor("#FBBF24") if mood == PetMood.ALERT else (
            QColor("#C4B5FD") if mood == PetMood.SLEEPING else QColor("#5EEAD4")
        )
    )
    orb_glow = QRadialGradient(ant_sway, -43.5, 9.5)
    orb_glow.setColorAt(0.0, QColor(orb_color.red(), orb_color.green(), orb_color.blue(), 180))
    orb_glow.setColorAt(1.0, QColor(orb_color.red(), orb_color.green(), orb_color.blue(), 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(orb_glow))
    painter.drawEllipse(QPointF(ant_sway, -43.5), 9.5, 9.5)
    painter.setBrush(orb_color)
    painter.setPen(QPen(QColor(255, 255, 255, 190), 1.1))
    painter.drawEllipse(QPointF(ant_sway, -43.5), 4.3, 4.3)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 230))
    painter.drawEllipse(QPointF(ant_sway - 1.2, -44.8), 1.4, 1.4)

    # 3. Đôi tai linh thú bo tròn mềm mại (vẫy nhẹ khi vui/vuốt ve)
    ear_wig = math.sin(tick_phase * 2.6) * (2.6 if (mood in (PetMood.HAPPY, PetMood.PATROLLING) or hover_blend > 0.2) else 0.7)
    for side in (-1, 1):
        ear = QPainterPath()
        ear.moveTo(side * 10.5, -24.5)
        ear.cubicTo(
            side * (16.5 + ear_wig * 0.35), -40.5 - abs(ear_wig) * 0.4,
            side * (28.5 + ear_wig * 0.4), -38.0,
            side * 27.5, -14.5,
        )
        ear.closeSubpath()
        eg = QLinearGradient(side * 16.0, -37.0, side * 24.0, -14.0)
        eg.setColorAt(0.0, c_hi)
        eg.setColorAt(0.45, c_mid)
        eg.setColorAt(1.0, c_deep)
        painter.setBrush(QBrush(eg))
        painter.setPen(QPen(c_edge, 1.25))
        painter.drawPath(ear)

        # Lòng tai màu đào/hồng pastel cực xinh
        inner = QPainterPath()
        inner.moveTo(side * 14.0, -22.5)
        inner.cubicTo(side * 17.5, -33.0, side * 24.0, -31.5, side * 23.8, -16.8)
        inner.closeSubpath()
        inner_col = QColor("#FDA4AF") if (hover_blend > 0.2 or mood == PetMood.HAPPY) else QColor("#BAE6FD")
        inner_col.setAlpha(185)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(inner_col)
        painter.drawPath(inner)

    # 4. Đôi bàn tay mochi nhỏ vẫy nhịp nhàng hai bên thân
    paw_wave = math.sin(tick_phase * 2.2) * (4.5 if (mood in (PetMood.HAPPY, PetMood.ORGANIZING, PetMood.CLEANING) or hover_blend > 0.2) else 1.8)
    for side in (-1, 1):
        painter.save()
        py = 9.0 + side * paw_wave * 0.55 - hover_blend * 3.0
        px = side * 32.5
        painter.translate(px, py)
        painter.rotate(side * (24.0 + paw_wave * 2.2))
        pg = QRadialGradient(-1.5, -2.5, 9.0)
        pg.setColorAt(0.0, c_hi)
        pg.setColorAt(0.65, c_mid)
        pg.setColorAt(1.0, c_deep)
        painter.setBrush(QBrush(pg))
        painter.setPen(QPen(QColor(255, 255, 255, 130), 1.1))
        painter.drawEllipse(QPointF(0.0, 0.0), 5.6, 8.2)
        painter.restore()

    # 5. Thân mochi-ngọc bầu bĩnh mượt mà (đổ bóng khối cầu 3D)
    body = QPainterPath()
    body.moveTo(0.0, -30.5)
    body.cubicTo(22.0, -30.5, 33.0, -15.5, 32.5, 3.5)
    body.cubicTo(32.0, 21.5, 20.5, 31.0, 0.0, 31.0)
    body.cubicTo(-20.5, 31.0, -32.0, 21.5, -32.5, 3.5)
    body.cubicTo(-33.0, -15.5, -22.0, -30.5, 0.0, -30.5)
    body.closeSubpath()

    body_grad = QRadialGradient(-11.0, -16.5, 48.0)
    body_grad.setColorAt(0.0, c_hi)
    body_grad.setColorAt(0.42, c_mid)
    body_grad.setColorAt(0.84, c_deep)
    body_grad.setColorAt(1.0, c_edge)
    painter.setBrush(QBrush(body_grad))
    painter.setPen(QPen(QColor(255, 255, 255, 145), 1.5))
    painter.drawPath(body)

    # Điểm sáng gốm sứ bóng mịn trên trán (specular highlight)
    spec = QPainterPath()
    spec.addEllipse(QRectF(-17.5, -25.5, 19.0, 8.2))
    painter.save()
    painter.rotate(-14.0)
    sg = QLinearGradient(0.0, -26.0, 0.0, -16.0)
    sg.setColorAt(0.0, QColor(255, 255, 255, 165))
    sg.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(sg))
    painter.drawPath(spec)
    painter.restore()

    # Viền sáng phản chiếu nhẹ phía dưới cằm (rim light)
    rim_pen = QPen(QColor(153, 246, 228, 90), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.setPen(rim_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(-24.0, -16.0, 48.0, 43.0), 225 * 16, 90 * 16)

    # 6. Mặt kính Visor cong công nghệ cao (nền xanh đêm sâu + phản chiếu kính)
    visor_rect = QRectF(-23.5, -15.0, 47.0, 30.5)
    v_grad = QLinearGradient(0.0, -15.0, 0.0, 16.0)
    v_grad.setColorAt(0.0, QColor("#0B1324"))
    v_grad.setColorAt(0.65, QColor("#13203B"))
    v_grad.setColorAt(1.0, QColor("#0B1628"))
    painter.setBrush(QBrush(v_grad))
    painter.setPen(QPen(QColor(153, 246, 228, 155), 1.35))
    painter.drawRoundedRect(visor_rect, 15.0, 15.0)

    # Vệt phản chiếu kính mỏng cong ở mép trên visor
    v_glare = QLinearGradient(0.0, -14.0, 0.0, -3.5)
    v_glare.setColorAt(0.0, QColor(255, 255, 255, 55))
    v_glare.setColorAt(1.0, QColor(255, 255, 255, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(v_glare))
    painter.drawRoundedRect(QRectF(-18.5, -13.2, 37.0, 8.5), 6.0, 6.0)

    # 7. Má hồng phát sáng (đậm ấm lên khi vui hoặc được di chuột vuốt ve)
    blush_alpha = int(75 + hover_blend * 95 + (60 if mood == PetMood.HAPPY else 0))
    blush_col = QColor(251, 113, 133, min(blush_alpha, 210))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(blush_col)
    painter.drawEllipse(QPointF(-14.2, 5.5), 4.6, 2.7)
    painter.drawEllipse(QPointF(14.2, 5.5), 4.6, 2.7)

    # 8. Đôi mắt biểu cảm có chiều sâu & theo con trỏ chuột
    eye_col = QColor("#7DF9FF")
    if mood == PetMood.ALERT:
        eye_col = QColor("#FDE047")
    elif mood == PetMood.SLEEPING:
        eye_col = QColor("#A5B4FC")
    elif mood in (PetMood.ORGANIZING, PetMood.CLEANING):
        eye_col = QColor("#5EEAD4")

    patrol_lx = math.sin(tick_phase * 1.7) * 3.4 if mood == PetMood.PATROLLING else look_x
    eff_ly = look_y * 0.7 if mood != PetMood.PATROLLING else 0.0

    for side in (-1, 1):
        ex = side * 9.0 + patrol_lx
        ey = -2.0 + eff_ly
        if mood == PetMood.SLEEPING:
            painter.setPen(QPen(eye_col, 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(QRectF(ex - 4.5, ey - 1.2, 9.0, 5.8), 190 * 16, 160 * 16)
        elif mood == PetMood.HAPPY or drag_hover or hover_blend > 0.55:
            # Mắt cười cong hạnh phúc ^ ^
            painter.setPen(QPen(eye_col, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(QRectF(ex - 4.8, ey - 3.8, 9.6, 8.2), 18 * 16, 144 * 16)
        elif is_blinking:
            painter.setPen(QPen(eye_col, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(QPointF(ex - 4.5, ey), QPointF(ex + 4.5, ey))
        elif mood in (PetMood.ORGANIZING, PetMood.CLEANING):
            # Mắt sao lấp lánh khi đang dọn/phân loại
            _draw_four_point_star(painter, ex, ey, 5.4, eye_col)
            _draw_four_point_star(painter, ex, ey, 2.3, QColor("#FFFFFF"))
        else:
            # Mắt to tròn long lanh có hào quang mềm + 2 đốm sáng catchlight
            eglow = QRadialGradient(ex, ey, 7.5)
            eglow.setColorAt(0.0, QColor(eye_col.red(), eye_col.green(), eye_col.blue(), 110))
            eglow.setColorAt(1.0, QColor(eye_col.red(), eye_col.green(), eye_col.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(eglow))
            painter.drawEllipse(QPointF(ex, ey), 7.5, 7.5)

            painter.setBrush(eye_col)
            painter.drawEllipse(QPointF(ex, ey), 4.1, 5.1)
            # Đồng tử sâu tinh tế
            painter.setBrush(QColor("#0F172A"))
            painter.drawEllipse(QPointF(ex + patrol_lx * 0.2, ey + eff_ly * 0.2 + 0.5), 2.1, 2.7)
            # 2 đốm sáng long lanh (anime/Pixar catchlights)
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawEllipse(QPointF(ex - 1.3, ey - 1.9), 1.65, 1.65)
            painter.drawEllipse(QPointF(ex + 1.4, ey + 1.5), 0.8, 0.8)

    # 9. Miệng mèo nhỏ xinh kiểu ':3' / nụ cười rạng rỡ
    if mood != PetMood.SLEEPING:
        painter.setPen(QPen(eye_col, 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if mood == PetMood.HAPPY or hover_blend > 0.55 or drag_hover:
            # Miệng cười mở nhỏ dễ thương
            painter.setBrush(QColor(251, 113, 133, 180))
            mouth = QPainterPath()
            mouth.moveTo(-4.2, 4.2)
            mouth.quadTo(0.0, 9.5, 4.2, 4.2)
            mouth.closeSubpath()
            painter.drawPath(mouth)
        else:
            # Nụ cười mèo w nhẹ
            painter.drawArc(QRectF(-4.2, 3.0, 4.4, 3.8), 195 * 16, 155 * 16)
            painter.drawArc(QRectF(-0.2, 3.0, 4.4, 3.8), 190 * 16, 155 * 16)

    # 10. Chuông ngọc nhỏ đeo cổ (chỉ báo trạng thái Tự chủ + Gác cổng)
    collar_col = QColor("#22C55E") if (autopilot_enabled and mood != PetMood.SLEEPING) else QColor("#94A3B8")
    painter.setPen(QPen(QColor("#FFFFFF"), 1.5))
    painter.setBrush(collar_col)
    painter.drawEllipse(QPointF(0.0, 24.5), 4.2, 4.2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(255, 255, 255, 200))
    painter.drawEllipse(QPointF(-1.1, 23.3), 1.2, 1.2)

    # 11. Hiệu ứng hạt lấp lánh / trái tim / zZ quanh Bé Gọn
    if mood == PetMood.SLEEPING:
        painter.setPen(QColor("#C4B5FD"))
        drift = (tick_phase * 5.0) % 14.0
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.drawText(QPointF(23.0, -24.0 - drift * 0.6), "z")
        painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
        painter.drawText(QPointF(31.0, -33.0 - drift * 0.9), "Z")
    elif mood in (PetMood.ORGANIZING, PetMood.CLEANING):
        for k in range(4):
            ang = tick_phase * 2.4 + k * (math.tau / 4.0)
            ox = math.cos(ang) * 43.0
            oy = math.sin(ang) * 19.0
            col = QColor("#FDE047") if k % 2 == 0 else QColor("#5EEAD4")
            _draw_four_point_star(painter, ox, oy, 4.5 if k % 2 == 0 else 3.4, col)
    elif mood == PetMood.HAPPY or hover_blend > 0.45:
        rise = (tick_phase * 6.0) % 12.0
        h_col = QColor(251, 113, 133, int(215 * max(hover_blend, 0.85)))
        _draw_mini_heart(painter, 28.0, -28.0 - rise * 0.6, 5.4, h_col)
        _draw_four_point_star(painter, -30.0, -24.0 + math.sin(tick_phase * 2.0) * 2.5, 4.2, QColor("#FDE047"))
    elif mood == PetMood.ALERT:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#F59E0B"))
        painter.drawEllipse(QPointF(27.0, -27.0), 8.5, 8.5)
        painter.setPen(QColor("#FFFFFF"))
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        painter.drawText(QRectF(18.5, -35.5, 17.0, 17.0), Qt.AlignmentFlag.AlignCenter, "!")

    painter.restore()


def create_pet_avatar_pixmap(size: int = 64, *, mood: PetMood = PetMood.IDLE, is_dark: bool = False) -> QPixmap:
    """Tạo pixmap High-DPI sắc nét của Bé Gọn 2.0 để hiển thị trong Dashboard Hero Card & Popover."""
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    scale = (size * dpr) / 112.0
    render_pet_character(
        painter,
        (size * dpr) / 2.0,
        (size * dpr) / 2.0 + 4.0 * scale,
        scale,
        mood=mood,
        tick_phase=0.6,
        hover_blend=0.25 if mood == PetMood.HAPPY else 0.0,
        is_dark=is_dark,
    )
    painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


class PetSpeechBubble(QFrame):
    """Bong bóng hội thoại kính mờ có đuôi chỉ xuống Bé Gọn, kèm nút Hoàn tác hoặc 1-chạm nhận thư mục."""

    undo_clicked = Signal(int)
    adopt_folders_clicked = Signal()
    open_app_clicked = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._palette: ThemePalette = LIGHT_PALETTE
        self._undo_txn_id: int | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 18)  # chừa 8px đáy cho đuôi bong bóng

        self.card = QFrame()
        self.card.setObjectName("PetBubbleInner")
        c_lay = QVBoxLayout(self.card)
        c_lay.setContentsMargins(14, 11, 14, 11)
        c_lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(7)
        self.lbl_avatar = QLabel()
        self.lbl_avatar.setFixedSize(22, 22)
        self.lbl_name = QLabel("Bé Gọn")
        self.lbl_name.setStyleSheet("font-weight: 700; font-size: 12.5px;")
        self.lbl_badge = QLabel("AI")
        self.lbl_badge.setStyleSheet(
            "font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 7px;"
        )
        self.btn_close = QPushButton()
        self.btn_close.setFixedSize(22, 22)
        self.btn_close.setFlat(True)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.hide)
        head.addWidget(self.lbl_avatar)
        head.addWidget(self.lbl_name)
        head.addWidget(self.lbl_badge)
        head.addStretch()
        head.addWidget(self.btn_close)
        c_lay.addLayout(head)

        self.lbl_msg = QLabel("")
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setMaximumWidth(285)
        self.lbl_msg.setStyleSheet("font-size: 12.5px; line-height: 1.4;")
        c_lay.addWidget(self.lbl_msg)

        self.btn_row = QHBoxLayout()
        self.btn_row.setSpacing(6)

        self.btn_adopt = QPushButton("Tự chăm sóc Downloads & Tài liệu")
        self.btn_adopt.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_adopt.clicked.connect(lambda: (self.hide(), self.adopt_folders_clicked.emit()))
        self.btn_adopt.hide()

        self.btn_undo = QPushButton("Hoàn tác")
        self.btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_undo.clicked.connect(self._on_undo)
        self.btn_undo.hide()

        self.btn_open = QPushButton("Mở GỌN AI")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.clicked.connect(lambda: (self.hide(), self.open_app_clicked.emit()))

        self.btn_row.addWidget(self.btn_adopt)
        self.btn_row.addWidget(self.btn_undo)
        self.btn_row.addStretch()
        self.btn_row.addWidget(self.btn_open)
        c_lay.addLayout(self.btn_row)

        outer.addWidget(self.card)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._maybe_hide)
        self.apply_theme(LIGHT_PALETTE)
        self.hide()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        p = self._palette
        is_dark = p.name == "dark"

        rect = QRectF(8, 8, self.width() - 16, self.height() - 24)
        # Bóng mềm đa lớp
        for spread, alpha in ((5, 14), (3, 24), (1, 32)):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(2, 6, 23, alpha if is_dark else int(alpha * 0.55)))
            painter.drawRoundedRect(rect.adjusted(-spread, -spread + 2, spread, spread + 2), 16, 16)

        # Thân bong bóng + đuôi tam giác bo tròn chỉ xuống Bé Gọn
        path = QPainterPath()
        path.addRoundedRect(rect, 15, 15)
        tail_x = rect.center().x()
        tail = QPainterPath()
        tail.moveTo(tail_x - 8, rect.bottom() - 1)
        tail.lineTo(tail_x, rect.bottom() + 8)
        tail.lineTo(tail_x + 8, rect.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)

        bg = QColor(p.bg_elevated)
        bg.setAlpha(246)
        painter.setBrush(bg)
        painter.setPen(QPen(QColor(p.accent_primary), 1.5))
        painter.drawPath(path)
        painter.end()

    def _on_undo(self) -> None:
        if self._undo_txn_id is not None:
            self.undo_clicked.emit(self._undo_txn_id)
        self.hide()

    def _maybe_hide(self) -> None:
        if not self.underMouse():
            self.hide()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.lbl_avatar.setPixmap(create_pet_avatar_pixmap(22, mood=PetMood.HAPPY, is_dark=(p.name == "dark")))
        self.card.setStyleSheet(
            f"""
            QFrame#PetBubbleInner {{ background: transparent; border: none; }}
            QLabel {{ color: {p.text_primary}; background: transparent; }}
            QPushButton {{
                background-color: {p.bg_subtle};
                color: {p.text_primary};
                border: 1px solid {p.border_subtle};
                border-radius: 8px;
                padding: 5px 10px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {p.bg_hover}; border-color: {p.border_strong}; }}
            """
        )
        self.lbl_badge.setStyleSheet(
            f"background-color: {p.accent_soft}; color: {p.accent_text}; "
            "font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 8px;"
        )
        self.btn_adopt.setStyleSheet(
            f"QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 {p.accent_primary}, stop:1 #0EA5E9); "
            "color: #FFFFFF; border: none; border-radius: 8px; padding: 5px 11px; font-weight: 600; font-size: 11.5px; }"
            f"QPushButton:hover {{ background-color: {p.accent_hover}; }}"
        )
        self.btn_close.setIcon(get_svg_icon("x", p.text_muted, 12))
        self.update()

    def show_message(
        self,
        pet_name: str,
        anchor_rect: QRectF,
        message: str,
        *,
        undo_txn_id: int | None = None,
        needs_folder_setup: bool = False,
        duration_ms: int = 7500,
    ) -> None:
        self.lbl_name.setText(pet_name)
        self.lbl_msg.setText(message)
        self._undo_txn_id = undo_txn_id
        self.btn_undo.setVisible(bool(undo_txn_id))
        self.btn_adopt.setVisible(needs_folder_setup)

        self.adjustSize()
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRectF(0, 0, 1366, 768).toRect()

        x = int(anchor_rect.center().x() - self.width() / 2)
        x = max(geo.left() + 8, min(x, geo.right() - self.width() - 8))
        y = int(anchor_rect.top() - self.height() + 4)
        if y < geo.top() + 8:
            y = int(anchor_rect.bottom() + 4)

        self.move(x, y)
        self.show()
        self.raise_()
        if needs_folder_setup:
            self._hide_timer.start(16000)
        else:
            self._hide_timer.start(duration_ms)


class GonDesktopPetWidget(QWidget):
    """Linh thú nổi 'Bé Gọn 2.0' siêu dễ thương & bóng mịn luôn đồng hành trên Desktop Windows."""

    patrol_requested = Signal()
    adopt_folders_requested = Signal()
    open_inbox_requested = Signal()
    toggle_gatekeeper_requested = Signal(bool)
    toggle_autopilot_requested = Signal(bool)
    toggle_sleep_requested = Signal()
    undo_last_requested = Signal()
    open_main_requested = Signal()
    hide_pet_requested = Signal()
    files_dropped = Signal(list)
    position_changed = Signal(int, int)

    def __init__(self, pet_name: str = "Bé Gọn", parent=None) -> None:
        super().__init__(parent)
        self.pet_name = pet_name
        self._mood: PetMood = PetMood.IDLE
        self._autopilot_enabled: bool = True
        self._gatekeeper_enabled: bool = True
        self._palette: ThemePalette = LIGHT_PALETTE
        self._drag_hover: bool = False
        self._dragging: bool = False
        self._drag_offset = QPoint()
        self._press_global = QPoint()

        # Trạng thái hoạt ảnh mượt 30 FPS + theo chuột + hiệu ứng vuốt ve
        self._tick_phase: float = 0.0
        self._blink_timer: int = 90
        self._is_blinking: bool = False
        self._hovering: bool = False
        self._hover_blend: float = 0.0
        self._look_x: float = 0.0
        self._look_y: float = 0.0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(148, 158)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"{self.pet_name} — Nhấp để điều khiển · Nhấp đúp mở GỌN AI · Kéo thả tệp vào đây!")

        self.bubble = PetSpeechBubble()
        self.bubble.undo_clicked.connect(lambda _tid: self.undo_last_requested.emit())
        self.bubble.adopt_folders_clicked.connect(self.adopt_folders_requested.emit)
        self.bubble.open_app_clicked.connect(self.open_main_requested.emit)

        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._on_tick)
        self._anim_timer.start(33)

    def place_on_screen(self, x: int = -1, y: int = -1) -> None:
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRectF(0, 0, 1366, 768).toRect()
        if x >= geo.left() and y >= geo.top() and x <= geo.right() - 40 and y <= geo.bottom() - 40:
            self.move(x, y)
        else:
            self.move(geo.right() - self.width() - 22, geo.bottom() - self.height() - 18)

    def set_autopilot_enabled(self, enabled: bool) -> None:
        self._autopilot_enabled = enabled
        self.update()

    def set_gatekeeper_enabled(self, enabled: bool) -> None:
        self._gatekeeper_enabled = enabled
        self.update()

    def apply_status(self, status: PetStatusUpdate, *, show_bubble: bool = True) -> None:
        self._mood = status.mood
        self.update()
        if show_bubble and self.isVisible() and status.message:
            self.bubble.show_message(
                self.pet_name,
                QRectF(self.frameGeometry()),
                status.message,
                undo_txn_id=status.undo_txn_id,
                needs_folder_setup=status.needs_folder_setup,
            )

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.bubble.apply_theme(p)
        self.update()

    def _on_tick(self) -> None:
        speed = (
            0.05
            if self._mood == PetMood.SLEEPING
            else (0.14 if self._mood in (PetMood.ORGANIZING, PetMood.CLEANING, PetMood.HAPPY) else 0.09)
        )
        self._tick_phase = (self._tick_phase + speed) % (math.tau * 10)

        target_hover = 1.0 if (self._hovering or self._drag_hover) else 0.0
        self._hover_blend += (target_hover - self._hover_blend) * 0.22
        if not self._hovering:
            self._look_x *= 0.88
            self._look_y *= 0.88

        self._blink_timer -= 1
        if self._blink_timer <= 0:
            if self._is_blinking:
                self._is_blinking = False
                self._blink_timer = 85 + int(abs(math.sin(self._tick_phase)) * 65)
            else:
                self._is_blinking = True
                self._blink_timer = 5
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w, h = self.width(), self.height()
        cx = w / 2.0
        bob_amp = 2.0 if self._mood == PetMood.SLEEPING else (4.8 if self._mood == PetMood.HAPPY else 3.2)
        bob = math.sin(self._tick_phase) * bob_amp
        cy = h / 2.0 + 2.0 + bob

        # 1. Bóng mềm dưới đất (co giãn mềm theo nhịp bay)
        shadow_w = 27.0 - bob * 0.75
        sh_grad = QRadialGradient(cx, h - 28.0, shadow_w)
        sh_grad.setColorAt(0.0, QColor(15, 23, 42, 62))
        sh_grad.setColorAt(1.0, QColor(15, 23, 42, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(sh_grad))
        painter.drawEllipse(QPointF(cx, h - 28.0), shadow_w, 6.8)

        # 2. Vẽ nhân vật Bé Gọn 2.0
        render_pet_character(
            painter,
            cx,
            cy,
            1.06,
            mood=self._mood,
            tick_phase=self._tick_phase,
            is_blinking=self._is_blinking,
            hover_blend=self._hover_blend,
            drag_hover=self._drag_hover,
            autopilot_enabled=self._autopilot_enabled,
            look_x=self._look_x,
            look_y=self._look_y,
            is_dark=(self._palette.name == "dark"),
        )

        # 3. Nhãn trạng thái kính mờ tinh tế phía dưới (hiện rõ khi di chuột hoặc kéo file vào)
        pill_alpha = int(235 * max(self._hover_blend, 1.0 if self._drag_hover else 0.0))
        if pill_alpha > 12:
            if self._drag_hover:
                pill_txt = "Thả file để lọc ngay!"
            elif self._mood == PetMood.SLEEPING:
                pill_txt = f"{self.pet_name} · Đang ngủ"
            elif self._gatekeeper_enabled:
                pill_txt = f"{self.pet_name} · Gác cổng"
            else:
                pill_txt = self.pet_name
            pill_rect = QRectF(cx - 58, h - 23, 116, 20)
            is_dark = self._palette.name == "dark"
            bg_c = QColor(15, 23, 42, pill_alpha) if is_dark else QColor(255, 255, 255, pill_alpha)
            bd_c = QColor("#38BDF8" if self._drag_hover else self._palette.accent_primary)
            bd_c.setAlpha(pill_alpha)
            painter.setBrush(bg_c)
            painter.setPen(QPen(bd_c, 1.2))
            painter.drawRoundedRect(pill_rect, 10, 10)
            fg_c = QColor("#F8FAFC" if is_dark else "#0F172A")
            fg_c.setAlpha(pill_alpha)
            painter.setPen(fg_c)
            painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
            painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, pill_txt)

        painter.end()

    # ---------- Tương tác chuột: Vuốt ve, Theo chuột, Kéo di chuyển, Nhấp mở menu, Nhấp đúp mở app ----------

    def enterEvent(self, event) -> None:
        self._hovering = True
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovering = False
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.frameGeometry().topLeft()
        elif event.button() == Qt.MouseButton.RightButton:
            self._open_pet_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        dx = max(-1.0, min(1.0, (pos.x() - self.width() / 2.0) / 42.0))
        dy = max(-1.0, min(1.0, (pos.y() - self.height() / 2.0) / 42.0))
        self._look_x = dx * 2.8
        self._look_y = dy * 2.0

        if event.buttons() & Qt.MouseButton.LeftButton:
            curr = event.globalPosition().toPoint()
            if (curr - self._press_global).manhattanLength() > 5:
                self._dragging = True
            if self._dragging:
                self.move(curr - self._drag_offset)
                if self.bubble.isVisible():
                    self.bubble.hide()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._dragging:
                self._dragging = False
                self.position_changed.emit(self.x(), self.y())
            else:
                self._open_pet_menu(event.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.open_main_requested.emit()

    def _open_pet_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        p = self._palette
        menu.setStyleSheet(
            f"QMenu {{ background-color: {p.bg_elevated}; color: {p.text_primary}; border: 1px solid {p.border_strong}; border-radius: 10px; padding: 6px; }}"
            f"QMenu::item {{ padding: 7px 18px 7px 12px; border-radius: 6px; font-weight: 500; }}"
            f"QMenu::item:selected {{ background-color: {p.accent_soft}; color: {p.accent_text}; }}"
            f"QMenu::separator {{ height: 1px; background: {p.border_subtle}; margin: 4px 8px; }}"
        )

        act_patrol = menu.addAction(get_svg_icon("organize", p.accent_primary, 15), f"Cho {self.pet_name} đi tuần & dọn gọn ngay")
        act_inbox = menu.addAction(get_svg_icon("files", p.accent_primary, 15), "Mở Hộp đến Bé Gọn (GonAI_Inbox)")
        act_adopt = menu.addAction(get_svg_icon("plus", p.accent_primary, 15), "Thêm Downloads / Documents / Desktop")
        menu.addSeparator()

        act_gate = menu.addAction(
            get_svg_icon("shield", p.success if self._gatekeeper_enabled else p.text_muted, 15),
            "Cổng lọc tức thì: Đang gác cổng (Tắt)" if self._gatekeeper_enabled else "Cổng lọc tức thì: Đang tắt (Bật)",
        )
        act_auto = menu.addAction(
            get_svg_icon("automation", p.success if self._autopilot_enabled else p.text_muted, 15),
            "Tắt chế độ Tự chủ 100%" if self._autopilot_enabled else "Bật chế độ Tự chủ 100%",
        )
        act_sleep = menu.addAction(
            get_svg_icon("moon" if self._mood != PetMood.SLEEPING else "sun", p.text_secondary, 15),
            f"Đánh thức {self.pet_name}" if self._mood == PetMood.SLEEPING else f"Cho {self.pet_name} ngủ tạm nghỉ",
        )
        act_undo = menu.addAction(get_svg_icon("undo", p.text_primary, 15), f"Hoàn tác việc {self.pet_name} vừa làm")
        menu.addSeparator()
        act_open = menu.addAction(get_svg_icon("dashboard", p.text_primary, 15), "Mở bảng điều khiển GỌN AI")
        act_hide = menu.addAction(get_svg_icon("x", p.text_muted, 15), f"Ẩn {self.pet_name} (mở lại từ System Tray)")

        chosen = menu.exec(global_pos)
        if chosen == act_patrol:
            self.patrol_requested.emit()
        elif chosen == act_inbox:
            self.open_inbox_requested.emit()
        elif chosen == act_adopt:
            self.adopt_folders_requested.emit()
        elif chosen == act_gate:
            self.toggle_gatekeeper_requested.emit(not self._gatekeeper_enabled)
        elif chosen == act_auto:
            self.toggle_autopilot_requested.emit(not self._autopilot_enabled)
        elif chosen == act_sleep:
            self.toggle_sleep_requested.emit()
        elif chosen == act_undo:
            self.undo_last_requested.emit()
        elif chosen == act_open:
            self.open_main_requested.emit()
        elif chosen == act_hide:
            self.hide_pet_requested.emit()

    # ---------- Kéo thả tệp/thư mục trực tiếp lên Bé Gọn ----------

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            self._drag_hover = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._drag_hover = False
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        self._drag_hover = False
        self.update()
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile() and os.path.exists(u.toLocalFile())]
        if paths:
            self.files_dropped.emit(paths)

    def closeEvent(self, event) -> None:
        self.bubble.hide()
        super().closeEvent(event)
