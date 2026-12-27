# GỌN AI — Danh sách Chức năng đã Hoàn thành & Giới hạn Hiện tại

## 1. Chức năng đã triển khai hoàn chỉnh và kiểm thử thực tế

### Giao diện & Trải nghiệm người dùng (UI/UX)
- [x] Design System riêng **Ngọc Gọn (Architectural Calm Minimalism)** ([DESIGN_SYSTEM.md](DESIGN_SYSTEM.md)) với bộ icon SVG đồng bộ (0 emoji).
- [x] Light Mode, Dark Mode, tự động đồng bộ Windows 11 Theme + DWM Dark Titlebar & hiệu ứng Mica.
- [x] Đầy đủ **14 màn hình** điều hướng trái, Topbar toàn cục (`Ctrl+K`, Thêm thư mục, Trạng thái AI, Trạng thái quét có Pause/Resume/Cancel, Trung tâm thông báo, Sáng/Tối) và thanh Inspector đóng/mở bên phải có xem trước nội dung (Ảnh, trang 1 PDF, văn bản, mã nguồn, danh sách tệp nén).
- [x] Tối ưu bố cục sắc nét ở độ phân giải `1366×768` trở lên và hỗ trợ Windows DPI Scaling (Full HD, 2K, 4K).
- [x] Hiệu ứng loading skeleton, thông báo Toast góc dưới phải (có nút Hoàn tác nhanh), trạng thái trống/lỗi rõ nghĩa, kéo thả file/thư mục, menu chuột phải, bộ phím tắt đầy đủ và Windows System Tray.

### Quản lý File & Lập chỉ mục
- [x] Trình quản lý file nâng cao: Chế độ Danh sách (Virtual Scrolling `QAbstractTableModel`), Lưới, Cây thư mục; Đa Tab (`Ctrl+T`); Chia đôi cửa sổ (`Ctrl+\`); Kéo thả; Sao chép/Di chuyển/Đổi tên/Đổi tên hàng loạt; Lọc ngày/dung lượng/loại/đuôi; Thẻ màu; Yêu thích; Mở Windows Explorer; Tài liệu liên quan; Undo/Redo.
- [x] Quét gia tăng (Incremental Scan) đạt **>5.100 tệp/giây** (Full Scan) và **>6.200 tệp/giây** (Incremental Scan), hỗ trợ Pause/Resume/Cancel, chống vòng lặp Symlink/NTFS Junction và xử lý mất quyền đọc an toàn.
- [x] SQLite 3 WAL + FTS5 tiếng Việt (`unicode61 remove_diacritics 2`) cho truy vấn dưới 1 ms.

### AI Đọc hiểu, Phân loại động, Đặt tên & Tìm kiếm ngữ nghĩa
- [x] Trích xuất nội dung thụ động an toàn (không thực thi mã/macro/installer) cho: Word `.docx`, Excel `.xlsx`, PowerPoint `.pptx`, PDF & PDF scan (PyMuPDF + OCR), TXT/MD/CSV/Code, Ảnh (Pillow + EXIF + dHash + OCR), thiết kế kỹ thuật CAD (DXF/STEP/STL/KiCad), **LTspice** (`.asc`/`.asy`/`.plt`/`.cir`), Metadata âm thanh/video (`mutagen`), danh sách tệp nén `.zip`/`.7z`/`.rar`/`.tar`.
- [x] OCR cục bộ đóng gói sẵn (**RapidOCR ONNX**) + tự nhận Tesseract tiếng Việt khi có.
- [x] AI suy luận cấu trúc thư mục **động** từ dữ liệu thực tế (không cứng nhắc), tái sử dụng thư mục hiện có, không đụng cấu trúc bên trong dự án lập trình/Git/Cloud, đặt tên tệp từ nội dung thực giữ nguyên đuôi file, xem trước Trước → Sau và tùy chỉnh quy tắc đặt tên.
- [x] Tìm kiếm ngữ nghĩa lai **FAISS IndexFlatIP + SQLite FTS5** (hỗ trợ tiếng Việt có dấu & không dấu).
- [x] Trợ lý AI hội thoại tiếng Việt hiểu ngữ cảnh, trả về danh sách tệp tương tác và kế hoạch hành động cần người dùng duyệt (không bao giờ cho AI tự chạy lệnh shell).
- [x] Kiến trúc AI 3 tầng: Offline NLP (mặc định luôn chạy được), Ollama cục bộ (`localhost:11434`), và Gemini API tùy chọn (khóa mã hóa Windows DPAPI).

### Phân tích Dung lượng, File rác & Trùng lặp
- [x] Phát hiện trùng lặp **4 cấp độ**: Cấp 1 (kích thước) → Cấp 2 (partial hash) → Cấp 3 (SHA-256 streaming + đối chiếu byte + loại trừ hardlink cùng inode) → Cấp 4 (tài liệu tương tự, ảnh gần giống dHash, nhóm phiên bản, cùng tên khác nội dung) + hộp thoại **So sánh song song 2 tệp**.
- [x] Phát hiện file rác chuyên sâu 15 nhóm dấu hiệu, phân chia chuẩn **4 nhóm** (Đề xuất dọn dẹp / Cần xem xét / Có thể lưu trữ / Được bảo vệ), chống tính trùng dung lượng giữa Rác & Trùng lặp.
- [x] Phân tích dung lượng chuyên nghiệp: Ổ đĩa thực Windows, Treemap đi sâu từng thư mục, Top 10 tệp & thư mục lớn nhất, cảnh báo thư mục tăng dung lượng bất thường, chuỗi thời gian & dự báo xu hướng đầy ổ đĩa.

### Tự động hóa, Học thói quen & Bảo vệ dữ liệu
- [x] Theo dõi thời gian thực bằng Watchdog, chờ tải hoàn tất & hết khóa tệp, 3 chế độ (Thủ công / Bán tự động mặc định / Tự động không tự xóa), bảo vệ CPU/RAM/Pin yếu, báo cáo tuần và tự khởi động HKCU không cần Admin.
- [x] Bộ nhớ AI tự học thói quen (`HabitLearner`): ghi nhớ sửa phân loại, phong cách đặt tên, tệp hay mở, tệp luôn giữ lại, kèm giao diện xem/thêm/sửa/xóa/đặt lại.
- [x] Cơ chế bảo vệ dữ liệu tuyệt đối: DPAPI cho bí mật, chặn vùng hệ thống/Cloud/Git, kiểm tra file đang bị khóa (`CreateFileW` 64-bit) & thay đổi trước thao tác, chuyển vào Windows Recycle Bin (dừng hẳn nếu thất bại, không fallback xóa vĩnh viễn), Nhật ký giao dịch nguyên tử + Undo/Redo + `RecoveryManager` phục hồi sau mất điện.
- [x] Đóng gói thành `GonAI.exe` và bộ cài đặt Windows `GonAI_Setup_1.0.0.exe`.

---

## 2. Giới hạn hiện tại & Hướng nâng cấp tiếp theo

1. **Giải nén/đọc danh sách tệp `.rar`**: Thư viện `rarfile` cần thêm tệp nhị phân `UnRAR.exe` (từ WinRAR/RARLab) trong `PATH` nếu muốn liệt kê đầy đủ tệp bên trong định dạng RAR5 độc quyền; nếu không có `UnRAR.exe`, phần mềm xử lý an toàn không gây lỗi và vẫn lập chỉ mục đầy đủ `.zip`, `.7z`, `.tar`, `.gz`.
2. **Phát hiện video tương đồng sâu (Cấp 4)**: Hiện phân tích metadata/trùng lặp SHA-256/kích thước cho video; để so sánh khung hình video tương đồng (perceptual video fingerprint) cần cài thêm `ffmpeg` trong `PATH`.
3. **Định dạng cũ `.doc` / `.xls` / `.ppt` (Office 97–2003 nhị phân)**: Hỗ trợ đầy đủ chuẩn hiện đại `.docx`, `.xlsx`, `.pptx` (Office 2007+); định dạng OLE nhị phân cũ chỉ đọc metadata/tên file nhằm tránh phụ thuộc COM Automation của Microsoft Office hoặc rủi ro thực thi macro.
4. **Hoàn tác trực tiếp tệp đã đưa vào Windows Recycle Bin**: Khi người dùng chuyển tệp vào Thùng rác, Windows quản lý vị trí khôi phục nội bộ trong `$Recycle.Bin`; GỌN AI lưu nguyên nhật ký đường dẫn gốc ở màn hình **Thùng rác** kèm nút mở trực tiếp Windows Recycle Bin để khôi phục 1 chạm, trong khi mọi thao tác Di chuyển/Đổi tên/Sao chép hỗ trợ **Undo/Redo trực tiếp 1 chạm** ngay trong ứng dụng.
5. **Tốc độ OCR trên PDF scan lớn**: RapidOCR chạy trên CPU có thể mất ~0,4–1,2 giây mỗi trang scan; do đó mặc định giới hạn OCR tối đa 5 trang đầu tiên của mỗi PDF scan để giữ mượt hiệu năng quét nền.
6. **Phân tích ngữ nghĩa bằng mô hình ngôn ngữ lớn (LLM)**: Trên máy chưa cài Ollama, hệ thống vận hành bằng bộ Offline NLP + FAISS rất nhanh nhưng độ sâu suy luận ngôn ngữ tự nhiên sẽ tốt hơn nữa khi người dùng cài thêm Ollama (`qwen2.5:3b`).
