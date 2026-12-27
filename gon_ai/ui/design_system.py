"""Design System 2.0 — Bảng màu Jade Pearl (Light) & Obsidian Aurora (Dark), Windows 11 Mica, QSS tinh chỉnh & checkmark sắc nét."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from pathlib import Path
import sys
import tempfile

from PySide6.QtGui import QColor, QPalette


@dataclass(frozen=True)
class ThemePalette:
    name: str  # "light" | "dark"
    bg_canvas: str
    bg_sidebar: str
    bg_surface: str
    bg_subtle: str
    bg_elevated: str
    bg_hover: str
    border_subtle: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent_primary: str
    accent_hover: str
    accent_soft: str
    accent_text: str
    success: str
    success_soft: str
    warning: str
    warning_soft: str
    danger: str
    danger_soft: str
    info: str
    info_soft: str
    chart_palette: tuple[str, ...]


LIGHT_PALETTE = ThemePalette(
    name="light",
    bg_canvas="#F3F6FA",
    bg_sidebar="#EBF0F6",
    bg_surface="#FFFFFF",
    bg_subtle="#F1F5F9",
    bg_elevated="#FFFFFF",
    bg_hover="#E6EEF5",
    border_subtle="#E2E8F0",
    border_strong="#CBD5E1",
    text_primary="#0F172A",
    text_secondary="#475569",
    text_muted="#64748B",
    accent_primary="#0D9488",
    accent_hover="#0F766E",
    accent_soft="#E6F7F5",
    accent_text="#0F6B63",
    success="#16A34A",
    success_soft="#DCFCE7",
    warning="#D97706",
    warning_soft="#FEF3C7",
    danger="#DC2626",
    danger_soft="#FEE2E2",
    info="#2563EB",
    info_soft="#DBEAFE",
    chart_palette=("#0D9488", "#2563EB", "#7C3AED", "#D97706", "#10B981", "#E11D48", "#475569", "#0284C7"),
)

DARK_PALETTE = ThemePalette(
    name="dark",
    bg_canvas="#0B101B",
    bg_sidebar="#0F1624",
    bg_surface="#151E30",
    bg_subtle="#1C273D",
    bg_elevated="#1F2B44",
    bg_hover="#24334F",
    border_subtle="#24324A",
    border_strong="#364A6E",
    text_primary="#F8FAFC",
    text_secondary="#A5B4CB",
    text_muted="#7386A3",
    accent_primary="#14B8A6",
    accent_hover="#2DD4BF",
    accent_soft="#11343B",
    accent_text="#5EEAD4",
    success="#4ADE80",
    success_soft="#123026",
    warning="#FBBF24",
    warning_soft="#332612",
    danger="#FB7185",
    danger_soft="#361824",
    info="#60A5FA",
    info_soft="#162947",
    chart_palette=("#14B8A6", "#38BDF8", "#A78BFA", "#FBBF24", "#34D399", "#FB7185", "#94A3B8", "#60A5FA"),
)

CATEGORY_COLORS: dict[str, tuple[str, str]] = {
    # (light, dark)
    "document": ("#0D9488", "#14B8A6"),
    "image": ("#2563EB", "#38BDF8"),
    "video": ("#7C3AED", "#A78BFA"),
    "audio": ("#D97706", "#FBBF24"),
    "code": ("#059669", "#34D399"),
    "engineering": ("#0284C7", "#60A5FA"),
    "archive": ("#E11D48", "#FB7185"),
    "installer": ("#9333EA", "#C084FC"),
    "other": ("#64748B", "#94A3B8"),
    "folder": ("#0D9488", "#14B8A6"),
}


def _ensure_checkmark_svg() -> str:
    """Tạo tệp SVG dấu tích trắng sắc nét dùng chung cho QCheckBox::indicator:checked."""
    p = Path(tempfile.gettempdir()) / "gon_ai_checkmark_v2.svg"
    if not p.exists():
        try:
            p.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">'
                '<path d="M2.6 7.3L5.6 10.2L11.4 3.8" fill="none" stroke="#FFFFFF" '
                'stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/></svg>',
                encoding="utf-8",
            )
        except Exception:
            return ""
    return p.as_posix()


def detect_windows_dark_mode() -> bool:
    """Đọc cấu hình Dark/Light Mode hiện tại của Windows 11 từ Registry."""
    if sys.platform != "win32":
        return False
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
    except Exception:
        return False


def resolve_palette(theme_mode: str) -> ThemePalette:
    if theme_mode == "dark":
        return DARK_PALETTE
    if theme_mode == "light":
        return LIGHT_PALETTE
    return DARK_PALETTE if detect_windows_dark_mode() else LIGHT_PALETTE


def apply_windows_dwm_styling(widget, is_dark: bool, enable_mica: bool = True) -> None:
    """Áp dụng thanh tiêu đề Dark/Light và hiệu ứng Windows 11 Mica tinh tế qua DWM API."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwmapi = ctypes.windll.dwmapi
        dark_val = ctypes.c_int(1 if is_dark else 0)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        if enable_mica:
            backdrop = ctypes.c_int(2)
            dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
    except Exception:
        pass


def build_qt_palette(p: ThemePalette) -> QPalette:
    """Tạo QPalette đầy đủ đồng bộ Light/Dark để Windows 11 không rò màu nền tối vào Light Mode."""
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(p.bg_canvas))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(p.text_primary))
    pal.setColor(QPalette.ColorRole.Base, QColor(p.bg_surface))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(p.bg_canvas))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(p.bg_elevated))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(p.text_primary))
    pal.setColor(QPalette.ColorRole.Text, QColor(p.text_primary))
    pal.setColor(QPalette.ColorRole.Button, QColor(p.bg_surface))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(p.text_primary))
    pal.setColor(QPalette.ColorRole.BrightText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(p.accent_primary))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(p.text_muted))
    return pal


def build_stylesheet(p: ThemePalette) -> str:
    """Biên dịch bộ QSS tinh tế cho toàn bộ giao diện GỌN AI 2.0."""
    is_dark = p.name == "dark"
    check_svg = _ensure_checkmark_svg()
    check_img_rule = f'image: url("{check_svg}");' if check_svg else ""

    btn_grad = (
        "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #14B8A6, stop:1 #0EA5E9)"
        if is_dark
        else "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0F766E, stop:1 #0D9488)"
    )
    btn_grad_hover = (
        "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #2DD4BF, stop:1 #38BDF8)"
        if is_dark
        else "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0D9488, stop:1 #0284C7)"
    )
    hero_grad = (
        "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #112436, stop:0.55 #132A38, stop:1 #16223A)"
        if is_dark
        else "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ECFEFF, stop:0.55 #F0FDFA, stop:1 #EFF6FF)"
    )
    hero_border = "#1F4F5C" if is_dark else "#99F6E4"

    return f"""
    * {{
        font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif;
        outline: none;
    }}

    QMainWindow, QDialog {{
        background-color: {p.bg_canvas};
        color: {p.text_primary};
    }}

    QWidget {{
        color: {p.text_primary};
        font-size: 13px;
    }}

    QLabel {{
        background-color: transparent;
    }}

    QWidget#Sidebar {{
        background-color: {p.bg_sidebar};
        border-right: 1px solid {p.border_subtle};
    }}
    QWidget#Sidebar QScrollArea,
    QWidget#Sidebar QScrollArea > QWidget,
    QWidget#Sidebar QScrollArea > QWidget > QWidget {{
        background-color: {p.bg_sidebar};
        border: none;
    }}

    QWidget#Topbar {{
        background-color: {p.bg_surface};
        border-bottom: 1px solid {p.border_subtle};
    }}

    QWidget#InspectorPanel {{
        background-color: {p.bg_surface};
        border-left: 1px solid {p.border_subtle};
    }}
    QWidget#InspectorPanel QScrollArea,
    QWidget#InspectorPanel QScrollArea > QWidget,
    QWidget#InspectorPanel QScrollArea > QWidget > QWidget {{
        background-color: {p.bg_surface};
        border: none;
    }}

    QWidget#ContentArea {{
        background-color: {p.bg_canvas};
    }}
    QWidget#ContentArea QScrollArea,
    QWidget#ContentArea QScrollArea > QWidget,
    QWidget#ContentArea QScrollArea > QWidget > QWidget {{
        background-color: {p.bg_canvas};
        border: none;
    }}

    /* Cards & Glass Surfaces */
    QFrame#Card, QWidget#Card {{
        background-color: {p.bg_surface};
        border: 1px solid {p.border_subtle};
        border-radius: 14px;
    }}

    QFrame#MetricCard {{
        background-color: {p.bg_surface};
        border: 1px solid {p.border_subtle};
        border-radius: 14px;
    }}
    QFrame#MetricCard:hover {{
        border: 1px solid {p.accent_primary};
        background-color: {p.bg_elevated};
    }}

    QFrame#HeroCard {{
        background: {hero_grad};
        border: 1px solid {hero_border};
        border-radius: 16px;
    }}

    QFrame#SuggestionCard {{
        background-color: {p.bg_surface};
        border: 1px solid {p.border_subtle};
        border-radius: 13px;
    }}
    QFrame#SuggestionCard:hover {{
        border: 1px solid {p.border_strong};
        background-color: {p.bg_elevated};
    }}

    QFrame#SubtleCard {{
        background-color: {p.bg_subtle};
        border: 1px solid {p.border_subtle};
        border-radius: 10px;
    }}

    QFrame#SearchBarFrame {{
        background-color: {p.bg_subtle};
        border: 1px solid {p.border_subtle};
        border-radius: 19px;
    }}
    QFrame#SearchBarFrame:hover {{
        border-color: {p.border_strong};
    }}

    /* Typography */
    QLabel#PageTitle {{
        font-size: 22px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {p.text_secondary};
    }}

    QLabel#SectionTitle {{
        font-size: 15px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#MutedLabel {{
        color: {p.text_muted};
        font-size: 12px;
    }}

    QLabel#SecondaryLabel {{
        color: {p.text_secondary};
        font-size: 12px;
    }}

    QLabel#KpiValue {{
        font-size: 23px;
        font-weight: 700;
        color: {p.text_primary};
    }}

    QLabel#KpiLabel {{
        font-size: 12.5px;
        font-weight: 600;
        color: {p.text_secondary};
    }}

    QLabel#SidebarGroupLabel {{
        font-size: 10.5px;
        font-weight: 700;
        color: {p.text_muted};
        padding: 12px 12px 4px 12px;
    }}

    QLabel#KeycapBadge {{
        background-color: {p.bg_surface};
        color: {p.text_muted};
        border: 1px solid {p.border_subtle};
        border-radius: 6px;
        padding: 1px 6px;
        font-size: 11px;
        font-weight: 600;
    }}

    QLabel#MonoLabel {{
        font-family: "Cascadia Code", "Consolas", monospace;
        font-size: 11.5px;
        color: {p.text_secondary};
    }}

    /* Buttons */
    QPushButton {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {p.border_subtle};
        border-radius: 9px;
        padding: 7px 14px;
        font-weight: 600;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background-color: {p.bg_hover};
        border-color: {p.border_strong};
    }}
    QPushButton:pressed {{
        background-color: {p.bg_subtle};
    }}
    QPushButton:disabled {{
        color: {p.text_muted};
        background-color: {p.bg_subtle};
    }}

    QPushButton#PrimaryButton {{
        background: {btn_grad};
        color: #FFFFFF;
        border: none;
        border-radius: 9px;
        padding: 7px 15px;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{
        background: {btn_grad_hover};
    }}
    QPushButton#PrimaryButton:disabled {{
        background: {p.border_strong};
        color: {p.text_muted};
    }}

    QPushButton#DangerButton {{
        background-color: {p.danger_soft};
        color: {p.danger};
        border: 1px solid {p.danger};
        border-radius: 9px;
        font-weight: 600;
    }}
    QPushButton#DangerButton:hover {{
        background-color: {p.danger};
        color: #FFFFFF;
    }}

    QPushButton#GhostButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-radius: 8px;
        color: {p.text_secondary};
        padding: 5px 9px;
        font-weight: 500;
    }}
    QPushButton#GhostButton:hover {{
        background-color: {p.bg_hover};
        color: {p.text_primary};
    }}

    QPushButton#NavButton {{
        background-color: transparent;
        border: 1px solid transparent;
        border-left: 3px solid transparent;
        border-radius: 9px;
        text-align: left;
        padding: 7px 10px;
        color: {p.text_secondary};
        font-weight: 500;
        font-size: 13px;
    }}
    QPushButton#NavButton:hover {{
        background-color: {p.bg_hover};
        color: {p.text_primary};
    }}
    QPushButton#NavButton[active="true"] {{
        background-color: {p.accent_soft};
        border-left: 3px solid {p.accent_primary};
        color: {p.accent_text};
        font-weight: 700;
    }}

    QPushButton#PillButton {{
        background-color: {p.bg_subtle};
        border: 1px solid {p.border_subtle};
        border-radius: 16px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 600;
        color: {p.text_secondary};
    }}
    QPushButton#PillButton:hover {{
        background-color: {p.bg_hover};
        color: {p.text_primary};
        border-color: {p.border_strong};
    }}
    QPushButton#PillButton[active="true"] {{
        background-color: {p.accent_soft};
        color: {p.accent_text};
        border: 1px solid {p.accent_primary};
        font-weight: 700;
    }}

    /* Inputs */
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {p.bg_subtle};
        color: {p.text_primary};
        border: 1px solid {p.border_subtle};
        border-radius: 9px;
        padding: 7px 11px;
        selection-background-color: {p.accent_primary};
        selection-color: #FFFFFF;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border: 1.5px solid {p.accent_primary};
        background-color: {p.bg_surface};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p.bg_elevated};
        border: 1px solid {p.border_strong};
        border-radius: 8px;
        selection-background-color: {p.accent_soft};
        selection-color: {p.accent_text};
        padding: 4px;
    }}

    /* Tables & Trees */
    QTableView, QTableWidget, QTreeWidget, QTreeView, QListWidget {{
        background-color: {p.bg_surface};
        alternate-background-color: {p.bg_canvas};
        border: 1px solid {p.border_subtle};
        border-radius: 11px;
        gridline-color: transparent;
        selection-background-color: {p.accent_soft};
        selection-color: {p.accent_text};
    }}
    QHeaderView::section {{
        background-color: {p.bg_subtle};
        color: {p.text_secondary};
        font-weight: 700;
        font-size: 11.5px;
        padding: 8px 11px;
        border: none;
        border-bottom: 1px solid {p.border_subtle};
    }}
    QTableView::item, QTableWidget::item, QTreeWidget::item, QListWidget::item {{
        padding: 6px 9px;
        border-bottom: 1px solid {p.border_subtle};
    }}
    QTableView::item:hover, QTableWidget::item:hover, QTreeWidget::item:hover, QListWidget::item:hover {{
        background-color: {p.bg_hover};
    }}

    /* Tabs */
    QTabWidget::pane {{
        border: 1px solid {p.border_subtle};
        border-radius: 12px;
        background-color: {p.bg_surface};
        top: -1px;
    }}
    QTabBar::tab {{
        background-color: transparent;
        color: {p.text_secondary};
        padding: 8px 15px;
        margin-right: 4px;
        border-top-left-radius: 9px;
        border-top-right-radius: 9px;
        border: 1px solid transparent;
        font-weight: 600;
    }}
    QTabBar::tab:hover {{
        background-color: {p.bg_hover};
        color: {p.text_primary};
    }}
    QTabBar::tab:selected {{
        background-color: {p.bg_surface};
        color: {p.accent_text};
        border: 1px solid {p.border_subtle};
        border-bottom-color: {p.bg_surface};
        font-weight: 700;
    }}

    /* Progress Bar */
    QProgressBar {{
        background-color: {p.bg_subtle};
        border: none;
        border-radius: 5px;
        height: 8px;
        text-align: center;
        font-size: 10px;
    }}
    QProgressBar::chunk {{
        background: {btn_grad};
        border-radius: 5px;
    }}

    /* Scrollbars */
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 3px 1px 3px 1px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.border_strong};
        border-radius: 3.5px;
        min-height: 30px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {p.text_muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 7px;
        margin: 1px 3px 1px 3px;
    }}
    QScrollBar::handle:horizontal {{
        background: {p.border_strong};
        border-radius: 3.5px;
        min-width: 30px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}

    /* Context Menu */
    QMenu {{
        background-color: {p.bg_elevated};
        border: 1px solid {p.border_strong};
        border-radius: 10px;
        padding: 6px;
    }}
    QMenu::item {{
        padding: 7px 24px 7px 12px;
        border-radius: 6px;
        font-weight: 500;
    }}
    QMenu::item:selected {{
        background-color: {p.accent_soft};
        color: {p.accent_text};
    }}
    QMenu::separator {{
        height: 1px;
        background: {p.border_subtle};
        margin: 4px 8px;
    }}

    /* Splitter */
    QSplitter::handle {{
        background-color: {p.border_subtle};
    }}
    QSplitter::handle:horizontal {{
        width: 2px;
    }}
    QSplitter::handle:vertical {{
        height: 2px;
    }}

    /* Checkboxes with crisp white checkmark SVG */
    QCheckBox {{
        spacing: 8px;
    }}
    QCheckBox::indicator {{
        width: 17px;
        height: 17px;
        border-radius: 5px;
        border: 1.5px solid {p.border_strong};
        background-color: {p.bg_surface};
    }}
    QCheckBox::indicator:hover {{
        border-color: {p.accent_primary};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p.accent_primary};
        border-color: {p.accent_primary};
        {check_img_rule}
    }}

    QToolTip {{
        background-color: {p.bg_elevated};
        color: {p.text_primary};
        border: 1px solid {p.border_strong};
        border-radius: 8px;
        padding: 6px 10px;
        font-size: 12px;
    }}
    """
