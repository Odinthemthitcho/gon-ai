"""Tạo không gian thử nghiệm Demo tách biệt hoàn toàn với dữ liệu cá nhân thật."""

from __future__ import annotations

import os
from pathlib import Path
import time
import zipfile

from gon_ai.constants import get_default_data_dir


def create_demo_workspace(base_dir: Path | None = None) -> Path:
    """Sinh bộ tệp đa định dạng thực sự (DOCX, XLSX, PPTX, PDF, LTspice, PNG, ZIP, Code, Rác, Trùng lặp)
    trong thư mục thử nghiệm riêng biệt để người dùng trải nghiệm an toàn mà không đụng dữ liệu cá nhân.
    """
    demo_root = base_dir or (get_default_data_dir() / "DemoWorkspace")
    demo_root.mkdir(parents=True, exist_ok=True)

    # 1. Word (.docx) với tên chung chung để kiểm thử AI đặt tên từ nội dung
    from docx import Document

    doc1 = Document()
    doc1.add_heading("Báo cáo đồ án mạch Colpitts 13,56 MHz", level=1)
    doc1.add_paragraph("Dự án: Đồ án thiết kế 1")
    doc1.add_paragraph(
        "Mục tiêu đồ án là thiết kế và mô phỏng mạch dao động Colpitts hoạt động ở tần số 13,56 MHz "
        "bằng phần mềm LTspice sử dụng transistor BJT 2N2222 và cuộn cảm 1.2uH."
    )
    doc1.save(str(demo_root / "Document (12).docx"))

    # Phiên bản v1, v2, final của cùng một báo cáo
    for ver, extra in [
        ("v1", "Bản nháp đầu tiên trình bày cơ sở lý thuyết dao động cao tần."),
        ("v2", "Bổ sung kết quả đo thực nghiệm và biểu đồ đáp ứng tần số."),
        ("final", "Bản hoàn chỉnh cuối cùng kèm kết luận tối ưu hóa công suất tiêu thụ."),
    ]:
        d = Document()
        d.add_heading(f"Báo cáo Đồ án Thiết kế 1 ({ver})", level=1)
        d.add_paragraph("Dự án: Đồ án thiết kế 1")
        d.add_paragraph(extra)
        d.save(str(demo_root / f"Bao cao Do an Thiet ke 1_{ver}.docx"))

    # 2. PowerPoint (.pptx) tên chung chung Presentation1.pptx
    from pptx import Presentation

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[0])
    slide.shapes.title.text = "Thuyết trình dự án AssetOne"
    slide.placeholders[1].text = "Dự án: AssetOne — Hệ thống quản lý tài sản doanh nghiệp bằng Flutter & API"
    prs.save(str(demo_root / "Presentation1.pptx"))

    # 3. Excel (.xlsx) Dataset Khai phá dữ liệu
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Dataset_KhachHang"
    ws.append(["Môn học: Khai phá dữ liệu", "Dataset phân cụm khách hàng"])
    ws.append(["ID", "Tuoi", "ThuNhap", "DiemChiTieu"])
    for i in range(1, 30):
        ws.append([i, 20 + (i % 30), 12 + i * 2, 40 + (i * 3) % 60])
    wb.save(str(demo_root / "dataset_khai_pha_du_lieu.xlsx"))

    # 4. PDF thực tế (PyMuPDF) tên số 123456.pdf -> Đề thi cuối kỳ Toán rời rạc
    import pymupdf

    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "De thi cuoi ky Toan roi rac", fontsize=16)
    page.insert_text((72, 110), "Mon hoc: Toan roi rac", fontsize=12)
    page.insert_text((72, 140), "Cau 1: Chung minh do thi lien thong va tim cay khung nho nhat Kruskal.", fontsize=11)
    page.insert_text((72, 165), "Cau 2: Giai he thuc truy hoi tuyen tinh bac 2.", fontsize=11)
    pdf.save(str(demo_root / "123456.pdf"))
    pdf.close()

    # 5. Mạch mô phỏng LTspice (.asc)
    ltspice_content = (
        "Version 4\n"
        "SHEET 1 880 680\n"
        "SYMBOL npn 160 128 R0\n"
        "SYMATTR InstName Q1\n"
        "SYMATTR Value 2N2222\n"
        "SYMBOL ind 240 96 R0\n"
        "SYMATTR Value 1.2u\n"
        "SYMBOL cap 240 208 R0\n"
        "SYMATTR Value 220p\n"
        "TEXT 40 320 Left 2 !.tran 0 5u 0 1n\n"
        "TEXT 40 350 Left 2 ;Do an thiet ke 1 - Mach dao dong Colpitts 13.56 MHz\n"
    )
    (demo_root / "mach_colpitts_13_56MHz.asc").write_text(ltspice_content, encoding="utf-8")

    # 6. Hình ảnh PNG mô phỏng + ảnh chụp màn hình gần giống nhau
    from PIL import Image, ImageDraw

    img1 = Image.new("RGB", (640, 360), color=(248, 250, 252))
    dr = ImageDraw.Draw(img1)
    dr.rectangle([30, 30, 610, 330], outline=(15, 118, 110), width=4)
    dr.line([(50, 250), (150, 110), (250, 260), (350, 100), (450, 250), (560, 120)], fill=(15, 118, 110), width=4)
    dr.text((60, 50), "LTspice Waveform Colpitts 13.56MHz", fill=(17, 24, 39))
    img1.save(demo_root / "mo_phong_song_colpitts.png")

    ss1 = Image.new("RGB", (500, 300), color=(30, 41, 59))
    dr2 = ImageDraw.Draw(ss1)
    dr2.rectangle([40, 40, 460, 260], fill=(15, 118, 110))
    ss1.save(demo_root / "Screenshot_20260301.png")
    # Bản gần giống (chỉ khác vài pixel)
    ss2 = ss1.copy()
    ss2.putpixel((10, 10), (255, 255, 255))
    ss2.save(demo_root / "Screenshot_20260301_copy.png")

    # 7. Tài liệu Flutter / Lập trình (file rời vs dự án Git được bảo vệ!)
    (demo_root / "huong_dan_flutter_riverpod.md").write_text(
        "# Hướng dẫn lập trình Flutter với Riverpod\nDự án: AssetOne\nQuản lý trạng thái trong Flutter bằng Widget và Provider.",
        encoding="utf-8",
    )

    git_proj = demo_root / "AssetOne_Mobile"
    (git_proj / ".git").mkdir(parents=True, exist_ok=True)
    (git_proj / "pubspec.yaml").write_text("name: asset_one\nversion: 1.0.0\n", encoding="utf-8")
    (git_proj / "lib").mkdir(exist_ok=True)
    (git_proj / "lib" / "main.dart").write_text("void main() { /* AssetOne Flutter App */ }\n", encoding="utf-8")

    # 8. Trùng lặp hoàn toàn (SHA-256) và ZIP đã giải nén dư
    big_blob = (b"Du lieu tai lieu hoc tap Khai pha du lieu 2026 - " * 8000)
    (demo_root / "Giao_trinh_Khai_pha_du_lieu.pdf").write_bytes(big_blob)
    backup_sub = demo_root / "Downloads_Cu"
    backup_sub.mkdir(exist_ok=True)
    (backup_sub / "Giao_trinh_Khai_pha_du_lieu (1).pdf").write_bytes(big_blob)

    # Bộ cài đặt trùng nhiều bản
    (backup_sub / "VSCodeUserSetup-x64-1.95.exe").write_bytes(b"MZ" + b"\x00" * 120_000)
    (backup_sub / "VSCodeUserSetup-x64-1.92.exe").write_bytes(b"MZ" + b"\x00" * 110_000)

    # ZIP + thư mục giải nén ngay cạnh
    extracted = backup_sub / "TaiLieuThamKhao"
    extracted.mkdir(exist_ok=True)
    (extracted / "chuong1.txt").write_text("Môn học: Toán rời rạc — Chương 1 Logic mệnh đề.", encoding="utf-8")
    with zipfile.ZipFile(backup_sub / "TaiLieuThamKhao.zip", "w") as zf:
        zf.write(extracted / "chuong1.txt", arcname="chuong1.txt")

    # 9. File rác xác minh (Nhóm 1 & 2) với thời gian cũ
    old_ts = time.time() - 45 * 86400
    junk_files = [
        (backup_sub / "tai_xuong_dang_do.crdownload", b"incomplete stream" * 500),
        (backup_sub / "temp_export_old.tmp", b"temporary cache data" * 400),
        (backup_sub / "empty_notes.txt", b""),
        (backup_sub / "app_debug_2025.log", b"INFO old log line\n" * 600),
        (backup_sub / "Bao_cao_thang.docx.bak", b"old backup bytes" * 300),
    ]
    for path, content in junk_files:
        path.write_bytes(content)
        os.utime(path, (old_ts, old_ts))

    # Thư mục trống
    (backup_sub / "Thu_muc_trong_cu").mkdir(exist_ok=True)

    return demo_root
