"""Kiểm thử giao dịch, Undo/Redo, phục hồi sau mất điện, AI phân loại/đặt tên động, Trợ lý tiếng Việt, Tự động hóa & Học thói quen."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

from gon_ai.ai.provider import AIProviderManager
from gon_ai.config.settings import AIConfig
from gon_ai.transactions.manager import PlannedOperation


def test_transaction_move_undo_redo_and_recycle_bin(isolated_env):
    ws: Path = isolated_env["workspace"]
    txn_mgr = isolated_env["txn_mgr"]

    src = ws / "tệp_tiếng_việt_có_dấu.txt"
    src.write_text("Nội dung tiếng Việt UTF-8", encoding="utf-8")
    dst_dir = ws / "Thư mục đích Tiếng Việt"
    dst = dst_dir / "tệp_tiếng_việt_đã_chuyển.txt"

    res = txn_mgr.execute_batch(
        "move",
        "Di chuyển tệp tiếng Việt",
        [PlannedOperation(action="move", old_path=str(src), new_path=str(dst))],
    )
    assert res.succeeded == 1
    assert not src.exists()
    assert dst.exists()

    # Undo -> tệp quay về đúng vị trí cũ
    undo_res = txn_mgr.undo_transaction(res.transaction_id)
    assert undo_res.succeeded == 1
    assert src.exists()
    assert not dst.exists()

    # Redo -> di chuyển lại đúng đích
    redo_res = txn_mgr.redo_latest()
    assert redo_res is not None
    assert redo_res.succeeded == 1
    assert dst.exists()

    # Kiểm thử xóa an toàn vào Recycle Bin (chỉ trên file tạm trong sandbox test)
    trash_target = ws / "safe_trash_test.tmp"
    trash_target.write_text("temporary test file for recycle bin", encoding="utf-8")
    t_res = txn_mgr.execute_batch(
        "trash",
        "Chuyển tệp thử nghiệm vào Recycle Bin",
        [PlannedOperation(action="trash", old_path=str(trash_target))],
    )
    assert t_res.succeeded == 1
    assert not trash_target.exists()


def test_power_loss_crash_recovery(isolated_env):
    ws: Path = isolated_env["workspace"]
    db = isolated_env["db"]
    recovery = isolated_env["recovery"]

    # Mô phỏng mất điện giữa chừng khi 1 file đã kịp move xong trên OS nhưng DB vẫn ở trạng thái IN_PROGRESS
    old_p = ws / "before_power_loss.txt"
    new_p = ws / "after_power_loss.txt"
    new_p.write_text("da kip di chuyen truoc khi mat dien", encoding="utf-8")

    with db.transaction() as conn:
        cur = conn.execute(
            "INSERT INTO transactions(batch_type, description, status, total_items) VALUES ('organize', 'Batch mất điện', 'IN_PROGRESS', 2)"
        )
        tid = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO transaction_items(transaction_id, action, old_path, new_path, status) VALUES (?, 'move', ?, ?, 'IN_PROGRESS')",
            (tid, str(old_p), str(new_p)),
        )
        conn.execute(
            "INSERT INTO transaction_items(transaction_id, action, old_path, new_path, status) VALUES (?, 'move', ?, ?, 'PENDING')",
            (tid, str(ws / "never_moved.txt"), str(ws / "never_moved_dst.txt")),
        )

    assert len(recovery.find_interrupted_transactions()) == 1
    report = recovery.recover_all(strategy="reconcile")
    assert report.interrupted_batches == 1
    assert report.reconciled_completed == 1
    assert report.marked_interrupted == 1
    assert len(recovery.find_interrupted_transactions()) == 0


def test_ai_dynamic_organize_naming_and_habit_learning(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    organizer = isolated_env["organizer"]
    habits = isolated_env["habits"]

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)
    plan = organizer.build_plan(root_id, rename_generic_files=True)

    assert plan.total_analyzed >= 10
    assert plan.skipped_protected >= 2  # Dự án Git AssetOne_Mobile phải được bảo vệ nguyên vẹn!

    by_old = {it.old_name: it for it in plan.items}
    # Không có tệp nào thuộc AssetOne_Mobile nằm trong danh sách di chuyển
    assert "main.dart" not in by_old
    assert "pubspec.yaml" not in by_old

    # AI phải đặt tên lại dựa trên nội dung thực tế và giữ nguyên phần mở rộng
    assert "Document (12).docx" in by_old
    assert "Colpitts" in by_old["Document (12).docx"].new_name
    assert by_old["Document (12).docx"].new_name.endswith(".docx")

    assert "123456.pdf" in by_old
    assert "Toan roi rac" in by_old["123456.pdf"].new_name or "Toán rời rạc" in by_old["123456.pdf"].new_name
    assert by_old["123456.pdf"].new_name.endswith(".pdf")

    assert "Presentation1.pptx" in by_old
    assert "AssetOne" in by_old["Presentation1.pptx"].new_name
    assert by_old["Presentation1.pptx"].new_name.endswith(".pptx")

    # Kiểm thử tự học thói quen: người dùng sửa phân loại cho "Toan roi rac" -> lần sau AI tuân theo!
    habits.record_classification_correction(
        file_name="123456.pdf",
        ai_topic="Toan roi rac",
        ai_project="",
        ai_subject="Toan roi rac",
        chosen_rel_folder=r"Đại học\Kỳ 2\Toán rời rạc",
    )
    plan2 = organizer.build_plan(root_id, rename_generic_files=True)
    by_old2 = {it.old_name: it for it in plan2.items}
    assert "Đại học" in by_old2["123456.pdf"].target_rel_folder


def test_semantic_search_vietnamese_and_assistant_queries(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    search = isolated_env["search"]
    assistant = isolated_env["assistant"]

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)

    # Tìm kiếm không dấu <-> có dấu
    hits = search.search("mach dao dong Colpitts")
    assert len(hits) >= 1
    assert any("colpitts" in (h.name + h.title + h.snippet).lower() for h in hits)

    hits_flutter = search.search("lập trình Flutter Riverpod")
    assert any("flutter" in h.name.lower() for h in hits_flutter)

    # Trợ lý AI trả lời các truy vấn thực tế
    r1 = assistant.ask("Tìm bản báo cáo hoàn chỉnh mới nhất.")
    assert len(r1.files) >= 1

    r2 = assistant.ask("Kiểm tra xem máy tôi có file rác nào.")
    assert len(r2.files) >= 1
    assert r2.action_plan is not None

    r3 = assistant.ask("Tìm những file tôi đã tải nhiều lần.")
    assert len(r3.files) >= 1

    r4 = assistant.ask("Tôi muốn giải phóng khoảng 1 GB dung lượng, hãy đề xuất những file có thể xử lý.")
    assert len(r4.files) >= 1

    r5 = assistant.ask("Phân loại toàn bộ thư mục giúp tôi.")
    assert r5.action_plan is not None
    assert len(r5.action_plan.operations) >= 3


def test_ai_disconnect_graceful_offline_fallback():
    # Cloud AI chưa cấu hình khóa hoặc mất kết nối -> phải tự fallback sang Offline NLP v2 mượt mà không ném lỗi
    prov = AIProviderManager(
        AIConfig(
            provider="openai_compat",
            openai_compat_enabled=True,
            openai_compat_consent_given=True,
            openai_compat_base_url="http://127.0.0.1:59999/v1",
            openai_compat_model="llama-3.3-70b-versatile",
        ),
        openai_key_getter=lambda: "gsk_test_dummy_key",
    )
    st = prov.probe_status(force=True)
    assert st.active_backend == "openai_compat"
    with patch("gon_ai.ai.provider.httpx.post", side_effect=OSError("network unreachable")):
        und = prov.analyze_document(
            file_name="Document (9).docx",
            file_path="C:\\Test\\Document (9).docx",
            category="document",
            extracted_text="Báo cáo thực tập Khai phá dữ liệu\nMôn học: Khai phá dữ liệu\nỨng dụng phân cụm K-Means.",
            use_llm=True,
        )
    assert und.model_used.startswith("offline-nlp")
    assert "Khai phá dữ liệu" in und.title


def test_storage_treemap_snapshots_and_automation_modes(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    storage = isolated_env["storage"]
    automation = isolated_env["automation"]

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)
    tm = storage.build_treemap()
    assert tm.size_bytes > 0
    assert len(tm.children) >= 1

    storage.record_snapshot()
    hist = storage.get_storage_history()
    assert len(hist) >= 1

    # Chế độ mặc định là Bán tự động (semi_auto) -> không tự di chuyển file mới, chỉ tạo đề xuất
    new_f = ws / "tai_lieu_moi_flutter.md"
    new_f.write_text("# Ghi chú Flutter\nDự án: AssetOne\nWidget cơ bản.", encoding="utf-8")
    ev = automation.handle_incoming_file(root_id, str(ws), str(new_f))
    assert ev is not None
    assert ev["event_type"] == "suggestion"
    assert new_f.exists()  # Chưa tự di chuyển ở chế độ bán tự động!

    # Báo cáo tuần
    rep = automation.generate_weekly_summary_report()
    assert rep["total_indexed_files"] > 0
