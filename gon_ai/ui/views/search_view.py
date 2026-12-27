"""5. Tìm kiếm thông minh — Tìm kiếm ngôn ngữ tự nhiên kết hợp ngữ nghĩa FAISS + toàn văn FTS5 tiếng Việt."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.ai.embeddings import SearchHit
from gon_ai.constants import CATEGORY_LABELS_VI, COLOR_TAGS, format_size
from gon_ai.ui.components.widgets import StateBanner
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import category_icon_name, get_svg_icon


class SearchView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._hits: list[SearchHit] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        lbl = QLabel("Tìm kiếm thông minh")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Tìm kiếm bằng tiếng Việt có dấu hoặc không dấu dựa trên nội dung tài liệu, OCR, chủ đề và vector ngữ nghĩa FAISS.")
        sub.setObjectName("PageSubtitle")
        lay.addWidget(lbl)
        lay.addWidget(sub)

        # Thanh tìm kiếm + Bộ lọc
        bar = QFrame()
        bar.setObjectName("Card")
        b_lay = QHBoxLayout(bar)
        b_lay.setContentsMargins(12, 10, 12, 10)
        b_lay.setSpacing(8)

        self.ed_query = QLineEdit()
        self.ed_query.setPlaceholderText("VD: mạch dao động Colpitts, đề thi toán rời rạc, thuyết trình AssetOne, lập trình Flutter…")
        self.ed_query.returnPressed.connect(self.run_search)

        self.cmb_cat = QComboBox()
        self.cmb_cat.addItem("Mọi loại", "all")
        for k, v in CATEGORY_LABELS_VI.items():
            self.cmb_cat.addItem(v, k)
        self.cmb_cat.currentIndexChanged.connect(self.run_search)

        self.cmb_tag = QComboBox()
        self.cmb_tag.addItem("Mọi thẻ màu", "all")
        for k, v, _ in COLOR_TAGS:
            if k != "none":
                self.cmb_tag.addItem(v, k)
        self.cmb_tag.currentIndexChanged.connect(self.run_search)

        self.btn_search = QPushButton(" Tìm kiếm")
        self.btn_search.setObjectName("PrimaryButton")
        self.btn_search.clicked.connect(self.run_search)

        b_lay.addWidget(self.ed_query, 3)
        b_lay.addWidget(self.cmb_cat)
        b_lay.addWidget(self.cmb_tag)
        b_lay.addWidget(self.btn_search)
        lay.addWidget(bar)

        self.lbl_count = QLabel("Nhập từ khóa hoặc câu mô tả để bắt đầu tìm kiếm ngữ nghĩa.")
        self.lbl_count.setObjectName("SecondaryLabel")
        lay.addWidget(self.lbl_count)

        self.empty_banner = StateBanner(
            "search",
            "Tìm kiếm tài liệu bằng ngôn ngữ tự nhiên",
            "Hệ thống tra cứu đồng thời tên tệp, nội dung Word/PDF/Excel/PPTX/LTspice, văn bản OCR và ngữ nghĩa tương đồng.",
        )
        lay.addWidget(self.empty_banner)

        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels(["Tệp", "Độ khớp", "Chủ đề & Lý do", "Trích đoạn nội dung", "Dung lượng", "Ngày sửa"])
        self.tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.tbl.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.tbl.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.horizontalHeader().setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.cellClicked.connect(self._on_clicked)
        self.tbl.cellDoubleClicked.connect(self._on_double_clicked)
        self.tbl.hide()
        lay.addWidget(self.tbl, 1)

    def search_with_query(self, query: str) -> None:
        self.ed_query.setText(query)
        self.run_search()

    def run_search(self) -> None:
        q = self.ed_query.text().strip()
        if not q:
            return
        cat = self.cmb_cat.currentData()
        tag = self.cmb_tag.currentData()

        def _work():
            return self.controller.search_engine.search(q, category=cat, color_tag=tag, limit=60)

        def _done(hits: list[SearchHit]):
            self._hits = hits
            self.lbl_count.setText(f"Tìm thấy {len(hits)} kết quả phù hợp cho \"{q}\".")
            if not hits:
                self.tbl.hide()
                self.empty_banner.set_state(
                    "search",
                    "Không có kết quả phù hợp",
                    f"Không tìm thấy tệp nào khớp với \"{q}\". Hãy thử từ khóa ngắn gọn hơn hoặc kiểm tra bộ lọc.",
                    "",
                    self._palette,
                )
                self.empty_banner.show()
                return
            self.empty_banner.hide()
            self.tbl.show()
            self.tbl.setRowCount(len(hits))
            accent = self._palette.accent_primary if self._palette else "#0F766E"
            for i, h in enumerate(hits):
                it_name = QTableWidgetItem(h.name)
                it_name.setIcon(get_svg_icon(category_icon_name(h.category), accent, 15))
                it_name.setToolTip(h.path)
                self.tbl.setItem(i, 0, it_name)
                self.tbl.setItem(i, 1, QTableWidgetItem(f"{h.score:.0f}%"))
                self.tbl.setItem(i, 2, QTableWidgetItem(f"{h.topic} · {h.match_reason}" if h.topic else h.match_reason))
                self.tbl.setItem(i, 3, QTableWidgetItem(h.snippet.replace("\n", " ")[:140]))
                self.tbl.setItem(i, 4, QTableWidgetItem(format_size(h.size_bytes)))
                dt = datetime.fromtimestamp(h.mtime_ns / 1e9).strftime("%d/%m/%Y") if h.mtime_ns else "—"
                self.tbl.setItem(i, 5, QTableWidgetItem(dt))

        self.controller.run_async(_work, on_done=_done)

    def _on_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._hits):
            self.controller.file_selected.emit(self._hits[row].file_id)

    def _on_double_clicked(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._hits):
            h = self._hits[row]
            self.controller.open_file_default(h.path, h.file_id)

    def refresh(self) -> None:
        if self.ed_query.text().strip():
            self.run_search()

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_search.setIcon(get_svg_icon("search", "#FFFFFF", 15))
        self.empty_banner.apply_theme(p)
