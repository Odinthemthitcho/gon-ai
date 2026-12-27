# GỌN AI — Design System & UI/UX Specification

## 1. Triết lý thiết kế (Design Philosophy)

**GỌN AI** theo đuổi phong cách **Tối giản Kiến trúc (Architectural Calm Minimalism)** dành riêng cho Windows 11:
- **Rõ ràng trước tiên**: Dữ liệu file, đường dẫn, dung lượng và quyết định dọn dẹp phải đọc hiểu ngay trong 2 giây.
- **Tĩnh lặng & chuyên nghiệp**: Tham khảo nhịp độ bố cục của Linear, sự tập trung bàn phím của Raycast, không gian thoáng của Notion, chiều sâu chất liệu Windows 11 Fluent Mica và tính trực quan của Apple Finder — kết hợp thành bản sắc riêng **Ngọc Gọn (Calm Teal-Slate)**.
- **Không phô trương**: Không gradient lòe loẹt, không neon, không emoji thay icon, không nhồi nhét card bo góc đồng loạt, không có nút bấm giả.

---

## 2. Hệ thống màu sắc (Color Tokens)

### 2.1. Light Mode (Sáng — Thanh thoát & Sắc nét)
| Token | Hex | Vai trò |
|---|---|---|
| `bg.canvas` | `#F6F7F9` | Nền cửa sổ chính (hòa quyện Mica) |
| `bg.sidebar` | `#EFF1F5` | Thanh điều hướng trái |
| `bg.surface` | `#FFFFFF` | Bề mặt nội dung chính, bảng dữ liệu, panel |
| `bg.subtle` | `#F1F3F6` | Nền input, pill, header bảng, hover nhẹ |
| `bg.elevated` | `#FFFFFF` | Popover, menu chuột phải, hộp thoại |
| `border.subtle` | `#E4E7EC` | Đường kẻ mảnh phân vùng (`1px`) |
| `border.strong` | `#CBD2DC` | Viền input khi hover/focus nhẹ |
| `text.primary` | `#111827` | Tiêu đề, tên file, số liệu chính |
| `text.secondary` | `#4B5563` | Đường dẫn, metadata, nhãn phụ |
| `text.muted` | `#7C8594` | Placeholder, thời gian, chú thích |
| `accent.primary` | `#0F766E` | Màu nhận diện Ngọc Gọn — CTA chính, mục đang chọn |
| `accent.hover` | `#0D655E` | Trạng thái hover CTA |
| `accent.soft` | `#E6F4F1` | Nền pill / item đang active |
| `accent.text` | `#0B5C56` | Chữ trên nền `accent.soft` |
| `semantic.success` | `#15803D` / `#EAF7EE` | An toàn, hoàn tất, Nhóm 1 xác minh |
| `semantic.warning` | `#B45309` / `#FEF5E7` | Cần xem xét, Nhóm 2, cảnh báo dung lượng |
| `semantic.danger` | `#B91C1C` / `#FDECEC` | Lỗi, nguy cơ cao, thao tác xóa |
| `semantic.info` | `#1D4ED8` / `#EBF2FE` | Lưu trữ, Nhóm 3, gợi ý AI |

### 2.2. Dark Mode (Tối — Dịu mắt & Tương phản chuẩn)
| Token | Hex | Vai trò |
|---|---|---|
| `bg.canvas` | `#111317` | Nền cửa sổ chính (hòa quyện Mica Dark) |
| `bg.sidebar` | `#16191F` | Thanh điều hướng trái |
| `bg.surface` | `#1B1F27` | Bề mặt nội dung, bảng, thẻ |
| `bg.subtle` | `#232833` | Nền input, hover, header bảng |
| `bg.elevated` | `#262C38` | Popover, menu chuột phải, dialog |
| `border.subtle` | `#2A303D` | Đường kẻ mảnh phân vùng (`1px`) |
| `border.strong` | `#3B4354` | Viền input rõ hơn |
| `text.primary` | `#F3F4F6` | Nội dung chính |
| `text.secondary` | `#A5AEBE` | Metadata, nhãn phụ |
| `text.muted` | `#6F7889` | Chú thích, placeholder |
| `accent.primary` | `#14B8A6` | Màu nhận diện Ngọc Gọn (Dark) |
| `accent.hover` | `#2DD4BF` | Hover CTA |
| `accent.soft` | `#132E2D` | Nền item đang chọn |
| `accent.text` | `#5EEAD4` | Chữ trên nền `accent.soft` |
| `semantic.success` | `#4ADE80` / `#132B1E` | An toàn / Hoàn tất |
| `semantic.warning` | `#FBBF24` / `#2E2412` | Cần xem xét |
| `semantic.danger` | `#F87171` / `#33181A` | Lỗi / Nguy cơ |
| `semantic.info` | `#60A5FA` / `#17253B` | Lưu trữ / Thông tin |

### 2.3. Màu phân loại dữ liệu (Data Visualization Palette)
Tiết chế, đồng bộ độ bão hòa:
- Tài liệu (Documents): `#0F766E` / `#14B8A6`
- Hình ảnh (Images): `#2563EB` / `#60A5FA`
- Video: `#7C3AED` / `#A78BFA`
- Âm thanh (Audio): `#D97706` / `#FBBF24`
- Mã nguồn & Kỹ thuật (Code/CAD/LTspice): `#059669` / `#34D399`
- Nén & Cài đặt (Archives/Installers): `#DC2626` / `#F87171`
- Khác (Other): `#64748B` / `#94A3B8`

---

## 3. Typography (Hỗ trợ tiếng Việt chuẩn)

- **Font chính**: `"Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif` (render dấu tiếng Việt đầy đủ, sắc nét ở mọi DPI Windows 11).
- **Font monospace** (đường dẫn, hash SHA-256, mã nguồn): `"Cascadia Code", "Consolas", monospace`.

| Cấp độ | Size | Weight | Line-height | Ứng dụng |
|---|---|---|---|---|
| `display` | `22px` | `600` (SemiBold) | `28px` | Tiêu đề trang |
| `heading` | `16px` | `600` (SemiBold) | `22px` | Tiêu đề phân khu |
| `subheading` | `14px` | `600` (SemiBold) | `20px` | Tiêu đề thẻ, dialog |
| `body` | `13px` | `400` (Regular) | `19px` | Nội dung bảng, mô tả |
| `body-medium` | `13px` | `500` (Medium) | `19px` | Tên file, mục sidebar, nút |
| `caption` | `12px` | `400` (Regular) | `16px` | Đường dẫn phụ, ngày tháng |
| `micro` | `11px` | `500` (Medium) | `14px` | Nhãn nhóm sidebar, badge |
| `kpi` | `24px` | `700` (Bold) | `30px` | Số liệu thống kê Dashboard |

---

## 4. Spacing, Bo góc & Bố cục (Layout Grid)

- **Hệ lưới 4px**: `4, 8, 12, 16, 20, 24, 32px`.
- **Bo góc tiết chế**:
  - Nút, input, item menu: `6px`
  - Bảng, thẻ lớn, panel: `10px`
  - Badge / Pill trạng thái: `999px` (pill) hoặc `5px` (tag)
- **Kích thước vùng khung chính**:
  - Cửa sổ tối thiểu hỗ trợ mượt ở `1366x768` (minimum size `1120x680`).
  - **Sidebar trái**: cố định `228px` (có thể thu gọn `60px` nếu màn hình hẹp).
  - **Topbar**: cao `52px`, chứa Global Search (`Ctrl+K`), nút `+ Thêm thư mục`, trạng thái AI, trạng thái quét, trung tâm thông báo, nút Sáng/Tối.
  - **Khu vực nội dung chính**: padding `20px 24px`, khoảng cách giữa các phân khu `16px–20px`.
  - **Thanh Inspector bên phải**: rộng `320px`, đóng/mở linh hoạt (`Ctrl+I` hoặc nút trên topbar/toolbar).

---

## 5. Bộ Icon SVG Đồng Bộ

- Toàn bộ icon sử dụng đường nét SVG đơn sắc (`stroke-width: 1.7`, `stroke-linecap: round`, `stroke-linejoin: round`) trên khung `24x24`, tự đổi màu theo theme Light/Dark và trạng thái Active/Muted.
- Tuyệt đối **không dùng emoji** làm icon điều hướng hay nút bấm.

---

## 6. Trạng thái tương tác & Thành phần chuẩn

- **Hover**: chuyển nền nhẹ `bg.subtle`, không giật layout (border luôn giữ nguyên độ dày `1px`).
- **Focus**: viền `1.5px solid accent.primary`.
- **Loading / Skeleton**: hiển thị `SkeletonLoader` có nhịp thở dịu khi đang nạp/phân tích; tiến trình dài hiển thị thanh tiến độ, số file đã xử lý, tốc độ và ETA kèm nút Tạm dừng / Tiếp tục / Hủy.
- **Empty / No Results / Error States**: thành phần `StateBanner` có icon SVG, tiêu đề rõ nghĩa, mô tả ngắn và nút hành động thực tế (VD: "Chọn thư mục đầu tiên", "Xóa bộ lọc", "Thử lại").
- **Toast thông báo**: góc dưới phải, tự ẩn sau 4 giây, hỗ trợ nút hành động nhanh (VD: "Hoàn tác").
- **Phím tắt toàn cục**:
  - `Ctrl+K`: Tập trung thanh tìm kiếm toàn cục
  - `Ctrl+O`: Thêm thư mục quản lý
  - `Ctrl+I`: Đóng/mở thanh chi tiết bên phải
  - `Ctrl+Z` / `Ctrl+Y`: Hoàn tác / Làm lại giao dịch gần nhất
  - `Ctrl+T`: Mở tab mới (trong Trình quản lý file)
  - `Ctrl+\`: Bật/tắt chia đôi cửa sổ (trong Trình quản lý file)
  - `F2`: Đổi tên file đang chọn
  - `F5`: Quét cập nhật nhanh
  - `Delete`: Chuyển file đang chọn vào Thùng rác (có xác nhận)
  - `Alt+1..9`: Chuyển nhanh giữa các mục điều hướng chính
