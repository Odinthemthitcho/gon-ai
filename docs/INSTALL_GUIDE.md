# GỌN AI — Hướng dẫn Cài đặt trên Windows

## 1. Yêu cầu hệ thống

| Thành phần | Tối thiểu | Khuyến nghị (chạy AI cục bộ Ollama) |
|---|---|---|
| Hệ điều hành | Windows 10 64-bit | Windows 11 64-bit (hỗ trợ Mica & đồng bộ Dark/Light) |
| CPU | 4 nhân x64 | Intel Core i5/i7 hoặc AMD Ryzen 5/7 (8 nhân trở lên) |
| RAM | 8 GB | 16–32 GB |
| Ổ cứng trống | 800 MB | 5 GB trở lên (nếu tải thêm mô hình Ollama cục bộ) |
| GPU | Không bắt buộc | NVIDIA VRAM >= 4 GB (tăng tốc Ollama cục bộ) |
| Quyền hệ thống | **Tài khoản người dùng thường** (không cần Administrator) | Tài khoản người dùng thường |

---

## 2. Cách 1 — Cài đặt bằng Bộ cài đặt Windows (Khuyến nghị)

1. Mở tệp bộ cài đặt: `dist\installer\GonAI_Setup_1.0.0.exe`.
2. Bộ cài đặt chạy ở chế độ **Per-user** (`PrivilegesRequired=lowest`) — cài gọn vào `%LOCALAPPDATA%\Programs\GonAI` và **không yêu cầu quyền Administrator**.
3. Chọn tùy chọn tạo biểu tượng trên Desktop (nếu muốn) → nhấn **Install**.
4. Nhấn **Finish** để khởi chạy **GỌN AI**.

> Để gỡ cài đặt sau này: mở **Windows Settings → Apps → Installed apps → GỌN AI → Uninstall** hoặc chọn **Gỡ cài đặt GỌN AI** trong Start Menu. Dữ liệu tệp cá nhân của bạn không bị ảnh hưởng.

---

## 3. Cách 2 — Chạy trực tiếp bản Portable (`GonAI.exe`)

1. Giải nén hoặc sao chép thư mục `dist\GonAI\` sang bất kỳ vị trí nào bạn muốn.
2. Nhấp đúp `dist\GonAI\GonAI.exe` để khởi chạy ngay.
3. Cơ sở dữ liệu chỉ mục và cấu hình được lưu an toàn tại `%LOCALAPPDATA%\GonAI\`.

---

## 4. Cách 3 — Chạy từ mã nguồn (dành cho lập trình viên)

### Bước 1: Chuẩn bị Python 3.12 (64-bit)
```powershell
winget install --id Python.Python.3.12 -e --scope user
```

### Bước 2: Tạo môi trường ảo và cài thư viện
```powershell
cd C:\Users\odinb\.gemini\antigravity\scratch\gon-ai
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### Bước 3: Khởi chạy ứng dụng
```powershell
.\.venv\Scripts\python.exe run.py
```

### Bước 4: Tự đóng gói lại thành EXE & Bộ cài đặt
```powershell
powershell -ExecutionPolicy Bypass -File .\packaging\build_release.ps1
```
Sản phẩm đầu ra:
- File thực thi: `dist\GonAI\GonAI.exe`
- Bộ cài đặt Windows (khi đã cài Inno Setup 6): `dist\installer\GonAI_Setup_1.0.0.exe`

---

## 5. Khởi chạy nền trên System Tray

Bạn có thể bật tự khởi động nền cùng Windows (dùng Registry người dùng `HKCU\...\Run`, không cần Administrator) ngay trong màn hình **Cài đặt → Hiệu suất & System Tray**, hoặc khởi chạy bằng tham số:
```powershell
GonAI.exe --minimized
```
