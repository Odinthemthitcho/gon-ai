"""14. Cài đặt — Giao diện (Sáng/Tối/Windows/Mica), Thư mục, AI Local/Gemini DPAPI, Quy tắc đặt tên, Hiệu suất & Demo Mode."""

from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from gon_ai.ai.provider import CLOUD_PRESETS, GEMINI_MODELS
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon


class SettingsView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        lay = QVBoxLayout(body)
        lay.setContentsMargins(24, 20, 24, 28)
        lay.setSpacing(16)

        lbl = QLabel("Cài đặt hệ thống")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Cấu hình Cloud AI (Gemini / Groq / OpenRouter / DeepSeek / OpenAI), giao diện Windows 11, phạm vi thư mục an toàn và quy tắc đặt tên.")
        sub.setObjectName("PageSubtitle")
        sub.setWordWrap(True)
        lay.addWidget(lbl)
        lay.addWidget(sub)

        # ==================== 1. Cloud AI Thông minh (Không cần chạy local) ====================
        card_ai = self._section_card("Cloud AI Thông minh (Gemini 2.5 + Vision · Groq · OpenRouter · DeepSeek · OpenAI)")
        f_ai = QFormLayout()
        self.cmb_ai_prov = QComboBox()
        self.cmb_ai_prov.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_ai_prov.setMinimumContentsLength(26)
        self.cmb_ai_prov.addItem("Google Gemini API (Gemini 2.5 Flash/Pro + Vision ảnh)", "gemini")
        self.cmb_ai_prov.addItem("Groq Cloud (Siêu tốc ~0,2s · Free tier · Llama 3.3 70B)", "preset:groq")
        self.cmb_ai_prov.addItem("OpenRouter (Claude, GPT-4.1, Gemini 2.5, DeepSeek)", "preset:openrouter")
        self.cmb_ai_prov.addItem("DeepSeek API (deepseek-chat · Rất giỏi tiếng Việt)", "preset:deepseek")
        self.cmb_ai_prov.addItem("OpenAI (GPT-4.1 / GPT-4o)", "preset:openai")
        self.cmb_ai_prov.addItem("Tùy chỉnh OpenAI-Compatible URL", "preset:custom")
        self.cmb_ai_prov.addItem("Ngoại tuyến hoàn toàn (Offline NLP v2)", "offline")
        self.cmb_ai_prov.currentIndexChanged.connect(self._on_ai_provider_combo_changed)

        self.ed_cloud_url = QLineEdit()
        self.ed_cloud_url.setPlaceholderText("https://api.groq.com/openai/v1")

        self.cmb_cloud_model = QComboBox()
        self.cmb_cloud_model.setEditable(True)

        self.ed_cloud_key = QLineEdit()
        self.ed_cloud_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_cloud_key.setPlaceholderText("Dán API Key (mã hóa ngay bằng Windows DPAPI)")

        self.chk_cloud_consent = QCheckBox("Đồng ý gửi đoạn trích văn bản / ảnh nén (<=1024px) tới Cloud AI")
        self.chk_cloud_vision = QCheckBox("Bật Cloud Vision (AI nhìn ảnh Zalo, biên lai, chụp màn hình)")
        self.chk_ocr = QCheckBox("Bật OCR ngoại tuyến (RapidOCR) bổ sung cho ảnh && PDF scan")

        key_links_row = QHBoxLayout()
        key_links_row.setSpacing(8)
        btn_get_gem = QPushButton("Lấy Gemini Key miễn phí →")
        btn_get_gem.setObjectName("GhostButton")
        btn_get_gem.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://aistudio.google.com/apikey")))
        btn_get_groq = QPushButton("Lấy Groq Key miễn phí →")
        btn_get_groq.setObjectName("GhostButton")
        btn_get_groq.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://console.groq.com/keys")))
        btn_get_or = QPushButton("Mở OpenRouter →")
        btn_get_or.setObjectName("GhostButton")
        btn_get_or.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://openrouter.ai/keys")))
        key_links_row.addWidget(btn_get_gem)
        key_links_row.addWidget(btn_get_groq)
        key_links_row.addWidget(btn_get_or)
        key_links_row.addStretch()

        ai_act = QHBoxLayout()
        self.btn_save_ai = QPushButton(" Lưu && Kích hoạt Cloud AI")
        self.btn_save_ai.setObjectName("PrimaryButton")
        self.btn_save_ai.clicked.connect(self._save_ai)
        self.btn_probe_ai = QPushButton(" Kiểm tra kết nối thực tế")
        self.btn_probe_ai.clicked.connect(self._probe_ai)
        self.lbl_ai_diag = QLabel()
        self.lbl_ai_diag.setObjectName("SecondaryLabel")
        self.lbl_ai_diag.setWordWrap(True)
        ai_act.addWidget(self.btn_save_ai)
        ai_act.addWidget(self.btn_probe_ai)
        ai_act.addWidget(self.lbl_ai_diag, 1)

        self._lbl_url_row = QLabel("API Base URL:")
        f_ai.addRow("Nhà cung cấp AI:", self.cmb_ai_prov)
        f_ai.addRow(self._lbl_url_row, self.ed_cloud_url)
        f_ai.addRow("Mô hình AI:", self.cmb_cloud_model)
        f_ai.addRow("API Key (DPAPI):", self.ed_cloud_key)
        f_ai.addRow("", self.chk_cloud_consent)
        f_ai.addRow("", self.chk_cloud_vision)
        f_ai.addRow("", self.chk_ocr)
        card_ai.layout().addLayout(f_ai)
        card_ai.layout().addLayout(key_links_row)
        card_ai.layout().addLayout(ai_act)
        lay.addWidget(card_ai)

        # ==================== 2. Giao diện ====================
        card_ui = self._section_card("Giao diện & Hiển thị Windows 11")
        f_ui = QFormLayout()
        self.cmb_theme = QComboBox()
        self.cmb_theme.addItem("Tự động theo hệ thống Windows", "system")
        self.cmb_theme.addItem("Giao diện Sáng (Light Mode)", "light")
        self.cmb_theme.addItem("Giao diện Tối (Dark Mode)", "dark")
        self.cmb_theme.currentIndexChanged.connect(self._on_theme_changed)

        self.chk_mica = QCheckBox("Bật hiệu ứng chất liệu Mica trên Windows 11")
        self.chk_mica.toggled.connect(self._save_general)
        f_ui.addRow("Chế độ màu:", self.cmb_theme)
        f_ui.addRow("", self.chk_mica)
        card_ui.layout().addLayout(f_ui)
        lay.addWidget(card_ui)

        # ==================== 3. Thư mục quản lý & Loại trừ ====================
        card_dirs = self._section_card("Phạm vi thư mục được cấp quyền & Loại trừ")
        d_btns = QHBoxLayout()
        self.btn_add_root = QPushButton(" Thêm thư mục quản lý")
        self.btn_add_root.setObjectName("PrimaryButton")
        self.btn_add_root.clicked.connect(lambda: self.window().prompt_add_folder())
        self.btn_del_root = QPushButton(" Gỡ thư mục đang chọn")
        self.btn_del_root.clicked.connect(self._remove_selected_root)
        self.btn_add_exc = QPushButton(" Thêm thư mục loại trừ")
        self.btn_add_exc.clicked.connect(self._add_exclusion)
        d_btns.addWidget(self.btn_add_root)
        d_btns.addWidget(self.btn_del_root)
        d_btns.addWidget(self.btn_add_exc)
        d_btns.addStretch()
        card_dirs.layout().addLayout(d_btns)

        self.list_roots = QListWidget()
        self.list_roots.setMaximumHeight(120)
        lbl_roots_hint = QLabel("Thư mục đang quản lý (hệ thống tự bảo vệ Windows/Program Files/Cloud Sync/Git):")
        lbl_roots_hint.setWordWrap(True)
        card_dirs.layout().addWidget(lbl_roots_hint)
        card_dirs.layout().addWidget(self.list_roots)

        self.list_excl = QListWidget()
        self.list_excl.setMaximumHeight(85)
        card_dirs.layout().addWidget(QLabel("Thư mục loại trừ riêng:"))
        card_dirs.layout().addWidget(self.list_excl)
        lay.addWidget(card_dirs)

        # ==================== 4. Quy tắc đặt tên tệp ====================
        card_name = self._section_card("Quy tắc AI tự động đặt tên tệp")
        f_name = QFormLayout()
        self.ed_name_tpl = QLineEdit()
        self.ed_name_tpl.setPlaceholderText("{title} hoặc {project} - {title}")
        self.chk_keep_meaningful = QCheckBox("Giữ nguyên tên tệp đã rõ nghĩa (chỉ đổi tên vô nghĩa)")
        self.chk_date_prefix = QCheckBox("Thêm tiền tố ngày tháng (YYYY-MM-DD) trước tên tệp mới")
        btn_save_name = QPushButton("Lưu quy tắc đặt tên")
        btn_save_name.clicked.connect(self._save_naming)
        f_name.addRow("Mẫu đặt tên:", self.ed_name_tpl)
        f_name.addRow("", self.chk_keep_meaningful)
        f_name.addRow("", self.chk_date_prefix)
        f_name.addRow("", btn_save_name)
        card_name.layout().addLayout(f_name)
        lay.addWidget(card_name)

        # ==================== 5. Hiệu suất & Hệ thống Windows ====================
        card_perf = self._section_card("Hiệu suất, Tiết kiệm tài nguyên & System Tray")
        f_perf = QFormLayout()
        self.spn_workers = QSpinBox()
        self.spn_workers.setRange(1, 12)
        self.spn_cpu = QSpinBox()
        self.spn_cpu.setRange(30, 95)
        self.spn_cpu.setSuffix(" %")
        self.chk_power_save = QCheckBox("Chế độ tiết kiệm tài nguyên (giảm tải Disk IO khi chạy nền)")
        self.chk_low_bat = QCheckBox("Tự động tạm dừng tác vụ nặng khi laptop yếu pin (<= 20%)")
        self.chk_tray = QCheckBox("Thu gọn xuống Windows System Tray khi đóng cửa sổ")
        self.chk_startup = QCheckBox("Khởi động nền cùng Windows (HKCU — không cần quyền Administrator)")
        btn_save_perf = QPushButton("Lưu cài đặt hiệu suất")
        btn_save_perf.clicked.connect(self._save_perf)

        f_perf.addRow("Số luồng xử lý tối đa:", self.spn_workers)
        f_perf.addRow("Ngưỡng tạm dừng CPU:", self.spn_cpu)
        f_perf.addRow("", self.chk_power_save)
        f_perf.addRow("", self.chk_low_bat)
        f_perf.addRow("", self.chk_tray)
        f_perf.addRow("", self.chk_startup)
        f_perf.addRow("", btn_save_perf)
        card_perf.layout().addLayout(f_perf)
        lay.addWidget(card_perf)

        # ==================== 6. Chế độ Demo tách biệt ====================
        card_demo = self._section_card("Không gian thử nghiệm Demo tách biệt")
        demo_row = QHBoxLayout()
        demo_txt = QLabel(
            "Tạo một bộ dữ liệu thử nghiệm riêng biệt (Word, Excel, PowerPoint, PDF, LTspice, ảnh, trùng lặp, file rác, dự án Git) "
            "trong thư mục cục bộ của ứng dụng để kiểm thử toàn bộ tính năng mà TUYỆT ĐỐI KHÔNG chạm dữ liệu cá nhân thật."
        )
        demo_txt.setWordWrap(True)
        demo_txt.setObjectName("SecondaryLabel")
        self.btn_demo = QPushButton(" Tạo && Quét không gian Demo an toàn")
        self.btn_demo.clicked.connect(self.controller.activate_demo_workspace)
        demo_row.addWidget(demo_txt, 1)
        demo_row.addWidget(self.btn_demo)
        card_demo.layout().addLayout(demo_row)
        lay.addWidget(card_demo)

        lay.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)

    def _section_card(self, title: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 14, 18, 16)
        cl.setSpacing(10)
        t = QLabel(title)
        t.setObjectName("SectionTitle")
        t.setWordWrap(True)
        cl.addWidget(t)
        return card

    def refresh(self) -> None:
        s = self.controller.settings
        self.cmb_theme.blockSignals(True)
        idx = self.cmb_theme.findData(s.theme_mode)
        if idx >= 0:
            self.cmb_theme.setCurrentIndex(idx)
        self.cmb_theme.blockSignals(False)

        self.chk_mica.blockSignals(True)
        self.chk_mica.setChecked(s.use_mica_effect)
        self.chk_mica.blockSignals(False)

        # Roots & Exclusions
        self.list_roots.clear()
        for r in self.controller.repo.list_roots():
            tag = " [Demo]" if r.get("is_demo") else ""
            it = QListWidgetItem(f"{r['display_name']}{tag} — {r['path']}")
            it.setData(Qt.ItemDataRole.UserRole, int(r["id"]))
            self.list_roots.addItem(it)

        self.list_excl.clear()
        for ep in s.excluded_paths:
            self.list_excl.addItem(ep)

        # AI Cloud
        self.cmb_ai_prov.blockSignals(True)
        if s.ai.provider == "offline":
            target_val = "offline"
        elif s.ai.provider == "openai_compat" or (s.ai.provider == "auto" and s.ai.openai_compat_enabled and not s.ai.gemini_api_key_encrypted):
            target_val = f"preset:{s.ai.openai_compat_preset}"
        else:
            target_val = "gemini"
        p_idx = self.cmb_ai_prov.findData(target_val)
        if p_idx >= 0:
            self.cmb_ai_prov.setCurrentIndex(p_idx)
        self.cmb_ai_prov.blockSignals(False)
        self._populate_ai_fields_for_selection(load_from_settings=True)

        self.chk_cloud_vision.setChecked(s.ai.enable_cloud_vision)
        self.chk_ocr.setChecked(s.ai.enable_ocr)

        # Naming
        self.ed_name_tpl.setText(s.naming.template)
        self.chk_keep_meaningful.setChecked(s.naming.preserve_meaningful_names)
        self.chk_date_prefix.setChecked(s.naming.include_date_prefix)

        # Performance
        self.spn_workers.setValue(s.performance.max_scan_workers)
        self.spn_cpu.setValue(s.performance.max_cpu_percent)
        self.chk_power_save.setChecked(s.performance.power_saving_mode)
        self.chk_low_bat.setChecked(s.performance.pause_on_low_battery)
        self.chk_tray.setChecked(s.automation.minimize_to_tray)
        self.chk_startup.setChecked(s.automation.start_with_windows)

    def _on_theme_changed(self) -> None:
        mode = self.cmb_theme.currentData()
        if mode:
            self.controller.set_theme_mode(mode)

    def _save_general(self) -> None:
        self.controller.settings.use_mica_effect = self.chk_mica.isChecked()
        self.controller.settings_mgr.save()
        self.controller.theme_changed.emit(self.controller.palette)

    def _remove_selected_root(self) -> None:
        it = self.list_roots.currentItem()
        if not it:
            return
        rid = it.data(Qt.ItemDataRole.UserRole)
        self.controller.repo.remove_root(int(rid))
        self.controller.sync_permissions()
        self.controller.automation.restart()
        self.controller.data_changed.emit()
        self.refresh()
        self.controller.toast_requested.emit("Đã gỡ thư mục khỏi chỉ mục (tệp gốc trên đĩa giữ nguyên).", "info", None)

    def _add_exclusion(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Chọn thư mục cần loại trừ khỏi GỌN AI")
        if not path:
            return
        if path not in self.controller.settings.excluded_paths:
            self.controller.settings.excluded_paths.append(path)
            self.controller.settings_mgr.save()
            self.controller.sync_permissions()
            self.refresh()

    def _on_ai_provider_combo_changed(self) -> None:
        self._populate_ai_fields_for_selection(load_from_settings=False)

    def _populate_ai_fields_for_selection(self, *, load_from_settings: bool) -> None:
        ai = self.controller.settings.ai
        sel = self.cmb_ai_prov.currentData() or "gemini"
        self.cmb_cloud_model.clear()

        if sel == "offline":
            self._lbl_url_row.hide()
            self.ed_cloud_url.hide()
            self.cmb_cloud_model.setEnabled(False)
            self.ed_cloud_key.setEnabled(False)
            self.chk_cloud_consent.setEnabled(False)
            self.ed_cloud_key.setPlaceholderText("Chế độ ngoại tuyến — không cần API Key")
            return

        self.cmb_cloud_model.setEnabled(True)
        self.ed_cloud_key.setEnabled(True)
        self.chk_cloud_consent.setEnabled(True)

        if sel == "gemini":
            self._lbl_url_row.hide()
            self.ed_cloud_url.hide()
            for m in GEMINI_MODELS:
                self.cmb_cloud_model.addItem(m)
            cur_m = ai.gemini_model or "gemini-2.5-flash"
            self.cmb_cloud_model.setCurrentText(cur_m)
            self.chk_cloud_consent.setChecked(ai.gemini_consent_given)
            self.ed_cloud_key.setPlaceholderText(
                "Đã lưu Gemini Key mã hóa Windows DPAPI (để trống nếu giữ nguyên)"
                if ai.gemini_api_key_encrypted
                else "Dán Gemini API Key (AIza...) — mã hóa ngay bằng Windows DPAPI"
            )
            return

        # OpenAI-Compatible preset
        preset_key = sel.replace("preset:", "")
        meta = CLOUD_PRESETS.get(preset_key, CLOUD_PRESETS["custom"])
        self._lbl_url_row.show()
        self.ed_cloud_url.show()
        if load_from_settings and ai.openai_compat_preset == preset_key and ai.openai_compat_base_url:
            self.ed_cloud_url.setText(ai.openai_compat_base_url)
        else:
            self.ed_cloud_url.setText(meta["base_url"])

        for m in meta["models"]:
            self.cmb_cloud_model.addItem(m)
        if load_from_settings and ai.openai_compat_preset == preset_key and ai.openai_compat_model:
            self.cmb_cloud_model.setCurrentText(ai.openai_compat_model)
        else:
            self.cmb_cloud_model.setCurrentText(meta["models"][0])

        self.chk_cloud_consent.setChecked(ai.openai_compat_consent_given)
        self.ed_cloud_key.setPlaceholderText(
            f"Đã lưu {meta['short']} API Key mã hóa DPAPI (để trống nếu giữ nguyên)"
            if ai.openai_compat_api_key_encrypted
            else f"Dán {meta['short']} API Key — mã hóa ngay bằng Windows DPAPI"
        )

    def _save_ai(self) -> None:
        ai = self.controller.settings.ai
        sel = self.cmb_ai_prov.currentData() or "gemini"
        ai.enable_cloud_vision = self.chk_cloud_vision.isChecked()
        ai.enable_ocr = self.chk_ocr.isChecked()
        self.controller.ocr.enabled = ai.enable_ocr
        key_txt = self.ed_cloud_key.text().strip()

        if sel == "offline":
            ai.provider = "offline"
            self.controller.settings_mgr.save()
        elif sel == "gemini":
            ai.provider = "gemini"
            ai.gemini_enabled = True
            ai.openai_compat_enabled = False
            ai.gemini_model = self.cmb_cloud_model.currentText().strip() or "gemini-2.5-flash"
            # Nếu người dùng vừa dán API key mới mà quên tích đồng ý -> tự động giữ trạng thái tích checkbox nếu đã tích, nhắc nếu chưa
            if key_txt and not self.chk_cloud_consent.isChecked():
                self.chk_cloud_consent.setChecked(True)
            ai.gemini_consent_given = self.chk_cloud_consent.isChecked()
            if key_txt:
                self.controller.settings_mgr.set_gemini_api_key(key_txt)
                self.ed_cloud_key.clear()
            else:
                self.controller.settings_mgr.save()
        else:
            preset_key = sel.replace("preset:", "")
            ai.provider = "openai_compat"
            ai.openai_compat_enabled = True
            ai.gemini_enabled = False
            ai.openai_compat_preset = preset_key
            ai.openai_compat_base_url = self.ed_cloud_url.text().strip()
            ai.openai_compat_model = self.cmb_cloud_model.currentText().strip()
            if key_txt and not self.chk_cloud_consent.isChecked():
                self.chk_cloud_consent.setChecked(True)
            ai.openai_compat_consent_given = self.chk_cloud_consent.isChecked()
            if key_txt:
                self.controller.settings_mgr.set_openai_compat_api_key(key_txt)
                self.ed_cloud_key.clear()
            else:
                self.controller.settings_mgr.save()

        st = self.controller.ai_provider.probe_status(force=True)
        self.controller.ai_status_changed.emit(st)
        self._populate_ai_fields_for_selection(load_from_settings=True)
        self.lbl_ai_diag.setText(f"Đã lưu cấu hình: {st.label}" + (" (có Vision ảnh)" if st.vision_available else ""))
        self.controller.toast_requested.emit(f"Đã lưu Cloud AI ({st.label}) — khóa được mã hóa Windows DPAPI.", "success", None)

    def _probe_ai(self) -> None:
        if self.ed_cloud_key.text().strip():
            self._save_ai()
        self.btn_probe_ai.setEnabled(False)
        self.lbl_ai_diag.setText("Đang kiểm tra kết nối trực tiếp tới Cloud AI…")

        def _work():
            return self.controller.ai_provider.test_live_connection()

        def _done(res):
            self.btn_probe_ai.setEnabled(True)
            ok, msg = res
            self.lbl_ai_diag.setText(msg)
            st = self.controller.ai_provider.probe_status(force=True)
            self.controller.ai_status_changed.emit(st)
            self.controller.toast_requested.emit(msg, "success" if ok else "warning", None)

        def _err(msg: str):
            self.btn_probe_ai.setEnabled(True)
            self.lbl_ai_diag.setText(f"Lỗi kiểm tra kết nối: {msg}")

        self.controller.run_async(_work, on_done=_done, on_error=_err)

    def _save_naming(self) -> None:
        n = self.controller.settings.naming
        n.template = self.ed_name_tpl.text().strip() or "{title}"
        n.preserve_meaningful_names = self.chk_keep_meaningful.isChecked()
        n.include_date_prefix = self.chk_date_prefix.isChecked()
        self.controller.settings_mgr.save()
        self.controller.toast_requested.emit("Đã lưu quy tắc đặt tên tệp.", "success", None)

    def _save_perf(self) -> None:
        p = self.controller.settings.performance
        p.max_scan_workers = self.spn_workers.value()
        p.max_cpu_percent = self.spn_cpu.value()
        p.power_saving_mode = self.chk_power_save.isChecked()
        p.pause_on_low_battery = self.chk_low_bat.isChecked()
        self.controller.settings.automation.minimize_to_tray = self.chk_tray.isChecked()
        ok, msg = self.controller.settings_mgr.set_start_with_windows(self.chk_startup.isChecked())
        self.controller.settings_mgr.save()
        self.controller.toast_requested.emit(f"Đã lưu cài đặt hiệu suất. {msg if not ok else ''}".strip(), "success", None)

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_add_root.setIcon(get_svg_icon("plus", "#FFFFFF", 14))
        self.btn_probe_ai.setIcon(get_svg_icon("cpu", p.accent_primary, 14))
        self.btn_demo.setIcon(get_svg_icon("organize", p.accent_primary, 14))
