"""Kiểm thử chế độ Thú cưng Tự chủ (Bé Gọn — Hands-Free Autopilot) và giao diện Desktop Pet."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest
from PySide6.QtCore import QRectF
from PySide6.QtWidgets import QApplication

from gon_ai.config.settings import AIConfig, PerformanceConfig, PetAutopilotConfig
from gon_ai.core.automation import SystemPowerHealth
from gon_ai.core.pet_autopilot import PetAutopilotEngine, PetMood, PetStatusUpdate
from gon_ai.ui.components.desktop_pet import GonDesktopPetWidget
from gon_ai.ui.design_system import DARK_PALETTE, LIGHT_PALETTE


def test_pet_autopilot_full_hands_free_cycle_and_undo(isolated_env):
    ws: Path = isolated_env["workspace"]
    moods_seen: list[PetMood] = []

    pet = PetAutopilotEngine(
        db=isolated_env["db"],
        repo=isolated_env["repo"],
        permissions=isolated_env["perms"],
        indexer=isolated_env["indexer"],
        organizer=isolated_env["organizer"],
        dup_detector=isolated_env["dup"],
        junk_detector=isolated_env["junk"],
        storage_analyzer=isolated_env["storage"],
        txn_manager=isolated_env["txn_mgr"],
        pet_cfg=PetAutopilotConfig(
            enabled=True,
            auto_organize_files=True,
            auto_rename_generic=True,
            auto_clean_tier1_junk_to_bin=True,
            auto_dedup_exact_to_bin=False,
            autopilot_confidence=0.65,
        ),
        perf_cfg=PerformanceConfig(pause_when_system_busy=False),
        ai_cfg=AIConfig(provider="offline", enable_ocr=False),
        on_status=lambda upd: moods_seen.append(upd.mood),
    )

    summary = pet.run_patrol_cycle(ignore_health_guard=True)

    # Bé Gọn phải tự quét, tự sắp xếp/đặt tên, và tự dọn rác Nhóm 1 vào Recycle Bin!
    assert summary.scanned_files >= 15
    assert summary.organized_files >= 5
    assert summary.cleaned_junk_items >= 2
    assert PetMood.PATROLLING in moods_seen
    assert PetMood.ORGANIZING in moods_seen
    assert PetMood.HAPPY in moods_seen

    # Kiểm chứng bảo vệ: dự án Git AssetOne_Mobile phải còn nguyên vẹn tuyệt đối!
    assert (ws / "AssetOne_Mobile" / "lib" / "main.dart").exists()
    assert (ws / "AssetOne_Mobile" / "pubspec.yaml").exists()

    # Tệp rác Nhóm 1 đã được chuyển vào Recycle Bin
    assert not (ws / "Downloads_Cu" / "tai_xuong_dang_do.crdownload").exists()
    assert not (ws / "Downloads_Cu" / "empty_notes.txt").exists()

    # Hoàn tác 1 chạm cho lô Bé Gọn vừa sắp xếp!
    assert summary.last_undo_txn_id is not None
    undo_res = isolated_env["txn_mgr"].undo_transaction(summary.last_undo_txn_id)
    assert undo_res.succeeded == summary.organized_files
    assert (ws / "Document (12).docx").exists()


def test_pet_sleeps_when_low_battery_or_busy(isolated_env):
    moods: list[PetMood] = []
    pet = PetAutopilotEngine(
        db=isolated_env["db"],
        repo=isolated_env["repo"],
        permissions=isolated_env["perms"],
        indexer=isolated_env["indexer"],
        organizer=isolated_env["organizer"],
        dup_detector=isolated_env["dup"],
        junk_detector=isolated_env["junk"],
        storage_analyzer=isolated_env["storage"],
        txn_manager=isolated_env["txn_mgr"],
        pet_cfg=PetAutopilotConfig(enabled=True),
        perf_cfg=PerformanceConfig(pause_on_low_battery=True, low_battery_threshold=20),
        ai_cfg=AIConfig(provider="offline"),
        on_status=lambda upd: moods.append(upd.mood),
    )

    low_bat = SystemPowerHealth(
        on_battery=True,
        battery_percent=12,
        should_pause_heavy=True,
        pause_reason="Pin yếu (12%)",
    )
    with patch("gon_ai.core.pet_autopilot.inspect_system_health", return_value=low_bat):
        res = pet.run_patrol_cycle(ignore_health_guard=False)

    assert res.slept_reason != ""
    assert moods[-1] == PetMood.SLEEPING


def test_desktop_pet_widget_renders_moods_and_bubble(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")

    pet = GonDesktopPetWidget(pet_name="Bé Gọn")
    pet.apply_theme(LIGHT_PALETTE)
    pet.place_on_screen(200, 200)
    pet.show()
    app.processEvents()

    shots_dir = Path(os.environ.get("GON_AI_SCREENSHOT_DIR", str(tmp_path)))
    shots_dir.mkdir(parents=True, exist_ok=True)

    for mood, msg in [
        (PetMood.HAPPY, "Bé Gọn vừa tự sắp xếp 6 tệp và dọn 15 MB rác vào Thùng rác rồi nè!"),
        (PetMood.ORGANIZING, "Bé Gọn đang đọc nội dung và sắp xếp tệp gọn gàng…"),
        (PetMood.SLEEPING, "Khò khò… máy đang bận/pin yếu, Bé Gọn ngủ nghỉ chút nhé."),
    ]:
        pet.apply_status(PetStatusUpdate(mood=mood, message=msg, undo_txn_id=1), show_bubble=True)
        app.processEvents()
        pet.grab().save(str(shots_dir / f"pet_{mood.value}.png"))
        if mood == PetMood.HAPPY:
            pet.bubble.grab().save(str(shots_dir / "pet_bubble.png"))

    pet.apply_theme(DARK_PALETTE)
    app.processEvents()
    pet.close()
    assert (shots_dir / "pet_happy.png").exists()
    assert (shots_dir / "pet_bubble.png").exists()


def test_instant_gatekeeper_browser_download_and_duplicate_block(isolated_env):
    """Mô phỏng luồng tải thực tế từ Chrome/Edge: .crdownload -> đổi tên -> Bé Gọn lọc tức thì & chặn bản tải trùng."""
    import time
    from docx import Document
    from gon_ai.core.gatekeeper import GateInterceptResult, InstantGatekeeper

    ws: Path = isolated_env["workspace"]
    gate_dir = isolated_env["tmp"] / "LiveDownloadsGate"
    gate_dir.mkdir()
    gate_root_id = isolated_env["repo"].add_root(str(gate_dir), display_name="DownloadsGate")
    isolated_env["perms"].set_allowed_roots([str(ws), str(gate_dir)])

    intercepted: list[GateInterceptResult] = []
    statuses: list[PetStatusUpdate] = []

    gate = InstantGatekeeper(
        db=isolated_env["db"],
        repo=isolated_env["repo"],
        permissions=isolated_env["perms"],
        indexer=isolated_env["indexer"],
        organizer=isolated_env["organizer"],
        txn_manager=isolated_env["txn_mgr"],
        pet_cfg=PetAutopilotConfig(
            enabled=True,
            instant_gatekeeper_enabled=True,
            auto_block_duplicate_on_arrival=True,
            auto_organize_files=True,
            auto_rename_generic=True,
            gate_settle_seconds=0.25,
        ),
        perf_cfg=PerformanceConfig(pause_when_system_busy=False),
        ai_cfg=AIConfig(provider="offline", enable_ocr=False),
        on_status=lambda u: statuses.append(u),
        on_intercepted=lambda r: intercepted.append(r),
    )

    gate.start()
    try:
        # 1. Mô phỏng Chrome bắt đầu tải xuống (.crdownload) rồi hoàn tất đổi tên thành Document (99).docx
        tmp_dl = gate_dir / "Document (99).docx.crdownload"
        final_dl = gate_dir / "Document (99).docx"
        doc = Document()
        doc.add_heading("Đề cương ôn tập Khai phá dữ liệu", level=1)
        doc.add_paragraph("Môn học: Khai phá dữ liệu")
        doc.add_paragraph("Tổng hợp thuật toán phân cụm K-Means và cây quyết định ID3.")
        doc.save(str(tmp_dl))
        time.sleep(0.15)
        tmp_dl.rename(final_dl)

        # Chờ tối đa 6 giây để Watchdog + Gatekeeper tự lọc hoàn tất
        deadline = time.monotonic() + 6.0
        while not intercepted and time.monotonic() < deadline:
            time.sleep(0.1)

        assert len(intercepted) >= 1
        first = intercepted[0]
        assert first.action == "routed"
        assert not final_dl.exists()  # Không còn nằm bừa ngoài gốc Downloads!
        assert Path(first.final_path).exists()
        assert "Khai phá dữ liệu" in Path(first.final_path).name
        assert Path(first.final_path).suffix == ".docx"

        # 2. Mô phỏng người dùng lỡ tải lại ĐÚNG FILE ĐÓ lần thứ 2 -> Bé Gọn phải CHẶN TRÙNG TỨC THÌ!
        dup_dl = gate_dir / "tai_lai_lan_2.docx"
        dup_dl.write_bytes(Path(first.final_path).read_bytes())

        deadline2 = time.monotonic() + 6.0
        while len(intercepted) < 2 and time.monotonic() < deadline2:
            time.sleep(0.1)

        assert len(intercepted) >= 2
        second = intercepted[1]
        assert second.action == "blocked_duplicate"
        assert not dup_dl.exists()  # Bản tải trùng đã bị đưa ngay vào Thùng rác!
        assert Path(first.final_path).exists()  # Bản gốc đã sắp xếp vẫn còn nguyên vẹn!
    finally:
        gate.stop()

