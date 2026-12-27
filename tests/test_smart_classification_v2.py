"""Kiểm thử độ thông minh phân loại Thế hệ 2: lọc tiêu ngữ, đa lĩnh vực, ZIP/OCR, k-NN khớp thư mục, phân cụm không giám sát & Ollama LLM."""

from __future__ import annotations

from pathlib import Path
import zipfile

from docx import Document

from gon_ai.ai.provider import AIProviderManager
from gon_ai.config.settings import AIConfig


def test_smart_classification_v2_multidomain_and_boilerplate_filter(isolated_env):
    ws = isolated_env["tmp"] / "RichTestInbox"
    ws.mkdir()
    rid = isolated_env["repo"].add_root(str(ws), display_name="RichInbox")
    isolated_env["perms"].set_allowed_roots([str(isolated_env["workspace"]), str(ws)])

    # 1. File Word tên chung chung + có quốc hiệu tiêu ngữ ở đầu -> PHẢI bỏ qua quốc hiệu, rút tiêu đề thật & phân vào Mạng máy tính
    doc_net = Document()
    doc_net.add_paragraph("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM")
    doc_net.add_paragraph("Độc lập - Tự do - Hạnh phúc")
    doc_net.add_paragraph("TRƯỜNG ĐẠI HỌC BÁCH KHOA HÀ NỘI")
    doc_net.add_paragraph("Báo cáo thực hành Mạng máy tính - Phân tích gói tin TCP/IP bằng Wireshark")
    doc_net.add_paragraph("Hướng dẫn sử dụng Cisco Packet Tracer và phân tích bắt gói Wireshark.")
    doc_net.save(str(ws / "Document (45).docx"))

    # 2. Biên lai chuyển khoản ngân hàng (giả lập văn bản OCR từ ảnh Zalo tên rác)
    (ws / "z592837123456_a1b2c3.txt").write_text(
        "Vietcombank\nChuyển khoản thành công\nSố tiền: 2.500.000 VND\nMã giao dịch: FT26031999\nNgười thụ hưởng: NGUYEN VAN A",
        encoding="utf-8",
    )

    # 3. Hợp đồng lao động
    (ws / "hd_2026_signed.txt").write_text(
        "HỢP ĐỒNG LAO ĐỘNG\nBên A: Công ty Công nghệ ABC\nBên B: Kỹ sư phần mềm\nĐiều khoản lương thưởng và bảo mật NDA.",
        encoding="utf-8",
    )

    # 4. Hệ thống nhúng STM32
    (ws / "lab03_pwm.txt").write_text(
        "Thực hành Vi điều khiển STM32F103C8T6 cấu hình PWM và giao tiếp cảm biến I2C trên Keil C.",
        encoding="utf-8",
    )

    # 5. Luyện thi IELTS
    (ws / "cam18_test1.txt").write_text(
        "IELTS Academic Reading Passage 1 Cambridge 18 — Vocabulary and Listening Test answers.",
        encoding="utf-8",
    )

    # 6. Driver phần cứng vs Công cụ lập trình
    (ws / "NVIDIA_RTX_Driver_551.exe").write_bytes(b"MZ" + b"\x00" * 4096)
    (ws / "Docker Desktop Installer.exe").write_bytes(b"MZ" + b"\x00" * 4096)

    # 7. Tệp nén ZIP chứa Font chữ (.ttf) có tên vô nghĩa
    ttf_tmp = isolated_env["tmp"] / "BeVietnamPro-Regular.ttf"
    ttf_tmp.write_bytes(b"FONT" * 100)
    with zipfile.ZipFile(ws / "random_8821.zip", "w") as zf:
        zf.write(ttf_tmp, arcname="BeVietnamPro-Regular.ttf")

    # 8. 4 tài liệu thuộc chủ đề MỚI TOANH không có trong bất kỳ từ điển cứng nào -> kiểm chứng Phân cụm không giám sát TF-IDF!
    for i in range(1, 5):
        (ws / f"ghi_chu_moi_{i}.txt").write_text(
            f"Nhật ký thí nghiệm nông nghiệp thủy canh tầng đứng đợt {i}: "
            "cảm biến pH dung dịch dinh dưỡng thủy canh và bơm tuần hoàn tự động cho rau xà lách.",
            encoding="utf-8",
        )

    isolated_env["indexer"].index_root(rid, str(ws), run_ocr=False, use_llm=False)
    plan = isolated_env["organizer"].build_plan(rid, rename_generic_files=True, use_llm=False)
    by_old = {it.old_name: it for it in plan.items}

    # Kiểm chứng 1: bỏ quốc hiệu, rút tiêu đề thật & phân đúng Mạng máy tính
    net = by_old["Document (45).docx"]
    assert "cộng hòa" not in net.new_name.lower()
    assert "mạng máy tính" in net.new_name.lower() or "wireshark" in net.new_name.lower()
    assert "Mạng máy tính" in net.target_rel_folder

    # Kiểm chứng 2: biên lai ngân hàng vào Tài chính
    bank = by_old["z592837123456_a1b2c3.txt"]
    assert "Tài chính" in bank.target_rel_folder

    # Kiểm chứng 3: hợp đồng vào Công việc\Hợp đồng & Pháp lý
    assert "Hợp đồng" in by_old["hd_2026_signed.txt"].target_rel_folder

    # Kiểm chứng 4: STM32 vào Vi điều khiển & Hệ thống nhúng
    assert "Vi điều khiển" in by_old["lab03_pwm.txt"].target_rel_folder

    # Kiểm chứng 5: IELTS vào Ngoại ngữ
    assert "Ngoại ngữ" in by_old["cam18_test1.txt"].target_rel_folder

    # Kiểm chứng 6: phân biệt Driver vs Công cụ lập trình
    assert "Driver" in by_old["NVIDIA_RTX_Driver_551.exe"].target_rel_folder
    assert "Công cụ Lập trình" in by_old["Docker Desktop Installer.exe"].target_rel_folder

    # Kiểm chứng 7: đọc ruột ZIP nhận ra Font chữ
    assert "Font chữ" in by_old["random_8821.zip"].target_rel_folder

    # Kiểm chứng 8: 4 tệp chủ đề hoàn toàn mới (thủy canh) PHẢI được gom chung vào cùng 1 cụm không phải 'Tài liệu chung'
    hydro_folders = {by_old[f"ghi_chu_moi_{i}.txt"].target_rel_folder for i in range(1, 5)}
    assert len(hydro_folders) == 1
    only_folder = next(iter(hydro_folders))
    assert "Tài liệu chung" not in only_folder


def test_knn_nearest_existing_folder_routing(isolated_env):
    """Kiểm chứng k-NN Cosine: tệp mới vào tự động chui đúng vào thư mục người dùng đã có sẵn nội dung tương đồng."""
    ws = isolated_env["tmp"] / "KnnLibrary"
    existing_robot = ws / "Dự án riêng" / "Robot tự hành AGV"
    existing_robot.mkdir(parents=True)
    (existing_robot / "thiet_ke_lidar_slam.txt").write_text(
        "Thiết kế hệ thống định vị LiDAR SLAM bằng ROS2 cho Robot tự hành AGV trong nhà kho thông minh.",
        encoding="utf-8",
    )
    (existing_robot / "dieu_huong_nav2_agv.txt").write_text(
        "Cấu hình gói điều hướng Nav2 ROS2 và bản đồ LiDAR SLAM cho Robot AGV tránh vật cản.",
        encoding="utf-8",
    )

    rid = isolated_env["repo"].add_root(str(ws), display_name="KnnLib")
    isolated_env["perms"].set_allowed_roots([str(isolated_env["workspace"]), str(ws)])
    isolated_env["indexer"].index_root(rid, str(ws), run_ocr=False, use_llm=False)

    # Tệp mới hoàn toàn tên rác rơi vào thư mục gốc -> phải tự chui thẳng vào 'Dự án riêng\Robot tự hành AGV'!
    incoming = ws / "notes_999.txt"
    incoming.write_text(
        "Kết quả thử nghiệm bản đồ LiDAR SLAM với ROS2 Nav2 trên Robot tự hành AGV thế hệ mới.",
        encoding="utf-8",
    )
    fid = isolated_env["indexer"].index_single_file(rid, str(incoming), run_ocr=False, use_llm=False)
    frow = isolated_env["repo"].get_file_by_id(fid)

    decision = isolated_env["organizer"].classify_incoming_file(frow, str(ws), rename_generic=True, use_llm=False)
    assert "Robot tự hành AGV" in decision.rel_folder
    assert decision.reused_existing is True
