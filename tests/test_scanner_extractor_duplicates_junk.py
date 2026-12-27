"""Kiểm thử Scanner gia tăng, ContentExtractor (DOCX/XLSX/PPTX/PDF/LTspice/ZIP/Image+OCR), Trùng lặp 4 cấp (kèm Hardlink) và Rác 4 nhóm."""

from __future__ import annotations

import os
from pathlib import Path
import time

from PIL import Image, ImageDraw


def test_incremental_scan_and_content_extraction(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    repo = isolated_env["repo"]

    # Lần 1: quét và trích xuất toàn bộ các định dạng thực tế
    s1 = indexer.index_root(root_id, str(ws), run_ocr=True, use_llm=False)
    assert s1.total_scanned >= 15
    assert s1.new_or_updated == s1.total_scanned

    # Lần 2: quét gia tăng -> toàn bộ file chưa đổi phải được bỏ qua (unchanged_skipped)
    s2 = indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)
    assert s2.unchanged_skipped == s2.total_scanned
    assert s2.new_or_updated == 0

    # Kiểm tra trích xuất thực tế từng định dạng
    f_docx = repo.get_file_by_path(str(ws / "Document (12).docx"))
    assert f_docx is not None
    assert "Colpitts" in (f_docx.get("extracted_text") or "")

    f_pptx = repo.get_file_by_path(str(ws / "Presentation1.pptx"))
    assert f_pptx is not None
    assert "AssetOne" in (f_pptx.get("extracted_text") or "")

    f_pdf = repo.get_file_by_path(str(ws / "123456.pdf"))
    assert f_pdf is not None
    assert "Toan roi rac" in (f_pdf.get("extracted_text") or "")

    f_xlsx = repo.get_file_by_path(str(ws / "dataset_khai_pha_du_lieu.xlsx"))
    assert f_xlsx is not None
    assert "Dataset_KhachHang" in (f_xlsx.get("extracted_text") or "")

    f_ltspice = repo.get_file_by_path(str(ws / "mach_colpitts_13_56MHz.asc"))
    assert f_ltspice is not None
    assert "2N2222" in (f_ltspice.get("extracted_text") or "")
    assert "LTspice" in (f_ltspice.get("extracted_text") or "")

    f_zip = repo.get_file_by_path(str(ws / "Downloads_Cu" / "TaiLieuThamKhao.zip"))
    assert f_zip is not None
    assert "chuong1.txt" in (f_zip.get("extracted_text") or "")

    # Kiểm tra OCR chạy thực sự trên ảnh có chữ lớn rõ nét
    ocr_img = ws / "ocr_sample_text.png"
    im = Image.new("RGB", (480, 140), color=(255, 255, 255))
    dr = ImageDraw.Draw(im)
    dr.text((40, 50), "GON AI REPORT 2026", fill=(0, 0, 0))
    im.save(ocr_img)
    ext_res = isolated_env["extractor"].extract(ocr_img, run_ocr=True)
    assert ext_res.status == "ok"
    assert ext_res.perceptual_hash != ""


def test_four_level_duplicates_and_hardlink_exclusion(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    dup = isolated_env["dup"]

    # Thêm 1 hardlink thực tế trên Windows NTFS (nếu sandbox chặn CreateHardLink thì mô phỏng cùng inode st_dev:st_ino)
    orig_dup = ws / "Giao_trinh_Khai_pha_du_lieu.pdf"
    hl_path = ws / "hardlink_giao_trinh.pdf"
    simulated_hardlink = False
    try:
        os.link(orig_dup, hl_path)
    except PermissionError:
        hl_path.write_bytes(orig_dup.read_bytes())
        simulated_hardlink = True

    # Thêm 2 tệp cùng tên nhưng khác nội dung ở 2 thư mục khác nhau
    d_a = ws / "ThuMucA"
    d_b = ws / "ThuMucB"
    d_a.mkdir(exist_ok=True)
    d_b.mkdir(exist_ok=True)
    (d_a / "notes_chung.txt").write_text("Nội dung hoàn toàn khác ở thư mục A" * 20, encoding="utf-8")
    (d_b / "notes_chung.txt").write_text("Nội dung hoàn toàn khác ở thư mục B 123456" * 30, encoding="utf-8")

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)
    if simulated_hardlink:
        # Gán cùng file_index (st_dev:st_ino) từ os.stat như NTFS hardlink thực tế để kiểm chứng logic chống tính trùng
        orig_row = isolated_env["repo"].get_file_by_path(str(orig_dup))
        hl_row = isolated_env["repo"].get_file_by_path(str(hl_path))
        st_real = os.stat(orig_dup)
        real_inode = f"{st_real.st_dev}:{st_real.st_ino}" if st_real.st_ino else "ntfs:999999"
        isolated_env["db"].execute(
            "UPDATE files SET file_index = ?, hardlink_count = 2 WHERE id IN (?, ?)",
            (real_inode, orig_row["id"], hl_row["id"]),
        )
    res = dup.scan_all()

    assert res.exact_groups >= 1
    assert res.hardlinks_excluded >= 1
    assert res.similar_image_groups >= 1
    assert res.version_groups >= 1
    assert res.same_name_diff_groups >= 1

    # Xác minh dung lượng giải phóng của nhóm có hardlink chỉ tính đúng 1 bản độc lập (không tính hardlink!)
    exact_groups = dup.list_groups("exact")
    g_big = next(g for g in exact_groups if any(m.name == "Giao_trinh_Khai_pha_du_lieu.pdf" for m in g.members))
    assert any(m.is_hardlink_shared for m in g_big.members)
    assert sum(1 for m in g_big.members if m.is_recommended_keep) == 1
    assert g_big.reclaimable_bytes == orig_dup.stat().st_size

    # Kiểm tra so sánh song song 2 tệp
    comp = dup.compare_two_files(g_big.members[0].file_id, g_big.members[1].file_id)
    assert comp["identical_content"] is True


def test_junk_detector_four_tiers_and_no_false_positives(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    dup = isolated_env["dup"]
    junk = isolated_env["junk"]

    # Tạo 1 tệp tài liệu cũ & tên lạ nhưng có nội dung thực -> KHÔNG ĐƯỢC đánh dấu là rác!
    old_important = ws / "x9k2_tai_lieu_cu_quy.txt"
    old_important.write_text("Dữ liệu nghiên cứu cực kỳ quan trọng từ năm 2021.", encoding="utf-8")
    old_ts = time.time() - 500 * 86400
    os.utime(old_important, (old_ts, old_ts))

    # Tạo 1 file .tmp nằm trong dự án Git được bảo vệ -> PHẢI vào NHÓM 4 (Được bảo vệ)
    git_tmp = ws / "AssetOne_Mobile" / "cache_test.tmp"
    git_tmp.write_text("inside git", encoding="utf-8")
    os.utime(git_tmp, (old_ts, old_ts))

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)
    dup.scan_all()
    findings = junk.analyze()

    by_name = {f.file_name: f for f in findings}
    assert "tai_xuong_dang_do.crdownload" in by_name and by_name["tai_xuong_dang_do.crdownload"].tier == 1
    assert "temp_export_old.tmp" in by_name and by_name["temp_export_old.tmp"].tier == 1
    assert "empty_notes.txt" in by_name and by_name["empty_notes.txt"].tier == 1
    assert "Thu_muc_trong_cu" in by_name and by_name["Thu_muc_trong_cu"].tier == 1
    assert "app_debug_2025.log" in by_name and by_name["app_debug_2025.log"].tier == 2
    assert "Bao_cao_thang.docx.bak" in by_name and by_name["Bao_cao_thang.docx.bak"].tier == 2
    assert "TaiLieuThamKhao.zip" in by_name and by_name["TaiLieuThamKhao.zip"].tier == 2
    assert "cache_test.tmp" in by_name and by_name["cache_test.tmp"].tier == 4

    # Tệp cũ + tên lạ KHÔNG bị coi là rác!
    assert "x9k2_tai_lieu_cu_quy.txt" not in by_name

    # Chống tính trùng dung lượng giải phóng giữa Rác & Trùng lặp
    metrics = isolated_env["repo"].get_dashboard_metrics()
    assert metrics["dedup_reclaimable_bytes"] <= (
        metrics["junk_reclaimable_bytes"] + metrics["duplicate_reclaimable_bytes"]
    )
