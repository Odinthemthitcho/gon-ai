"""1. Tổng quan — Dashboard thông minh 100% từ dữ liệu thực tế (9 KPI, 4 biểu đồ, Top 10 & Đề xuất AI)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.constants import format_size
from gon_ai.core.pet_autopilot import PetMood
from gon_ai.ui.components.charts import (
    DonutBreakdownChart,
    DriveMetersWidget,
    InteractiveTreemapWidget,
    StorageHistoryChart,
)
from gon_ai.ui.components.desktop_pet import create_pet_avatar_pixmap
from gon_ai.ui.components.widgets import MetricCard, StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon, get_svg_pixmap


class DashboardView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        self.lay = QVBoxLayout(body)
        self.lay.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.lay.setContentsMargins(24, 20, 24, 24)
        self.lay.setSpacing(18)

        # Header
        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl_t = QLabel("Tổng quan dữ liệu")
        lbl_t.setObjectName("PageTitle")
        lbl_sub = QLabel("Số liệu thực tế từ ổ đĩa và các thư mục đã được bạn cấp quyền quản lý.")
        lbl_sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl_t)
        t_col.addWidget(lbl_sub)

        self.btn_rescan = QPushButton(" Quét cập nhật")
        self.btn_rescan.clicked.connect(lambda: self.controller.start_full_scan())
        self.btn_organize = QPushButton(" Sắp xếp thông minh")
        self.btn_organize.setObjectName("PrimaryButton")
        self.btn_organize.clicked.connect(lambda: self.controller.navigate_requested.emit("organize"))

        hdr.addLayout(t_col, 1)
        hdr.addWidget(self.btn_rescan)
        hdr.addWidget(self.btn_organize)
        self.lay.addLayout(hdr)

        # Hero Banner Bé Gọn 2.0 + Trạng thái Cloud AI sống động
        self.hero_card = QFrame()
        self.hero_card.setObjectName("HeroCard")
        h_lay = QHBoxLayout(self.hero_card)
        h_lay.setContentsMargins(20, 16, 20, 16)
        h_lay.setSpacing(16)

        self.lbl_hero_pet = QLabel()
        self.lbl_hero_pet.setFixedSize(72, 72)
        self.lbl_hero_pet.setAlignment(Qt.AlignmentFlag.AlignCenter)

        hero_txt = QVBoxLayout()
        hero_txt.setSpacing(4)
        self.lbl_hero_title = QLabel("Bé Gọn đang gác cổng thông minh")
        self.lbl_hero_title.setStyleSheet("font-size: 16.5px; font-weight: 700;")
        self.lbl_hero_desc = QLabel("Mọi tệp tải về hoặc thả vào Hộp đến đều được AI đọc hiểu, đổi tên & phân loại tức thì.")
        self.lbl_hero_desc.setObjectName("SecondaryLabel")
        self.lbl_hero_desc.setWordWrap(True)

        hero_pills = QHBoxLayout()
        hero_pills.setSpacing(8)
        self.lbl_hero_ai_pill = QLabel("Cloud AI")
        self.lbl_hero_gate_pill = QLabel("Cổng lọc tức thì")
        hero_pills.addWidget(self.lbl_hero_ai_pill)
        hero_pills.addWidget(self.lbl_hero_gate_pill)
        hero_pills.addStretch()

        hero_txt.addWidget(self.lbl_hero_title)
        hero_txt.addWidget(self.lbl_hero_desc)
        hero_txt.addLayout(hero_pills)

        hero_btns = QVBoxLayout()
        hero_btns.setSpacing(7)
        self.btn_hero_patrol = QPushButton(" Cho Bé Gọn dọn ngay")
        self.btn_hero_patrol.setObjectName("PrimaryButton")
        self.btn_hero_patrol.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_hero_patrol.clicked.connect(lambda: self.controller.pet_engine.trigger_patrol_now())
        self.btn_hero_inbox = QPushButton(" Mở Hộp đến Bé Gọn")
        self.btn_hero_inbox.setObjectName("PillButton")
        self.btn_hero_inbox.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_hero_inbox.clicked.connect(lambda: self.controller.open_pet_inbox_folder())
        hero_btns.addWidget(self.btn_hero_patrol)
        hero_btns.addWidget(self.btn_hero_inbox)

        h_lay.addWidget(self.lbl_hero_pet)
        h_lay.addLayout(hero_txt, 1)
        h_lay.addLayout(hero_btns)
        self.lay.addWidget(self.hero_card)

        # Empty onboarding banner (chỉ hiện khi chưa thêm thư mục nào)
        self.empty_banner = StateBanner(
            "files",
            "Bắt đầu sắp xếp dữ liệu gọn gàng cùng GỌN AI",
            "Chọn một thư mục trên máy để lập chỉ mục an toàn (hoặc mở Chế độ Demo tách biệt trong Cài đặt để trải nghiệm ngay mà không chạm dữ liệu thật).",
            "Chọn thư mục đầu tiên",
        )
        self.empty_banner.action_clicked.connect(self._on_add_first)
        self.lay.addWidget(self.empty_banner)

        # 9 KPI Cards (3 cột x 3 hàng với huy hiệu màu ngữ nghĩa rõ ràng, khóa chiều cao tuyệt đối chống chồng dòng)
        kpi_wrap = QWidget()
        kpi_wrap.setFixedHeight(124 * 3 + 12 * 2)
        kpi_wrap.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        kpi_grid = QGridLayout(kpi_wrap)
        kpi_grid.setContentsMargins(0, 0, 0, 0)
        kpi_grid.setHorizontalSpacing(12)
        kpi_grid.setVerticalSpacing(12)
        self.card_disk_total = MetricCard("Tổng dung lượng ổ đĩa", "—", "Tất cả ổ đĩa cố định", "hard_drive", tone="info")
        self.card_disk_used = MetricCard("Dung lượng đã sử dụng", "—", "Đang dùng trên hệ thống", "storage", tone="violet")
        self.card_disk_free = MetricCard("Dung lượng còn trống", "—", "Khả dụng ngay", "check", tone="success")
        self.card_indexed = MetricCard("Tổng tệp đã lập chỉ mục", "0", "Chỉ mục SQLite + FTS5", "files", tone="accent")
        self.card_unclassified = MetricCard("Tệp chưa phân loại", "0", "Sẵn sàng để AI gợi ý", "organize", tone="info")
        self.card_duplicates = MetricCard("Tệp trùng lặp dư", "0", "Xác minh SHA-256", "duplicates", tone="warning")
        self.card_junk = MetricCard("Tệp rác có thể xử lý", "0 B", "Nhóm 1 & 2 an toàn", "cleanup", tone="danger")
        self.card_reclaimed = MetricCard("Đã giải phóng thực tế", "0 B", "Qua các giao dịch hoàn tất", "shield", tone="success")
        self.card_ai_done = MetricCard("Tài liệu AI đã đọc hiểu", "0", "Nội dung, OCR & chủ đề", "cpu", tone="violet")

        self._kpi_cards = [
            (self.card_disk_total, "storage"),
            (self.card_disk_used, "storage"),
            (self.card_disk_free, "storage"),
            (self.card_indexed, "files"),
            (self.card_unclassified, "organize"),
            (self.card_duplicates, "duplicates"),
            (self.card_junk, "cleanup"),
            (self.card_reclaimed, "history"),
            (self.card_ai_done, "search"),
        ]
        for idx, (card, nav_target) in enumerate(self._kpi_cards):
            card.clicked.connect(lambda t=nav_target: self.controller.navigate_requested.emit(t))
            kpi_grid.addWidget(card, idx // 3, idx % 3)
        self.lay.addWidget(kpi_wrap)

        # Khu vực Đề xuất thông minh
        sugg_head = QLabel("Đề xuất thông minh từ dữ liệu thực tế")
        sugg_head.setObjectName("SectionTitle")
        sugg_head.setStyleSheet("padding-top: 6px;")
        self.lay.addWidget(sugg_head)
        self.sugg_container = QVBoxLayout()
        self.sugg_container.setSpacing(8)
        self.lay.addLayout(self.sugg_container)

        # Hàng biểu đồ 1: Phân bố loại tệp + Ổ đĩa
        charts_row1 = QHBoxLayout()
        charts_row1.setSpacing(14)

        c1 = QFrame()
        c1.setObjectName("Card")
        c1.setMinimumHeight(260)
        c1_lay = QVBoxLayout(c1)
        c1_lay.setContentsMargins(16, 14, 16, 14)
        c1_t = QLabel("Phân bố dung lượng theo loại tệp")
        c1_t.setObjectName("SectionTitle")
        self.donut_chart = DonutBreakdownChart()
        c1_lay.addWidget(c1_t)
        c1_lay.addWidget(self.donut_chart, 1)

        c2 = QFrame()
        c2.setObjectName("Card")
        c2.setMinimumHeight(260)
        c2_lay = QVBoxLayout(c2)
        c2_lay.setContentsMargins(16, 14, 16, 14)
        c2_t = QLabel("Dung lượng theo từng ổ đĩa")
        c2_t.setObjectName("SectionTitle")
        self.drive_meters = DriveMetersWidget()
        c2_lay.addWidget(c2_t)
        c2_lay.addWidget(self.drive_meters, 1)

        charts_row1.addWidget(c1, 1)
        charts_row1.addWidget(c2, 1)
        self.lay.addLayout(charts_row1)

        # Hàng biểu đồ 2: Treemap thư mục chiếm dung lượng + Thay đổi theo thời gian
        charts_row2 = QHBoxLayout()
        charts_row2.setSpacing(14)

        c3 = QFrame()
        c3.setObjectName("Card")
        c3.setMinimumHeight(280)
        c3_lay = QVBoxLayout(c3)
        c3_lay.setContentsMargins(16, 14, 16, 14)
        c3_hdr = QHBoxLayout()
        c3_t = QLabel("Treemap thư mục chiếm nhiều dung lượng")
        c3_t.setObjectName("SectionTitle")
        btn_full_tm = QPushButton("Phân tích sâu →")
        btn_full_tm.setObjectName("GhostButton")
        btn_full_tm.clicked.connect(lambda: self.controller.navigate_requested.emit("storage"))
        c3_hdr.addWidget(c3_t)
        c3_hdr.addStretch()
        c3_hdr.addWidget(btn_full_tm)
        self.treemap = InteractiveTreemapWidget()
        self.treemap.folder_drilled.connect(lambda path: self.controller.navigate_requested.emit("storage"))
        c3_lay.addLayout(c3_hdr)
        c3_lay.addWidget(self.treemap, 1)

        c4 = QFrame()
        c4.setObjectName("Card")
        c4.setMinimumHeight(280)
        c4_lay = QVBoxLayout(c4)
        c4_lay.setContentsMargins(16, 14, 16, 14)
        c4_t = QLabel("Biến động dung lượng theo thời gian")
        c4_t.setObjectName("SectionTitle")
        self.history_chart = StorageHistoryChart()
        c4_lay.addWidget(c4_t)
        c4_lay.addWidget(self.history_chart, 1)

        charts_row2.addWidget(c3, 3)
        charts_row2.addWidget(c4, 2)
        self.lay.addLayout(charts_row2)

        # Top 10 tệp lớn nhất & Top 10 thư mục lớn nhất
        top_row = QHBoxLayout()
        top_row.setSpacing(14)

        f_card = QFrame()
        f_card.setObjectName("Card")
        fc_lay = QVBoxLayout(f_card)
        fc_lay.setContentsMargins(18, 16, 18, 16)
        fc_lay.setSpacing(10)
        lbl_tf = QLabel("Top 10 tệp lớn nhất")
        lbl_tf.setObjectName("SectionTitle")
        fc_lay.addWidget(lbl_tf)
        self.tbl_top_files = QTableWidget(0, 3)
        self.tbl_top_files.setHorizontalHeaderLabels(["Tên tệp", "Dung lượng", "Loại"])
        self.tbl_top_files.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_top_files.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_top_files.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_top_files.verticalHeader().setVisible(False)
        self.tbl_top_files.verticalHeader().setDefaultSectionSize(34)
        self.tbl_top_files.setShowGrid(False)
        self.tbl_top_files.setAlternatingRowColors(True)
        self.tbl_top_files.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_top_files.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_top_files.setMinimumHeight(250)
        self.tbl_top_files.cellClicked.connect(self._on_top_file_clicked)
        fc_lay.addWidget(self.tbl_top_files)

        d_card = QFrame()
        d_card.setObjectName("Card")
        dc_lay = QVBoxLayout(d_card)
        dc_lay.setContentsMargins(18, 16, 18, 16)
        dc_lay.setSpacing(10)
        lbl_td = QLabel("Top 10 thư mục lớn nhất")
        lbl_td.setObjectName("SectionTitle")
        dc_lay.addWidget(lbl_td)
        self.tbl_top_folders = QTableWidget(0, 3)
        self.tbl_top_folders.setHorizontalHeaderLabels(["Thư mục", "Dung lượng", "Số tệp"])
        self.tbl_top_folders.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_top_folders.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_top_folders.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_top_folders.verticalHeader().setVisible(False)
        self.tbl_top_folders.verticalHeader().setDefaultSectionSize(34)
        self.tbl_top_folders.setShowGrid(False)
        self.tbl_top_folders.setAlternatingRowColors(True)
        self.tbl_top_folders.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_top_folders.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_top_folders.setMinimumHeight(250)
        dc_lay.addWidget(self.tbl_top_folders)

        top_row.addWidget(f_card, 1)
        top_row.addWidget(d_card, 1)
        self.lay.addLayout(top_row)

        scroll.setWidget(body)
        outer.addWidget(scroll)
        self._top_files_cache: list[dict] = []

    def _on_add_first(self) -> None:
        self.window().prompt_add_folder()

    def _on_top_file_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._top_files_cache):
            self.controller.file_selected.emit(int(self._top_files_cache[row]["id"]))

    def refresh(self) -> None:
        disk = self.controller.storage_analyzer.get_total_disk_summary()
        metrics = self.controller.repo.get_dashboard_metrics()
        roots = self.controller.repo.list_roots()

        self.empty_banner.setVisible(len(roots) == 0)

        # Cập nhật trạng thái Hero Bé Gọn 2.0
        ai_st = self.controller.ai_provider.probe_status()
        ai_pill_txt = f"AI: {ai_st.label}" + (" + Vision" if ai_st.vision_available else "")
        self.lbl_hero_ai_pill.setText(ai_pill_txt)
        gate_on = self.controller.settings.pet.instant_gatekeeper_enabled
        self.lbl_hero_gate_pill.setText(
            f"Gác cổng tức thì: {len(roots)} thư mục" if gate_on else "Cổng lọc tức thì đang tạm tắt"
        )
        self.lbl_hero_title.setText(
            f"{self.controller.settings.pet.pet_name} đang sẵn sàng chăm sóc {len(roots)} thư mục của bạn"
            if roots
            else f"{self.controller.settings.pet.pet_name} sẵn sàng đồng hành cùng bạn"
        )

        self.card_disk_total.set_data(format_size(disk["total_bytes"]), f"{len(disk['drives'])} ổ đĩa cục bộ")
        self.card_disk_used.set_data(format_size(disk["used_bytes"]), f"Chiếm {disk['used_percent']}% tổng dung lượng")
        self.card_disk_free.set_data(format_size(disk["free_bytes"]), "Dung lượng trống sẵn sàng")
        self.card_indexed.set_data(f"{metrics['total_files']:,}".replace(",", "."), f"Tổng dữ liệu quản lý: {format_size(metrics['indexed_bytes'])}")
        self.card_unclassified.set_data(f"{metrics['unclassified_files']:,}".replace(",", "."), "Nhấn để AI đề xuất tổ chức")
        self.card_duplicates.set_data(
            f"{metrics['duplicate_files']:,}".replace(",", "."),
            f"Giải phóng ước tính: {format_size(metrics['duplicate_reclaimable_bytes'])}",
        )
        self.card_junk.set_data(
            format_size(metrics["junk_reclaimable_bytes"]),
            f"{metrics['junk_files']} mục rác Nhóm 1 & 2 (không tính trùng: {format_size(metrics['dedup_reclaimable_bytes'])})",
        )
        self.card_reclaimed.set_data(format_size(metrics["actual_reclaimed_bytes"]), "Tổng dung lượng đã dọn thành công")
        self.card_ai_done.set_data(f"{metrics['ai_processed_files']:,}".replace(",", "."), "Đã trích xuất nội dung & ngữ nghĩa")

        # Biểu đồ
        self.donut_chart.set_data(self.controller.repo.get_category_breakdown())
        self.drive_meters.set_drives(disk["drives"])
        self.treemap.set_root_node(self.controller.storage_analyzer.build_treemap())
        self.history_chart.set_snapshots(self.controller.storage_analyzer.get_storage_history())

        # Đề xuất thông minh thực tế (gỡ ngay widget cũ khỏi layout trước khi thêm mới để tránh chồng lặp)
        while self.sugg_container.count():
            it = self.sugg_container.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        suggestions = self.controller.storage_analyzer.generate_smart_suggestions()
        p = self._palette
        for s in suggestions:
            card = QFrame()
            card.setObjectName("SuggestionCard")
            card.setMinimumHeight(68)
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 11, 16, 11)
            row.setSpacing(13)

            icon_box = QLabel()
            icon_box.setFixedSize(34, 34)
            icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if p:
                sev_map = {
                    "warning": (p.warning, p.warning_soft, "alert"),
                    "danger": (p.danger, p.danger_soft, "cleanup"),
                    "success": (p.success, p.success_soft, "organize"),
                    "info": (p.info, p.info_soft, "duplicates"),
                }
                fg, bg, ic = sev_map.get(s.severity, (p.accent_primary, p.accent_soft, "organize"))
                icon_box.setStyleSheet(f"background-color: {bg}; border-radius: 10px;")
                icon_box.setPixmap(get_svg_pixmap(ic, fg, 17))
            row.addWidget(icon_box)

            col = QVBoxLayout()
            col.setSpacing(3)
            t = QLabel(s.title)
            t.setStyleSheet("font-weight: 600; font-size: 13.5px;")
            t.setWordWrap(True)
            d = QLabel(s.description)
            d.setObjectName("SecondaryLabel")
            d.setWordWrap(True)
            col.addWidget(t)
            col.addWidget(d)
            btn = QPushButton(s.action_label)
            btn.setObjectName("PrimaryButton" if s.severity == "success" else "PillButton")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, target=s.target_view: self.controller.navigate_requested.emit(target))
            row.addLayout(col, 1)
            row.addWidget(btn)
            self.sugg_container.addWidget(card)

        # Top 10 tệp lớn nhất
        self._top_files_cache = self.controller.repo.get_top_largest_files(limit=10)
        self.tbl_top_files.setRowCount(len(self._top_files_cache))
        for i, f in enumerate(self._top_files_cache):
            self.tbl_top_files.setItem(i, 0, QTableWidgetItem(f["name"]))
            self.tbl_top_files.setItem(i, 1, QTableWidgetItem(format_size(int(f["size_bytes"]))))
            self.tbl_top_files.setItem(i, 2, QTableWidgetItem(f["extension"] or f["category"]))

        # Top 10 thư mục lớn nhất (đệ quy)
        top_dirs = self.controller.storage_analyzer.get_recursive_folder_sizes(limit=10)
        self.tbl_top_folders.setRowCount(len(top_dirs))
        for i, d in enumerate(top_dirs):
            it0 = QTableWidgetItem(d["folder_name"])
            it0.setToolTip(d["folder_path"])
            self.tbl_top_folders.setItem(i, 0, it0)
            self.tbl_top_folders.setItem(i, 1, QTableWidgetItem(format_size(int(d["total_bytes"]))))
            self.tbl_top_folders.setItem(i, 2, QTableWidgetItem(str(d["file_count"])))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.lbl_hero_pet.setPixmap(create_pet_avatar_pixmap(68, mood=PetMood.HAPPY, is_dark=(p.name == "dark")))
        pill_css = (
            f"background-color: {p.accent_soft}; color: {p.accent_text}; "
            f"border: 1px solid {p.accent_primary}; border-radius: 10px; padding: 3px 10px; font-size: 11.5px; font-weight: 600;"
        )
        self.lbl_hero_ai_pill.setStyleSheet(pill_css)
        self.lbl_hero_gate_pill.setStyleSheet(
            f"background-color: {p.success_soft}; color: {p.success}; "
            f"border: 1px solid {p.success}; border-radius: 10px; padding: 3px 10px; font-size: 11.5px; font-weight: 600;"
        )
        self.btn_hero_patrol.setIcon(get_svg_icon("organize", "#FFFFFF", 15))
        self.btn_hero_inbox.setIcon(get_svg_icon("files", p.accent_primary, 15))
        self.btn_rescan.setIcon(get_svg_icon("refresh", p.text_primary, 15))
        self.btn_organize.setIcon(get_svg_icon("organize", "#FFFFFF", 15))
        self.empty_banner.apply_theme(p)
        for card, _ in self._kpi_cards:
            card.apply_theme(p)
        self.donut_chart.apply_theme(p)
        self.drive_meters.apply_theme(p)
        self.treemap.apply_theme(p)
        self.history_chart.apply_theme(p)
