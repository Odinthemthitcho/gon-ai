"""11. Tự động hóa & Bộ nhớ AI — Theo dõi thời gian thực, 3 chế độ, bảo vệ CPU/Pin, báo cáo tuần & quản lý thói quen AI."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from gon_ai.core.automation import inspect_system_health
from gon_ai.core.learning import RULE_TYPE_LABELS_VI
from gon_ai.ui.design_system import ThemePalette
from gon_ai.ui.icons import get_svg_icon

_MODES = [
    ("manual", "1. Thủ công — Chỉ thực hiện khi bạn yêu cầu"),
    ("semi_auto", "2. Bán tự động (Mặc định) — AI phân tích & đề xuất, chờ bạn xác nhận"),
    ("auto", "3. Tự động — Tự phân loại tệp mới tin cậy cao (KHÔNG BAO GIỜ tự xóa)"),
]


class AutomationView(QWidget):
    def __init__(self, controller, parent=None) -> None:
        super().__init__(parent)
        self.controller = controller
        self._palette: ThemePalette | None = None
        self._rules_cache: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        t_col = QVBoxLayout()
        t_col.setSpacing(2)
        lbl = QLabel("Tự động hóa & Bộ nhớ AI")
        lbl.setObjectName("PageTitle")
        sub = QLabel("Theo dõi thư mục thời gian thực, chờ tải hoàn tất, tạm dừng khi máy bận/yếu pin và quản lý quy tắc AI đã học.")
        sub.setObjectName("PageSubtitle")
        t_col.addWidget(lbl)
        t_col.addWidget(sub)

        self.btn_toggle_watch = QPushButton(" Tạm dừng theo dõi")
        self.btn_toggle_watch.clicked.connect(self._toggle_pause)
        self.btn_weekly = QPushButton(" Tạo báo cáo tuần ngay")
        self.btn_weekly.setObjectName("PrimaryButton")
        self.btn_weekly.clicked.connect(self._run_weekly_report)

        hdr.addLayout(t_col, 1)
        hdr.addWidget(self.btn_toggle_watch)
        hdr.addWidget(self.btn_weekly)
        lay.addLayout(hdr)

        # Thanh sức khỏe hệ thống (CPU / RAM / Pin)
        health_card = QFrame()
        health_card.setObjectName("Card")
        h_lay = QHBoxLayout(health_card)
        h_lay.setContentsMargins(14, 10, 14, 10)
        self.lbl_health = QLabel()
        self.lbl_watch_state = QLabel()
        self.lbl_watch_state.setStyleSheet("font-weight: 600;")
        h_lay.addWidget(self.lbl_watch_state)
        h_lay.addStretch()
        h_lay.addWidget(self.lbl_health)
        lay.addWidget(health_card)

        self.tabs = QTabWidget()

        # ---------- TAB 1: Chế độ Bé Gọn Tự chủ & Theo dõi thời gian thực ----------
        tab_auto = QWidget()
        ta_lay = QVBoxLayout(tab_auto)
        ta_lay.setContentsMargins(14, 14, 14, 14)
        ta_lay.setSpacing(10)

        # Thẻ điều khiển Chế độ Thú cưng Tự chủ (Bé Gọn — Hands-Free)
        pet_card = QFrame()
        pet_card.setObjectName("SubtleCard")
        pc_lay = QVBoxLayout(pet_card)
        pc_lay.setContentsMargins(12, 10, 12, 10)
        pc_lay.setSpacing(8)

        pc_t = QLabel("Cổng Lọc Tức Thì & Thú cưng Tự chủ (Bé Gọn — Đón mọi tệp ngay khi tải)")
        pc_t.setStyleSheet("font-weight: 700;")
        pc_lay.addWidget(pc_t)

        self.lbl_gate_info = QLabel("Đang kiểm tra các cổng lọc thời gian thực…")
        self.lbl_gate_info.setObjectName("SecondaryLabel")
        self.lbl_gate_info.setWordWrap(True)
        pc_lay.addWidget(self.lbl_gate_info)

        pc_btns = QHBoxLayout()
        pc_btns.setSpacing(8)
        self.btn_adopt_dirs = QPushButton(" Gác cổng Downloads && Tài liệu")
        self.btn_adopt_dirs.setObjectName("PrimaryButton")
        self.btn_adopt_dirs.clicked.connect(self.controller.adopt_safe_personal_folders)
        self.btn_open_inbox = QPushButton(" Mở Hộp đến Bé Gọn")
        self.btn_open_inbox.clicked.connect(self.controller.open_pet_inbox_folder)
        self.btn_patrol_now = QPushButton(" Dọn gọn ngay")
        self.btn_patrol_now.clicked.connect(self.controller.pet_engine.trigger_patrol_now)
        pc_btns.addWidget(self.btn_adopt_dirs)
        pc_btns.addWidget(self.btn_open_inbox)
        pc_btns.addWidget(self.btn_patrol_now)
        pc_btns.addStretch()
        pc_btns.addWidget(QLabel("Chu kỳ:"))
        self.spn_patrol = QSpinBox()
        self.spn_patrol.setRange(2, 120)
        self.spn_patrol.setSuffix(" phút")
        pc_btns.addWidget(self.spn_patrol)
        pc_lay.addLayout(pc_btns)

        pc_grid = QGridLayout()
        pc_grid.setHorizontalSpacing(18)
        pc_grid.setVerticalSpacing(6)
        self.chk_pet_gate = QCheckBox("Cổng lọc tức thì (đón && lọc ngay khi vừa tải xuống)")
        self.chk_pet_block_dup = QCheckBox("Chặn && đưa bản tải trùng SHA-256 vào Thùng rác ngay")
        self.chk_pet_auto = QCheckBox("Bật Tự chủ 100% (tự làm hết, bạn không cần bấm)")
        self.chk_pet_float = QCheckBox("Hiện linh thú Bé Gọn nổi trên Desktop")
        self.chk_pet_org = QCheckBox("Tự sắp xếp && đặt tên tệp mới")
        self.chk_pet_junk = QCheckBox("Tự dọn rác Nhóm 1 vào Thùng rác Windows")
        self.chk_pet_dup = QCheckBox("Tự dọn bản trùng SHA-256 cũ khi đi tuần")
        pc_grid.addWidget(self.chk_pet_gate, 0, 0)
        pc_grid.addWidget(self.chk_pet_block_dup, 0, 1)
        pc_grid.addWidget(self.chk_pet_auto, 1, 0)
        pc_grid.addWidget(self.chk_pet_float, 1, 1)
        pc_grid.addWidget(self.chk_pet_org, 2, 0)
        pc_grid.addWidget(self.chk_pet_junk, 2, 1)
        pc_grid.addWidget(self.chk_pet_dup, 3, 0, 1, 2)
        pc_lay.addLayout(pc_grid)

        for chk in (
            self.chk_pet_gate,
            self.chk_pet_block_dup,
            self.chk_pet_auto,
            self.chk_pet_float,
            self.chk_pet_org,
            self.chk_pet_junk,
            self.chk_pet_dup,
        ):
            chk.toggled.connect(self._on_pet_settings_changed)
        self.spn_patrol.valueChanged.connect(self._on_pet_settings_changed)

        ta_lay.addWidget(pet_card)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Chế độ mặc định:"))
        self.cmb_mode = QComboBox()
        for k, label in _MODES:
            self.cmb_mode.addItem(label, k)
        self.cmb_mode.currentIndexChanged.connect(self._on_default_mode_changed)
        mode_row.addWidget(self.cmb_mode, 1)
        ta_lay.addLayout(mode_row)

        ta_lay.addWidget(QLabel("Thư mục đang theo dõi (Watchdog):"))
        self.tbl_roots = QTableWidget(0, 4)
        self.tbl_roots.verticalHeader().setVisible(False)
        self.tbl_roots.setHorizontalHeaderLabels(["Thư mục", "Đường dẫn", "Chế độ áp dụng", "Theo dõi"])
        self.tbl_roots.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_roots.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_roots.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_roots.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_roots.setMaximumHeight(165)
        ta_lay.addWidget(self.tbl_roots)

        ta_lay.addWidget(QLabel("Nhật ký sự kiện tự động hóa gần đây:"))
        self.tbl_events = QTableWidget(0, 4)
        self.tbl_events.setHorizontalHeaderLabels(["Thời gian", "Sự kiện", "Chi tiết", "Trạng thái"])
        self.tbl_events.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_events.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_events.setAlternatingRowColors(True)
        ta_lay.addWidget(self.tbl_events, 1)
        self.tabs.addTab(tab_auto, "Theo dõi && Lịch trình")

        # ---------- TAB 2: Quản lý Bộ nhớ AI (HabitLearner) ----------
        tab_mem = QWidget()
        tm_lay = QVBoxLayout(tab_mem)
        tm_lay.setContentsMargins(14, 14, 14, 14)
        tm_lay.setSpacing(10)

        mem_bar = QHBoxLayout()
        mem_desc = QLabel("Xem, thêm, chỉnh sửa, xóa hoặc đặt lại các quy tắc AI đã học từ thói quen & phản hồi của bạn.")
        mem_desc.setObjectName("SecondaryLabel")
        btn_add_rule = QPushButton(" Thêm quy tắc")
        btn_add_rule.setObjectName("PrimaryButton")
        btn_add_rule.clicked.connect(self._add_rule_dialog)
        btn_edit_rule = QPushButton(" Sửa quy tắc")
        btn_edit_rule.clicked.connect(self._edit_selected_rule)
        btn_del_rule = QPushButton(" Xóa")
        btn_del_rule.clicked.connect(self._delete_selected_rule)
        btn_reset = QPushButton(" Đặt lại bộ nhớ AI")
        btn_reset.setObjectName("DangerButton")
        btn_reset.clicked.connect(self._reset_memory)

        mem_bar.addWidget(mem_desc, 1)
        mem_bar.addWidget(btn_add_rule)
        mem_bar.addWidget(btn_edit_rule)
        mem_bar.addWidget(btn_del_rule)
        mem_bar.addWidget(btn_reset)
        tm_lay.addLayout(mem_bar)

        self.tbl_rules = QTableWidget(0, 6)
        self.tbl_rules.setHorizontalHeaderLabels(["Loại quy tắc", "Từ khóa / Mẫu", "Đích / Giá trị", "Số lần khớp", "Trạng thái", "Cập nhật"])
        self.tbl_rules.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_rules.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tbl_rules.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_rules.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_rules.setAlternatingRowColors(True)
        tm_lay.addWidget(self.tbl_rules, 1)
        self.tabs.addTab(tab_mem, "Quản lý Bộ nhớ AI (Tự học)")

        lay.addWidget(self.tabs, 1)

    def _on_pet_settings_changed(self) -> None:
        pet = self.controller.settings.pet
        was_float = pet.show_floating_pet
        was_enabled = pet.enabled
        was_gate = pet.instant_gatekeeper_enabled
        pet.instant_gatekeeper_enabled = self.chk_pet_gate.isChecked()
        pet.auto_block_duplicate_on_arrival = self.chk_pet_block_dup.isChecked()
        pet.enabled = self.chk_pet_auto.isChecked()
        pet.show_floating_pet = self.chk_pet_float.isChecked()
        pet.auto_organize_files = self.chk_pet_org.isChecked()
        pet.auto_clean_tier1_junk_to_bin = self.chk_pet_junk.isChecked()
        pet.auto_dedup_exact_to_bin = self.chk_pet_dup.isChecked()
        pet.patrol_interval_minutes = self.spn_patrol.value()
        self.controller.settings_mgr.save()
        if pet.instant_gatekeeper_enabled != was_gate:
            self.controller.set_gatekeeper_enabled(pet.instant_gatekeeper_enabled)
        if pet.show_floating_pet != was_float:
            self.controller.set_floating_pet_visible(pet.show_floating_pet)
        if pet.enabled != was_enabled:
            self.controller.set_pet_autopilot_enabled(pet.enabled)

    def _on_default_mode_changed(self) -> None:
        mode = self.cmb_mode.currentData()
        if mode:
            self.controller.settings.automation.default_mode = mode
            self.controller.settings_mgr.save()
            for r in self.controller.repo.list_roots():
                self.controller.repo.update_root_mode(int(r["id"]), mode)
            self.refresh()

    def _toggle_pause(self) -> None:
        paused = not self.controller.automation.is_paused
        self.controller.automation.set_paused(paused)
        self.refresh()

    def _run_weekly_report(self) -> None:
        report = self.controller.automation.generate_weekly_summary_report()
        self.refresh()
        self.controller.notifications_changed.emit()
        self.controller.toast_requested.emit(report["summary_text"], "info", None)

    def _add_rule_dialog(self) -> None:
        key, ok1 = QInputDialog.getText(self, "Thêm quy tắc học thói quen", "Từ khóa / Chủ đề / Tên dự án (VD: Toán rời rạc):")
        if not ok1 or not key.strip():
            return
        val, ok2 = QInputDialog.getText(self, "Thư mục đích ưu tiên", "Đường dẫn tương đối (VD: Học tập\\Toán rời rạc):")
        if not ok2 or not val.strip():
            return
        self.controller.habit_learner.add_or_update_rule("folder_preference", key.strip(), val.strip(), source="user")
        self.refresh()
        self.controller.toast_requested.emit("Đã lưu quy tắc mới vào Bộ nhớ AI.", "success", None)

    def _edit_selected_rule(self) -> None:
        row = self.tbl_rules.currentRow()
        if not (0 <= row < len(self._rules_cache)):
            return
        r = self._rules_cache[row]
        new_val, ok = QInputDialog.getText(
            self,
            "Chỉnh sửa quy tắc Bộ nhớ AI",
            f"Giá trị đích cho '{r['pattern_key']}':",
            text=r["target_value"],
        )
        if ok and new_val.strip():
            self.controller.habit_learner.update_rule(
                int(r["id"]),
                pattern_key=r["pattern_key"],
                target_value=new_val.strip(),
                enabled=bool(r["enabled"]),
            )
            self.refresh()

    def _delete_selected_rule(self) -> None:
        row = self.tbl_rules.currentRow()
        if not (0 <= row < len(self._rules_cache)):
            return
        self.controller.habit_learner.delete_rule(int(self._rules_cache[row]["id"]))
        self.refresh()

    def _reset_memory(self) -> None:
        ans = QMessageBox.question(
            self,
            "Đặt lại Bộ nhớ AI",
            "Xóa toàn bộ quy tắc đã học từ thói quen của bạn? (Không ảnh hưởng tệp trên ổ đĩa)",
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.controller.habit_learner.reset_all_rules()
            self.refresh()
            self.controller.toast_requested.emit("Đã đặt lại toàn bộ Bộ nhớ AI.", "info", None)

    def refresh(self) -> None:
        # Trạng thái hệ thống
        health = inspect_system_health(self.controller.settings.performance)
        bat_txt = f"{health.battery_percent}% ({'Dùng pin' if health.on_battery else 'Cắm sạc'})" if health.battery_percent is not None else "Nguồn điện trực tiếp"
        self.lbl_health.setText(f"CPU: {health.cpu_percent:.0f}%  ·  RAM: {health.ram_percent:.0f}%  ·  Pin: {bat_txt}")

        paused = self.controller.automation.is_paused
        running = self.controller.automation.is_running
        if paused:
            self.lbl_watch_state.setText("Trạng thái theo dõi: Đang tạm dừng")
            self.btn_toggle_watch.setText(" Tiếp tục theo dõi")
        elif running:
            self.lbl_watch_state.setText("Trạng thái theo dõi: Đang hoạt động nền (Watchdog)")
            self.btn_toggle_watch.setText(" Tạm dừng theo dõi")
        else:
            self.lbl_watch_state.setText("Trạng thái theo dõi: Chờ thêm thư mục")
            self.btn_toggle_watch.setText(" Tạm dừng theo dõi")

        # Đồng bộ hộp điều khiển Bé Gọn Tự chủ & Cổng lọc tức thì
        pet = self.controller.settings.pet
        gates = self.controller.gatekeeper.watched_gates
        if gates:
            self.lbl_gate_info.setText(
                f"Đang gác cổng thời gian thực ({len(gates)} cổng): {', '.join(gates)}  ·  "
                "Chuột phải bất kỳ tệp nào trong Windows → Send to → 'Bé Gọn lọc ngay'."
            )
        else:
            self.lbl_gate_info.setText("Cổng lọc tức thì đang chờ thư mục — nhấn 'Gác cổng Downloads & Tài liệu' để bật.")

        for w, val in (
            (self.chk_pet_gate, pet.instant_gatekeeper_enabled),
            (self.chk_pet_block_dup, pet.auto_block_duplicate_on_arrival),
            (self.chk_pet_auto, pet.enabled),
            (self.chk_pet_float, pet.show_floating_pet),
            (self.chk_pet_org, pet.auto_organize_files),
            (self.chk_pet_junk, pet.auto_clean_tier1_junk_to_bin),
            (self.chk_pet_dup, pet.auto_dedup_exact_to_bin),
        ):
            w.blockSignals(True)
            w.setChecked(val)
            w.blockSignals(False)
        self.spn_patrol.blockSignals(True)
        self.spn_patrol.setValue(pet.patrol_interval_minutes)
        self.spn_patrol.blockSignals(False)

        # Chế độ mặc định
        self.cmb_mode.blockSignals(True)
        idx = self.cmb_mode.findData(self.controller.settings.automation.default_mode)
        if idx >= 0:
            self.cmb_mode.setCurrentIndex(idx)
        self.cmb_mode.blockSignals(False)

        # Bảng thư mục đang theo dõi
        roots = self.controller.repo.list_roots()
        self.tbl_roots.setRowCount(len(roots))
        mode_labels = {"manual": "Thủ công", "semi_auto": "Bán tự động", "auto": "Tự động"}
        for i, r in enumerate(roots):
            self.tbl_roots.setItem(i, 0, QTableWidgetItem(r["display_name"]))
            self.tbl_roots.setItem(i, 1, QTableWidgetItem(r["path"]))
            self.tbl_roots.setItem(i, 2, QTableWidgetItem(mode_labels.get(r["automation_mode"], r["automation_mode"])))
            self.tbl_roots.setItem(i, 3, QTableWidgetItem("Đang bật" if r["watch_enabled"] else "Tắt"))

        # Nhật ký sự kiện
        events = self.controller.automation.list_events(limit=60)
        self.tbl_events.setRowCount(len(events))
        for i, ev in enumerate(events):
            self.tbl_events.setItem(i, 0, QTableWidgetItem(str(ev["created_at"])))
            self.tbl_events.setItem(i, 1, QTableWidgetItem(str(ev["event_type"])))
            self.tbl_events.setItem(i, 2, QTableWidgetItem(str(ev["detail"])))
            self.tbl_events.setItem(i, 3, QTableWidgetItem(str(ev["status"])))

        # Bộ nhớ AI (HabitLearner)
        self._rules_cache = self.controller.habit_learner.list_rules()
        self.tbl_rules.setRowCount(len(self._rules_cache))
        for i, r in enumerate(self._rules_cache):
            self.tbl_rules.setItem(i, 0, QTableWidgetItem(RULE_TYPE_LABELS_VI.get(r["rule_type"], r["rule_type"])))
            self.tbl_rules.setItem(i, 1, QTableWidgetItem(r["pattern_key"]))
            self.tbl_rules.setItem(i, 2, QTableWidgetItem(r["target_value"]))
            self.tbl_rules.setItem(i, 3, QTableWidgetItem(str(r["hit_count"])))
            self.tbl_rules.setItem(i, 4, QTableWidgetItem("Đang áp dụng" if r["enabled"] else "Đã tắt"))
            self.tbl_rules.setItem(i, 5, QTableWidgetItem(str(r["updated_at"])))

    def apply_theme(self, p: ThemePalette) -> None:
        self._palette = p
        self.btn_toggle_watch.setIcon(get_svg_icon("pause", p.text_primary, 14))
        self.btn_weekly.setIcon(get_svg_icon("automation", "#FFFFFF", 14))
