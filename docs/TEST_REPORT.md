# GỌN AI — Báo cáo Kiểm thử Thực tế & Đo Hiệu suất (QA & Benchmark Report)

## 1. Môi trường kiểm thử thực tế

- **Hệ điều hành**: Microsoft Windows 11 Pro 64-bit (10.0.26300 Build 26300)
- **CPU**: Intel Core i7-11850H @ 2.50GHz (8 nhân / 16 luồng)
- **RAM**: 31,73 GB
- **GPU**: NVIDIA RTX A2000 Laptop GPU (4 GB VRAM) + Intel UHD Graphics
- **Python Runtime**: Python 3.12.10 (`PySide6 6.12.1`, `PyMuPDF 2.3`, `rapidocr-onnxruntime 1.4.4`, `faiss-cpu 1.16.1`, `scikit-learn 1.10.0`, `pytest 9.2.0`)
- **Môi trường dữ liệu kiểm thử**: Hoàn toàn cô lập trong thư mục tạm `pytest` / `tempfile` — **tuyệt đối không chạm dữ liệu cá nhân thật của người dùng**.

---

## 2. Kết quả Bộ Kiểm thử Tự động (`pytest tests -v`)

- **Tổng số bài kiểm thử**: **17 / 17 ĐẠT (100%)**
- **Thời gian chạy**: `13,28 giây`
- **Cảnh báo (Warnings)**: `0`

| # | Bài kiểm thử | Nhóm kiểm thử | Kịch bản xác minh thực tế | Kết quả |
|---|---|---|---|---|
| 1 | `test_dpapi_encrypt_decrypt_and_no_plaintext_storage` | Bảo mật / Unit | Mã hóa Gemini API Key bằng Windows DPAPI (`CryptProtectData`), xác minh `settings.json` không chứa văn bản thô | PASS |
| 2 | `test_system_cloud_and_dev_project_protections` | Bảo mật / Unit | Chặn `C:\Windows\System32`, `Program Files`, `ProgramData`, Registry, thư mục `OneDrive` / `Google Drive` và cấu trúc bên trong repo `.git` | PASS |
| 3 | `test_locked_file_detected_and_refused` | File đang mở / Integration | Giữ khóa độc quyền Win32 `CreateFileW` (64-bit `HANDLE`); xác minh `is_file_locked() == True` và `TransactionManager` từ chối di chuyển, giữ nguyên tệp gốc | PASS |
| 4 | `test_recycle_bin_failure_never_permanently_deletes` | Bảo vệ xóa / Unit | Giả lập Windows Recycle Bin bị tắt/lỗi; xác minh ném `RecycleBinError` và **KHÔNG xóa vĩnh viễn** tệp trên đĩa | PASS |
| 5 | `test_name_collision_and_windows_filename_sanitization` | Trùng tên & Unicode | Chống ghi đè (`Báo cáo đồ án (1).docx`), loại ký tự cấm Windows `<>:"/\|?*`, bảo vệ tên thiết bị dự phòng `CON` | PASS |
| 6 | `test_disk_full_guard_blocks_copy` | Ổ đĩa đầy / Integration | Giả lập ổ đĩa đích không đủ dung lượng trống; xác minh chặn thao tác sao chép an toàn | PASS |
| 7 | `test_junction_loop_and_permission_denied_handled_safely` | Vòng lặp Junction & Mất quyền | Tạo NTFS Junction trỏ vòng về thư mục gốc + giả lập `PermissionError`; xác minh `FileScanner` bỏ qua an toàn không treo vòng lặp vô tận | PASS |
| 8 | `test_incremental_scan_and_content_extraction` | Quét & Đọc hiểu / Integration | Quét lần 1 đọc thực tế `.docx`, `.pptx`, `.pdf`, `.xlsx`, LTspice `.asc`, `.zip`, ảnh + RapidOCR; quét lần 2 (Incremental) bỏ qua 100% tệp không đổi | PASS |
| 9 | `test_four_level_duplicates_and_hardlink_exclusion` | Trùng lặp 4 cấp & Hardlink | Phát hiện đủ Trùng SHA-256 + byte, Ảnh gần giống `dHash`, Nhóm phiên bản, Cùng tên khác nội dung, So sánh song song và **không tính trùng hardlink cùng inode** | PASS |
| 10 | `test_junk_detector_four_tiers_and_no_false_positives` | File rác 4 nhóm / Integration | Phát hiện đúng Nhóm 1 (`.crdownload`, `.tmp`, 0-byte, thư mục trống), Nhóm 2 (`.log` cũ, `.bak`, `.zip` dư sau giải nén), Nhóm 4 (`.tmp` trong dự án Git) và **không đánh dấu rác tệp cũ/tên lạ có giá trị** | PASS |
| 11 | `test_transaction_move_undo_redo_and_recycle_bin` | Giao dịch / E2E | Di chuyển tệp tiếng Việt có dấu UTF-8 → Undo về đúng gốc → Redo → chuyển tệp tạm vào Windows Recycle Bin | PASS |
| 12 | `test_power_loss_crash_recovery` | Mất điện / Recovery | Tạo batch `IN_PROGRESS` dang dở trong SQLite sau khi 1 tệp đã move trên đĩa; `RecoveryManager` đồng bộ lại chính xác và đánh dấu phần chưa xong là `INTERRUPTED` | PASS |
| 13 | `test_ai_dynamic_organize_naming_and_habit_learning` | AI Phân loại & Tự học / E2E | Đổi `Document (12).docx` → tên có `Colpitts`, `123456.pdf` → `Toán rời rạc`, `Presentation1.pptx` → `AssetOne`, giữ nguyên đuôi file, bảo vệ `AssetOne_Mobile/.git`, học sửa phân loại vào `learned_rules` và áp dụng ngay lần sau | PASS |
| 14 | `test_semantic_search_vietnamese_and_assistant_queries` | Tìm kiếm & Trợ lý AI / E2E | Tìm kiếm tiếng Việt không dấu/có dấu (FAISS + FTS5) và xác minh Trợ lý AI xử lý 5 kịch bản hỏi đáp thực tế kèm ActionPlan | PASS |
| 15 | `test_ai_disconnect_graceful_offline_fallback` | Mất kết nối AI / Unit | Trỏ Ollama tới cổng không tồn tại (`59999`); xác minh tự fallback sang `offline-nlp` không văng lỗi | PASS |
| 16 | `test_storage_treemap_snapshots_and_automation_modes` | Dung lượng & Tự động hóa | Tạo Treemap, ghi Snapshot, kiểm chứng chế độ mặc định Bán tự động chỉ gợi ý (không tự di chuyển) và tạo Báo cáo tuần | PASS |
| 17 | `test_all_14_views_render_and_capture_screenshots` | Kiểm thử UI / E2E | Khởi tạo `MainWindow` đầy đủ 14 màn hình ở độ phân giải `1366×768` cho cả Light & Dark Mode, kích hoạt tìm kiếm, phân tích Sắp xếp thông minh, hỏi Trợ lý AI và xuất ảnh chụp minh chứng | PASS |

---

## 3. Kết quả Đo Hiệu suất Thực tế trên 10.000 Tệp (`tests/benchmark_performance.py`)

So sánh trực tiếp trước và sau tối ưu hóa SQLite batch (`INSERT INTO files_fts ... SELECT` hàng loạt + batch `executemany` cho hash):

| Hạng mục đo (10.000 tệp thật trên 50 thư mục) | Trước tối ưu | Sau tối ưu | Đánh giá |
|---|---:|---:|---|
| **Full Scan lần đầu (10.000 tệp + ghi SQLite + FTS5)** | 11,21 giây (891,8 tệp/s) | **1,94 giây (5.147,9 tệp/s)** | Nhanh hơn **5,8×** |
| **Incremental Scan lần 2 (10.000 tệp không đổi)** | 1,62 giây (6.160,8 tệp/s) | **1,60 giây (6.245,5 tệp/s)** | Bỏ qua 10.000/10.000 tệp |
| **Truy vấn toàn văn SQLite FTS5** | 0,58 ms | **0,57 ms** | Phản hồi tức thì |
| **Dựng cây Treemap 10.000 tệp** | 88,41 ms | **89,23 ms** | Dưới 0,1 giây |
| **Quét trùng lặp Cấp 1→3 (kịch bản xấu nhất: 9.800 tệp đồng kích thước mở mới lần đầu)** | 34,67 giây | **31,69 giây** | Bị giới hạn bởi I/O Windows Defender trên tệp mới; lần sau dùng `quick_hash` cache |
| **Mức tiêu thụ RAM tăng thêm (RSS Delta)** | +15,4 MB | **+17,8 MB** (tổng 60,5 MB) | Rất nhẹ cho chạy nền |

---

## 4. Kiểm thử Đóng gói EXE & Bộ cài đặt Windows

| Sản phẩm đầu ra | Đường dẫn | Kích thước | Kết quả kiểm thử thực tế |
|---|---|---:|---|
| File thực thi Windows | `dist\GonAI\GonAI.exe` | 20,95 MB (+ `_internal`) | Khởi chạy sạch bằng `--data-dir` cô lập, giữ tiến trình GUI ổn định >5s (`EXE_ALIVE_AFTER_5S=True`), tạo `gon_ai.db` & `gon_ai.log` không lỗi |
| Bộ cài đặt Windows (Inno Setup 6) | `dist\installer\GonAI_Setup_1.0.0.exe` | 235,49 MB | Biên dịch thành công (`exit code 0`), cài Per-User không cần quyền Administrator (`PrivilegesRequired=lowest`) |

---

## 5. Đánh giá & Tinh chỉnh Giao diện UI/UX (Qua ảnh chụp thực tế 1366×768)

Các lỗi giao diện phát hiện trong lượt chụp đầu tiên và đã được khắc phục hoàn toàn trước khi đóng gói:
1. **Rò màu nền tối của Windows 11 vào Light Mode**: Đã thiết lập `app.setStyle("Fusion")` kết hợp `build_qt_palette()` và quy tắc nền rõ ràng cho `QScrollArea` trên Sidebar, Inspector và vùng nội dung.
2. **Cắt chữ KPI & chồng thẻ gợi ý trên Dashboard**: Nâng `MetricCard` lên `min-height: 104px`, gỡ widget cũ đồng bộ bằng `setParent(None)` trước `deleteLater()`.
3. **Nút bấm & tiêu đề bị cắt ở chiều rộng `1366px` khi mở thanh Inspector**: Chuyển thanh công cụ các màn hình giàu thao tác (`File Manager`, `Smart Organize`, `Cleanup`, `Duplicates`) xuống hàng 2 thoáng rộng, khóa `maxWidth: 266px` cho nội dung Inspector để cả 3 nút (`Mở tệp`, `Explorer`, Yêu thích) nằm gọn không tràn mép, và escape ký tự `&&` trong nhãn Qt.
4. **Treemap 1 thư mục gốc**: Tự động bung sâu trực tiếp vào các thư mục con và tệp bên trong khi người dùng quản lý 1 thư mục gốc.

### Bộ ảnh chụp minh chứng đã xác minh (lưu tại `docs/screenshots/`)
- `light_dashboard.png` & `dark_dashboard.png` — Tổng quan Light & Dark Mode
- `light_files.png` — Trình quản lý file nâng cao
- `light_organize.png` — Sắp xếp thông minh Trước → Sau
- `light_assistant.png` — Trợ lý AI tiếng Việt
- `light_cleanup.png` — Dọn dẹp hệ thống 4 nhóm
- `light_duplicates.png` — Phát hiện trùng lặp 4 cấp độ
- `dark_storage.png` — Phân tích dung lượng Treemap Dark Mode
- `light_automation.png` — Tự động hóa & Bộ nhớ AI
- `light_settings.png` — Cài đặt hệ thống
