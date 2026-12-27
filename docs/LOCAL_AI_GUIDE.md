# GỌN AI — Hướng dẫn Tích hợp Mô hình AI Cục bộ (Ollama, OCR & Gemini API)

**GỌN AI** được thiết kế theo nguyên tắc **Local-first**: phần mềm hoạt động hoàn chỉnh ngay cả khi không cài mô hình LLM ngoài và không có mạng Internet nhờ bộ **Offline NLP + FAISS + RapidOCR ONNX** tích hợp sẵn.

Khi muốn nâng cao khả năng đọc hiểu sâu tài liệu tiếng Việt, tóm tắt báo cáo dài và phân loại ngữ cảnh phức tạp hoàn toàn bảo mật trên máy cá nhân, bạn có thể kích hoạt **Ollama cục bộ**.

---

## 1. Khuyến nghị mô hình theo cấu hình phần cứng

| Cấu hình máy | Mô hình văn bản khuyên dùng | Mô hình đa phương thức (Ảnh/Tài liệu) |
|---|---|---|
| Không có GPU rời, RAM 8–16 GB | `qwen2.5:1.5b` hoặc `qwen2.5:3b` | Dùng RapidOCR tích hợp sẵn |
| **GPU 4 GB VRAM + RAM 16–32 GB** *(cấu hình máy phát triển RTX A2000 4GB / 32GB RAM)* | **`qwen2.5:3b`** (chạy toàn bộ trên GPU, cực nhanh) hoặc `qwen2.5:7b` (hybrid) | **`qwen2.5vl:3b`** |
| GPU 8–12 GB VRAM trở lên | `qwen2.5:7b` hoặc `gemma3:12b` | `qwen2.5vl:7b` |

---

## 2. Cài đặt Ollama trên Windows (3 bước)

### Bước 1: Cài Ollama
Mở PowerShell và chạy:
```powershell
winget install --id Ollama.Ollama -e
```
(Hoặc tải trực tiếp từ trang chủ chính thức `https://ollama.com/download/windows`).

### Bước 2: Tải mô hình tiếng Việt gọn nhẹ
```powershell
ollama pull qwen2.5:3b
```
*(Tùy chọn cho ảnh/tài liệu đa phương thức)*:
```powershell
ollama pull qwen2.5vl:3b
```

### Bước 3: Kết nối trong GỌN AI
1. Mở **GỌN AI → Cài đặt → Mô hình AI Cục bộ**.
2. Để **Chế độ AI** là `Tự động (Ưu tiên Ollama cục bộ → Offline NLP)` hoặc `Ollama cục bộ`.
3. Kiểm tra **Ollama URL** là `http://127.0.0.1:11434` và **Model Ollama** là `qwen2.5:3b`.
4. Nhấn **Kiểm tra kết nối AI** → **Lưu cấu hình AI**.
5. Biểu tượng trạng thái AI trên thanh trên sẽ tự động chuyển sang `Ollama (qwen2.5:3b)`.

> **Tiết kiệm tài nguyên**: GỌN AI chỉ gọi mô hình Ollama theo cơ chế tải lười (*lazy-load*) khi thực sự cần phân tích sâu hoặc trò chuyện, và sẽ tự động chuyển về Offline NLP mượt mà nếu dịch vụ Ollama bị tắt.

---

## 3. Nâng cấp OCR tiếng Việt (Tùy chọn)

- Mặc định GỌN AI đã đóng gói sẵn **RapidOCR (ONNX Runtime)** chạy ngoại tuyến ngay lập tức cho hình ảnh PNG/JPG/WEBP và trang PDF scan.
- Nếu bạn thường xuyên xử lý tài liệu scan tiếng Việt có dấu dày đặc, có thể cài thêm **Tesseract OCR** cùng gói ngôn ngữ `vie`:
  ```powershell
  winget install --id UB-Mannheim.TesseractOCR -e
  ```
  Khi `tesseract` có trên `PATH` với dữ liệu `vie+eng`, `OCREngine` của GỌN AI sẽ tự động ưu tiên dùng Tesseract (`-l vie+eng`) và tự fallback về RapidOCR nếu cần.

---

## 4. Tích hợp Gemini API (Tùy chọn — Tắt mặc định)

GỌN AI **không bao giờ tự động đăng ký dịch vụ trả phí** và **không bao giờ tự gửi dữ liệu cá nhân lên Internet**. Nếu bạn muốn sử dụng khóa Gemini API cá nhân:

1. Vào **Cài đặt → Mô hình AI Cục bộ & Gemini API**.
2. Tích chọn **Cho phép dùng Gemini API** và tích xác nhận **Tôi đồng ý gửi đoạn trích văn bản cần phân tích tới Gemini API**.
3. Dán khóa API vào ô **Gemini API Key** → nhấn **Lưu cấu hình AI**.
4. Khóa được mã hóa tức thì bằng **Windows DPAPI (`CryptProtectData`)** gắn riêng với tài khoản Windows hiện tại trước khi ghi vào `settings.json` — tuyệt đối không tồn tại dạng văn bản thô trên ổ cứng.
