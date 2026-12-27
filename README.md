# GỌN AI — Trợ lý Quản lý Dữ liệu Cá nhân Thông minh & Linh thú Bé Gọn 2.0

<p align="center">
  <img src="docs/screenshots/pet_showcase.png" alt="Bé Gọn 2.0 — 6 biểu cảm hoạt ảnh 3D" width="880" />
</p>

**GỌN AI** là phần mềm desktop bản địa dành cho **Windows 10/11** (Python 3.12 · PySide6 · SQLite WAL + FTS5 · FAISS · RapidOCR · Multi-Cloud AI + Vision) giúp bạn **tự động đón lọc mọi tệp tải về**, đọc hiểu nội dung tài liệu & hình ảnh, đổi tên gọn gàng, sắp xếp cây thư mục động, tìm kiếm tiếng Việt ngữ nghĩa, lọc trùng lặp 4 cấp độ, dọn rác an toàn 4 nhóm và phân tích dung lượng ổ cứng bằng bản đồ Treemap — với cam kết **bảo vệ dữ liệu an toàn tuyệt đối**.

> **Tải bản cài đặt Windows ngay (không cần cài Python):** xem mục **[Releases v1.0.0](https://github.com/Odinthemthitcho/gon-ai/releases/tag/v1.0.0)** và tải tệp `GonAI_Setup_1.0.0.exe`.

---

## Giao diện thực tế (Obsidian Aurora & Jade Pearl)

| Chế độ Tối (Obsidian Aurora) | Chế độ Sáng (Jade Pearl) |
| :---: | :---: |
| ![GỌN AI Dark Dashboard](docs/screenshots/dark_dashboard.png) | ![GỌN AI Light Dashboard](docs/screenshots/light_dashboard.png) |

| Phân tích dung lượng Treemap | Cài đặt Multi-Cloud AI + Vision |
| :---: | :---: |
| ![GỌN AI Storage Treemap](docs/screenshots/dark_storage.png) | ![GỌN AI Cloud AI Settings](docs/screenshots/dark_settings.png) |

---

## Tính năng nổi bật

- **Linh thú Desktop nổi — Bé Gọn 2.0**:
  - Hoạt ảnh QPainter 30 FPS bóng mịn 3D, mắt theo chuột, ửng má hồng & thả tim khi vuốt ve, 6 biểu cảm theo trạng thái (Bình thường, Vui, Đang dọn dẹp, Tuần tra radar, Ngủ `zZ`, Kéo thả file).
  - **Cổng Lọc Tức Thì (`InstantGatekeeper`)**: tự động gác cổng `Downloads` & `GonAI_Inbox`, chờ tệp tải xong (`.crdownload`/`.part`), chặn trùng lặp SHA-256 ngay tại cửa, đọc hiểu nội dung & đưa thẳng vào đúng thư mục chỉ trong vài giây.
  - Hỗ trợ kéo thả trực tiếp tệp/thư mục lên người Bé Gọn hoặc chuột phải → *Send to → Bé Gọn lọc ngay*.
- **Não Multi-Cloud AI + Cloud Vision + Tự động dự phòng**:
  - Hỗ trợ **Google Gemini (`gemini-2.5-flash` / `gemini-3.5-flash-lite` / `gemini-3.8-flash` + Vision nhìn trực tiếp ảnh Zalo, biên lai chuyển khoản, chụp màn hình)** và các nhà cung cấp chuẩn OpenAI-Compatible (**Groq, OpenRouter, DeepSeek, OpenAI, Custom**).
  - **Auto-Fallback thông minh**: tự động chuyển sang model dự phòng khi gặp `HTTP 503` / `429` / `Timeout`, và fallback mượt về **Offline NLP v2 + k-NN + TF-IDF Cosine Clustering** khi ngoại tuyến.
  - Mọi API Key được mã hóa bằng **Windows DPAPI** (`CryptProtectData`), không bao giờ lưu văn bản thô.
- **14 màn hình đầy đủ & Trợ lý AI tiếng Việt**:
  - Tổng quan dữ liệu, Trình quản lý file (nhiều tab & chia đôi), **Sắp xếp thông minh bằng AI** (nút 1 chạm *AI tự sắp xếp ngay*, Cloud Vision nhìn ảnh, ô chỉ dẫn tiếng Việt & xem trước Trước/Sau), Trợ lý AI tiếng Việt, Tìm kiếm thông minh (FTS5 + FAISS không dấu/có dấu), **Dọn dẹp hệ thống bằng AI** (nút 1 chạm *AI tự quét & dọn an toàn* vào Recycle Bin, thẩm định 4 nhóm theo chỉ dẫn tiếng Việt), File trùng lặp 4 cấp (loại trừ NTFS hardlink), Phân tích dung lượng Treemap đi sâu, Tài liệu gần đây, Tệp yêu thích, Tự động hóa Watchdog, Lịch sử hoạt động (Undo/Redo + phục hồi mất điện), Thùng rác & Cài đặt.
- **An toàn dữ liệu tuyệt đối**:
  - Mọi thao tác dọn dẹp chỉ chuyển vào **Windows Recycle Bin** qua `send2trash` (tuyệt đối không xóa vĩnh viễn ngầm).
  - Tự động bảo vệ `C:\Windows`, `Program Files`, `ProgramData`, `Registry`, thư mục đồng bộ `OneDrive` / `Google Drive` và toàn bộ kho mã nguồn `.git`.
  - Chạy hoàn toàn ở quyền người dùng thường (không yêu cầu Administrator).

---

## Cài đặt & Chạy từ mã nguồn

### Cách 1: Cài trực tiếp bằng bộ cài Windows (Khuyên dùng)
1. Tải **`GonAI_Setup_1.0.0.exe`** tại [GitHub Releases v1.0.0](https://github.com/Odinthemthitcho/gon-ai/releases/tag/v1.0.0).
2. Chạy tệp cài đặt (cài vào `%LOCALAPPDATA%\Programs\GonAI`, không cần quyền Admin).
3. Mở **Cài đặt → Cloud AI Thông minh**, dán Gemini API Key miễn phí (từ [Google AI Studio](https://aistudio.google.com/apikey)) hoặc Groq Key → bấm **Lưu & Kích hoạt Cloud AI**.

### Cách 2: Chạy từ mã nguồn (Python 3.12)
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

### Chạy bộ kiểm thử tự động (29/29 tests)
```powershell
.\.venv\Scripts\python.exe -m pytest tests -v
```

### Tự đóng gói bộ cài Windows `.exe`
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_release.ps1
```

---

## Tài liệu kỹ thuật đầy đủ
- [Hướng dẫn cài đặt (Tiếng Việt)](docs/INSTALL_GUIDE.md)
- [Hướng dẫn sử dụng (14 màn hình & phím tắt)](docs/USER_GUIDE.md)
- [Kiến trúc hệ thống](docs/ARCHITECTURE.md)
- [Thiết kế cơ sở dữ liệu (SQLite WAL + FTS5)](docs/DATABASE.md)
- [Design System & UI/UX Specification](docs/DESIGN_SYSTEM.md)
- [Hướng dẫn tích hợp AI & OCR](docs/LOCAL_AI_GUIDE.md)
- [Báo cáo kiểm thử & benchmark 10.000 tệp](docs/TEST_REPORT.md)
- [Danh sách chức năng & giới hạn](docs/FEATURES_AND_LIMITATIONS.md)
