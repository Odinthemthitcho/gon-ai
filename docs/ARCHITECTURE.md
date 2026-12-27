# GỌN AI — Tài liệu Kiến trúc Hệ thống (System Architecture)

## 1. Mục tiêu kiến trúc

**GỌN AI** được thiết kế như một ứng dụng Desktop Windows bản địa (native desktop) theo kiến trúc phân lớp tách biệt rõ ràng (**Layered Modular Architecture**), đáp ứng đồng thời:
1. **An toàn dữ liệu tuyệt đối** (Safety-by-Design): Không xóa vĩnh viễn tự động, không đụng vùng hệ thống/cloud/dự án lập trình, mọi thao tác đều qua Transaction Journal và có khả năng Recovery sau mất điện.
2. **Hiệu năng cao & khả năng mở rộng**: Quét gia tăng (Incremental Scan), xử lý ngoài UI thread (`QThreadPool` / Worker), tính hash phân tầng theo khối 64KB–256KB, Virtual Scrolling cho bảng dữ liệu hàng trăm nghìn dòng.
3. **AI ưu tiên chạy cục bộ (Local-first AI)**: Hoạt động đầy đủ ngay cả khi ngoại tuyến (Offline Heuristic + Multilingual TF-IDF/Vector + OCR ONNX), nâng cao độ sâu ngữ nghĩa với **Ollama** chạy cục bộ, và tùy chọn **Gemini API** (khóa mã hóa bằng Windows DPAPI, chỉ gửi khi người dùng bật).

---

## 2. Sơ đồ kiến trúc tổng thể

```
+-------------------------------------------------------------------------+
|                        UI LAYER (PySide6 / Qt6)                         |
|  MainWindow | Sidebar (14 views) | Topbar | Right Inspector | SysTray   |
|  Design System (Mica/Dark/Light) | Custom QPainter Charts & Treemap     |
+------------------------------------+------------------------------------+
                                     | Signals / Slots (Async Workers)
+------------------------------------v------------------------------------+
|                         APPLICATION SERVICES                            |
|  FileIndexer  | SmartOrganizeEngine | ConversationalAssistant           |
|  StorageAnalyzer | DuplicateDetector | JunkDetector | AutomationEngine  |
|  HabitLearner (AI Memory)                                               |
+--------+---------------------------+---------------------------+--------+
         |                           |                           |
+--------v----------+    +-----------v-----------+    +----------v--------+
|    AI & SEARCH    |    |  DATA SAFETY & TXN    |    | EXTRACTION & IO   |
| AIProvider        |    | PermissionManager     |    | FileScanner       |
|  - Offline NLP    |    | FileGuard (Lock/Hash) |    | ContentExtractor  |
|  - Ollama Local   |    | TransactionManager    |    |  - PDF/Office/Img |
|  - Gemini (opt)   |    | RecoveryManager       |    |  - Code/CAD/LTSp. |
| SemanticIndex     |    | Windows DPAPI Secrets |    |  - Archives/Media |
|  - FAISS / NumPy  |    | Recycle Bin (Win32)   |    | OCREngine (ONNX)  |
+--------+----------+    +-----------+-----------+    +----------+--------+
         |                           |                           |
+--------v---------------------------v---------------------------v--------+
|                    PERSISTENCE LAYER (SQLite 3 + FTS5)                  |
|  WAL Mode | Indexed Metadata | FTS5 Full-Text | Vector Store | Txn Log  |
+-------------------------------------------------------------------------+
```

---

## 3. Phân rã Module chi tiết

| Module | Đường dẫn | Trách nhiệm chính |
|---|---|---|
| **Settings & Logging** | `gon_ai/config/` | Lưu cấu hình JSON có kiểm kiểu, mã hóa API key bằng Windows DPAPI (`crypt32.dll`), ghi log xoay vòng UTF-8. |
| **Database & Repos** | `gon_ai/db/` | Quản lý kết nối SQLite WAL, schema migration, FTS5 sync, truy vấn thống kê, lưu vector embedding và lịch sử dung lượng. |
| **Security & Permissions** | `gon_ai/security/` | Kiểm soát phạm vi thư mục được phép, chặn tuyệt đối Windows/System32/Program Files/ProgramData/Cloud Sync/Git/Dev project internals, phát hiện symlink/junction vượt phạm vi hoặc tạo vòng lặp, kiểm tra file bị khóa & thay đổi trước khi thao tác. |
| **Transactions & Recovery** | `gon_ai/transactions/` | Nhật ký giao dịch theo batch (`PENDING` → `IN_PROGRESS` → `COMPLETED`/`FAILED`/`UNDONE`), chuyển Recycle Bin an toàn không fallback xóa vĩnh viễn, xử lý trùng tên không ghi đè, Undo/Redo, tự phục hồi batch dang dở khi khởi động lại sau sập nguồn. |
| **Scanner & Indexer** | `gon_ai/core/scanner.py`, `indexer.py` | Quét đa luồng gia tăng (chỉ cập nhật file thay đổi `mtime_ns`/`size`), phát hiện hardlink (`st_ino`/`nlink`), hỗ trợ Pause/Resume/Cancel, giới hạn CPU/RAM/IO, cập nhật tiến trình + ETA. |
| **Content Extractor & OCR** | `gon_ai/core/extractor.py`, `ocr_engine.py` | Đọc nội dung thực tế từ DOCX, XLSX, PPTX, PDF (text + scan OCR), TXT/MD/CSV, PNG/JPG/WEBP (EXIF + OCR), mã nguồn, CAD/kỹ thuật, LTspice (`.asc`/`.asy`/`.plt`), metadata video/audio, danh sách nội dung ZIP/RAR/7Z. Không bao giờ thực thi macro/script. |
| **Storage Analyzer** | `gon_ai/core/storage_analyzer.py` | Thống kê ổ đĩa thực (`GetDiskFreeSpaceExW`), cấu trúc Treemap đệ quy đi sâu từng thư mục, Top 10 file/thư mục lớn nhất, phát hiện tăng trưởng dung lượng bất thường, lưu snapshot theo thời gian & dự báo xu hướng đầy ổ đĩa, chống tính trùng dung lượng đề xuất. |
| **Duplicate Detector** | `gon_ai/core/duplicate_detector.py` | 4 cấp độ: Cấp 1 (cùng kích thước) → Cấp 2 (hash mẫu đầu/giữa/cuối) → Cấp 3 (SHA-256 theo khối + đối chiếu byte + loại trừ hardlink cùng inode) → Cấp 4 (tương đồng văn bản cosine/Jaccard, ảnh gần giống dHash/pHash, gom nhóm phiên bản, cùng tên khác nội dung). Đề xuất bản giữ thông minh. |
| **Junk Detector** | `gon_ai/core/junk_detector.py` | Phân tích chuyên sâu 15+ nhóm rác và chia đúng 4 nhóm (Nhóm 1: Đề xuất dọn dẹp, Nhóm 2: Cần xem xét, Nhóm 3: Có thể lưu trữ, Nhóm 4: Được bảo vệ). Mỗi file có lý do, độ tin cậy, nguy cơ, dung lượng giải phóng thực và hành động đề xuất. |
| **AI Engine & Semantic Search** | `gon_ai/ai/` | Tự động suy luận cấu trúc thư mục động từ nội dung thực tế (gom cụm chủ đề/dự án/môn học, ưu tiên dùng lại thư mục hiện có, không đụng bên trong dự án code), đặt tên file có nghĩa bảo toàn đuôi file, tìm kiếm ngữ nghĩa đa ngôn ngữ (FAISS/NumPy + FTS5), Trợ lý chat tiếng Việt tạo ActionPlan có kiểm duyệt. |
| **Habit Learning & Automation** | `gon_ai/core/learning.py`, `automation.py` | Ghi nhớ thói quen đặt tên, sửa phân loại, thư mục ưu tiên, danh sách giữ lại; theo dõi thư mục realtime (Watchdog), chờ tải xong & hết khóa file, 3 chế độ (Thủ công / Bán tự động mặc định / Tự động có giới hạn), tạm dừng khi CPU cao hoặc laptop yếu pin, System Tray & khởi động cùng Windows. |
| **UI Layer** | `gon_ai/ui/` | 14 màn hình đầy đủ chức năng trên PySide6, Virtualized `QAbstractTableModel`, Custom `QPainter` charts & Treemap, Dark/Light/Windows theme sync, Windows 11 Mica/Dark titlebar. |

---

## 4. Kiến trúc đa luồng & Bảo vệ UI Thread

- **UI Thread (Qt Main Thread)**: Chỉ xử lý render giao diện, sự kiện người dùng và cập nhật model nhẹ.
- **Worker Pool (`QThreadPool`)**: Toàn bộ tác vụ quét ổ đĩa, trích xuất nội dung, OCR, băm SHA-256, phân tích rác/trùng lặp, tạo embedding, gọi Ollama/Gemini và thực thi giao dịch file chạy trong `CancellableWorker(QRunnable)` có `threading.Event` cho `pause` và `cancel`.
- **SQLite Concurrency**: Sử dụng chế độ `WAL` (`PRAGMA journal_mode=WAL`), `busy_timeout=15000`, `synchronous=NORMAL`, kết nối riêng theo thread giúp UI đọc mượt trong khi worker ghi theo lô (batch commit mỗi 200–500 bản ghi).

---

## 5. Khuyến nghị mô hình AI theo cấu hình máy thực tế

Khảo sát phần cứng máy phát triển:
- **OS**: Windows 11 Pro 64-bit (Build 26300)
- **CPU**: Intel Core i7-11850H (8 nhân / 16 luồng)
- **RAM**: 31.73 GB
- **GPU**: NVIDIA RTX A2000 Laptop GPU (4 GB VRAM) + Intel UHD Graphics

Với 4 GB VRAM và 32 GB RAM, cấu hình tối ưu cho AI cục bộ (Ollama):
- **Mô hình ngôn ngữ chính**: `qwen2.5:3b` (Q4_K_M ~1.9 GB VRAM — tiếng Việt rất tốt, chạy cực nhanh trên RTX A2000 4GB) hoặc `qwen2.5:7b` (chạy hybrid GPU+CPU với 32GB RAM khi cần chất lượng cao hơn).
- **Mô hình đa phương thức (ảnh/tài liệu)**: `qwen2.5vl:3b` hoặc `llava:7b` (tùy chọn).
- **Embedding cục bộ**: Hệ thống tích hợp sẵn **Hybrid Vietnamese-aware TF-IDF + SVD/FAISS Vector Engine** chạy tức thì không cần tải model ngoài, và hỗ trợ tự nâng cấp lên Ollama `bge-m3` / `nomic-embed-text` khi có sẵn.
