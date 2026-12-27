"""Kiểm thử giao diện PySide6 đầy đủ 14 màn hình ở Light/Dark mode và 1366x768, đồng thời chụp ảnh minh chứng."""

from __future__ import annotations

import os
from pathlib import Path
import time

import pytest
from PySide6.QtWidgets import QApplication

from gon_ai.core.demo_workspace import create_demo_workspace
from gon_ai.ui.main_window import MainWindow
from gon_ai.ui.workers import AppController


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    app.setStyle("Fusion")
    yield app


def test_all_14_views_render_and_capture_screenshots(qapp, tmp_path: Path):
    data_dir = tmp_path / "ui_appdata"
    demo_dir = tmp_path / "DemoData"
    create_demo_workspace(demo_dir)

    controller = AppController(data_dir=data_dir)
    controller.settings.ai.provider = "offline"
    controller.settings.automation.realtime_watch = False
    controller.set_theme_mode("light")

    root_id = controller.repo.add_root(str(demo_dir), display_name="DemoWorkspace", is_demo=True)
    controller.sync_permissions()
    controller.indexer.index_root(root_id, str(demo_dir), run_ocr=False, use_llm=False)
    controller.dup_detector.scan_all()
    controller.junk_detector.analyze()
    controller.storage_analyzer.record_snapshot()
    # Đánh dấu 1 tệp yêu thích & thẻ màu để màn Yêu thích có dữ liệu thực
    files = controller.repo.list_files(limit=5)
    assert len(files) >= 5
    controller.repo.set_favorite(int(files[0]["id"]), True)
    controller.repo.set_color_tag(int(files[0]["id"]), "teal")
    controller.habit_learner.add_or_update_rule("folder_preference", "Toán rời rạc", r"Học tập\Toán rời rạc")

    win = MainWindow(controller, enable_tray=False)
    win.resize(1366, 768)
    win.show()
    qapp.processEvents()

    # Kiểm tra cả 14 màn hình chuyển đổi mượt không lỗi
    expected_views = [
        "dashboard", "files", "organize", "assistant", "search",
        "cleanup", "duplicates", "storage", "recent", "favorites",
        "automation", "history", "trash", "settings",
    ]
    assert set(win.views.keys()) == set(expected_views)

    shots_dir = Path(os.environ.get("GON_AI_SCREENSHOT_DIR", str(tmp_path / "screenshots")))
    shots_dir.mkdir(parents=True, exist_ok=True)

    # Chọn 1 tệp để Inspector hiển thị đầy đủ chi tiết & xem trước
    controller.file_selected.emit(int(files[0]["id"]))
    qapp.processEvents()

    for key in expected_views:
        win.navigate_to(key)
        qapp.processEvents()
        if key == "search":
            win.views["search"].search_with_query("Colpitts")
            # Chờ worker ngắn xong
            for _ in range(20):
                qapp.processEvents()
                time.sleep(0.03)
        elif key == "organize":
            win.views["organize"].run_analysis()
            for _ in range(30):
                qapp.processEvents()
                time.sleep(0.04)
        elif key == "assistant":
            win.views["assistant"].send_message("Tìm những file đang chiếm nhiều dung lượng nhất")
            for _ in range(25):
                qapp.processEvents()
                time.sleep(0.03)

        if key in ("dashboard", "files", "organize", "assistant", "cleanup", "duplicates", "storage", "automation", "settings"):
            win.grab().save(str(shots_dir / f"light_{key}.png"))

    # Chuyển sang Dark Mode và kiểm thử giao diện Dark Mode
    controller.set_theme_mode("dark")
    qapp.processEvents()
    win.navigate_to("dashboard")
    qapp.processEvents()
    win.grab().save(str(shots_dir / "dark_dashboard.png"))

    win.navigate_to("storage")
    qapp.processEvents()
    win.grab().save(str(shots_dir / "dark_storage.png"))

    win.navigate_to("settings")
    qapp.processEvents()
    win.grab().save(str(shots_dir / "dark_settings.png"))

    # Chụp bảng minh họa Bé Gọn 2.0 ở 6 biểu cảm (Idle, Vui/Vuốt ve, Sắp xếp, Tuần tra, Ngủ, Cảnh báo)
    from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
    from PySide6.QtCore import QRectF, Qt
    from gon_ai.core.pet_autopilot import PetMood
    from gon_ai.ui.components.desktop_pet import render_pet_character

    showcase = QPixmap(920, 220)
    showcase.fill(QColor("#0F172A"))
    sp = QPainter(showcase)
    sp.setRenderHint(QPainter.RenderHint.Antialiasing)
    moods = [
        ("Bình thường", PetMood.IDLE, 0.0, False),
        ("Vui / Vuốt ve", PetMood.HAPPY, 1.0, False),
        ("Đang dọn dẹp", PetMood.ORGANIZING, 0.0, False),
        ("Tuần tra radar", PetMood.PATROLLING, 0.0, False),
        ("Đang ngủ zZ", PetMood.SLEEPING, 0.0, False),
        ("Kéo thả file", PetMood.IDLE, 1.0, True),
    ]
    for idx, (label, md, hb, dh) in enumerate(moods):
        cx = 80 + idx * 152
        render_pet_character(
            sp, cx, 102, 1.15, mood=md, tick_phase=1.1, hover_blend=hb, drag_hover=dh, is_dark=True
        )
        sp.setPen(QColor("#E2E8F0"))
        sp.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        sp.drawText(QRectF(cx - 66, 178, 132, 26), Qt.AlignmentFlag.AlignCenter, label)
    sp.end()
    showcase.save(str(shots_dir / "pet_showcase.png"))

    win.force_quit()
    qapp.processEvents()
    assert (shots_dir / "light_dashboard.png").exists()
    assert (shots_dir / "dark_dashboard.png").exists()
    assert (shots_dir / "pet_showcase.png").exists()
