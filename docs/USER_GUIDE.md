# GỌN AI — Hướng dẫn Sử dụng

## 1. Bắt đầu nhanh trong 3 bước an toàn

1. **Thêm thư mục quản lý**: Nhấn nút **+ Thêm thư mục** trên thanh trên (hoặc phím tắt `Ctrl+O`), chọn thư mục bạn muốn GỌN AI phân tích (VD: `Downloads`, `Documents`, `HocTap`).
   - *Lưu ý*: GỌN AI tự động chặn thêm `C:\Windows`, `Program Files`, `ProgramData` và tự bảo vệ các thư mục đồng bộ đám mây (`OneDrive`, `Google Drive`, `Dropbox`) cũng như cấu trúc bên trong các dự án lập trình (`.git`, `package.json`, `pyproject.toml`, `pubspec.yaml`, `.sln`…).
   - *Muốn thử nghiệm trước?* Vào **Cài đặt → Không gian thử nghiệm Demo tách biệt** → nhấn **Tạo & Quét không gian Demo an toàn**.
2. **Chờ quét & đọc hiểu nền**: Theo dõi tiến độ ở góc trên bên phải. Bạn có thể bấm **Tạm dừng**, **Tiếp tục** hoặc **Hủy** bất kỳ lúc nào.
3. **Xem đề xuất và duyệt thực thi**: GỌN AI không bao giờ tự ý xóa vĩnh viễn hay ghi đè tệp. Mọi thay đổi đều có màn hình xem trước và nút **Hoàn tác (Undo)**.

---

## 2. Hướng dẫn 14 màn hình chức năng

1. **Tổng quan (Dashboard)**: Xem 9 chỉ số thực tế (dung lượng ổ đĩa, tổng tệp, tệp chưa phân loại, trùng lặp, rác, dung lượng đã giải phóng thực), 4 biểu đồ trực quan (loại tệp, từng ổ đĩa, Treemap, biến động thời gian), Top 10 tệp/thư mục lớn nhất và danh sách Đề xuất thông minh.
2. **Trình quản lý file**:
   - Chuyển nhanh giữa 3 chế độ hiển thị: **Danh sách** (Virtual Scrolling mượt với dữ liệu lớn), **Lưới**, **Cây thư mục**.
   - Mở nhiều tab (`Ctrl+T`), chia đôi hai khung duyệt song song (`Ctrl+\`), kéo thả tệp trực tiếp.
   - Lọc theo loại tệp, thời gian sửa đổi, dung lượng, đuôi mở rộng; sắp xếp theo tên/kích thước/ngày/loại.
   - Chuột phải lên tệp để mở menu: Mở tệp, Mở trong Windows Explorer, Đổi tên (`F2`), **Đổi tên hàng loạt**, Di chuyển, Sao chép, Đánh dấu yêu thích, Gắn thẻ màu, Chuyển vào Thùng rác (`Delete`).
3. **Sắp xếp thông minh**:
   - Chọn thư mục quản lý → nhấn **Phân tích & Đề xuất cấu trúc**.
   - Xem cây thư mục động AI tự suy luận (tái sử dụng thư mục phù hợp đã có, bảo vệ dự án lập trình) và bảng **Trước → Sau**.
   - **Nhấp đúp** trực tiếp vào cột *Thư mục đích* hoặc *Tên mới* nếu muốn chỉnh theo ý bạn — GỌN AI sẽ tự ghi nhớ phản hồi vào **Bộ nhớ AI** cho lần sau!
   - Nhấn **Áp dụng mục đã chọn** để thực thi an toàn qua Nhật ký giao dịch (có thể `Ctrl+Z` hoàn tác ngay).
4. **Trợ lý AI**:
   - Trò chuyện bằng tiếng Việt tự nhiên (VD: *"Tìm bản báo cáo hoàn chỉnh mới nhất"*, *"Kiểm tra xem máy tôi có file rác nào"*, *"Tôi muốn giải phóng khoảng 10 GB dung lượng"*…).
   - Nhấn vào từng tệp trả về để xem chi tiết trong Inspector hoặc mở Explorer.
   - Nếu Trợ lý lập ra kế hoạch hành động, kiểm tra kỹ rồi nhấn **Duyệt & Thực thi**.
5. **Tìm kiếm thông minh**: Tìm kiếm ngữ nghĩa kết hợp toàn văn FTS5 + vector FAISS, hỗ trợ tiếng Việt có dấu và không dấu; lọc thêm theo loại tệp và thẻ màu.
6. **Dọn dẹp hệ thống**:
   - Xem kết quả phân tích 4 nhóm minh bạch: **Nhóm 1 (Đề xuất dọn dẹp)**, **Nhóm 2 (Cần xem xét)**, **Nhóm 3 (Có thể lưu trữ)**, **Nhóm 4 (Được bảo vệ)**.
   - Nhấn **Bỏ qua & Giữ lại** nếu bạn không muốn GỌN AI gợi ý xóa một tệp nữa.
   - Nhấn **Dọn mục đã chọn (Thùng rác)** → kiểm tra bảng xác nhận → chuyển vào **Windows Recycle Bin**.
7. **File trùng lặp**:
   - 5 tab tách biệt rõ: **Trùng hoàn toàn (SHA-256)**, **Tài liệu tương tự**, **Ảnh gần giống**, **Các phiên bản khác nhau**, **Cùng tên khác nội dung**.
   - Nhấn **So sánh song song** để xem nội dung/diff/hình ảnh của 2 tệp cạnh nhau.
   - Nút **Chọn bản dư an toàn** chỉ chọn các bản thừa trong nhóm trùng hoàn toàn, luôn giữ lại ít nhất 1 bản chính và loại trừ hardlink.
8. **Phân tích dung lượng**: Bản đồ **Treemap** tương tác (nhấp đúp ô thư mục để đi sâu, nhấn *Lên cấp cha* để quay lại), bảng thư mục từ lớn tới nhỏ, cảnh báo thư mục tăng dung lượng đột biến và dự báo xu hướng đầy ổ đĩa.
9. **Tài liệu gần đây**: Gom nhóm theo Hôm nay / Hôm qua / Tuần này / Tháng này / Trước đó.
10. **Tệp yêu thích**: Lọc nhanh theo tệp gắn sao hoặc từng nhóm thẻ màu.
11. **Tự động hóa & Bộ nhớ AI**:
    - Chọn 1 trong 3 chế độ: **Thủ công**, **Bán tự động (Mặc định)**, hoặc **Tự động** (tuyệt đối không tự xóa).
    - Theo dõi trạng thái CPU, RAM, Pin (tự tạm dừng tác vụ nặng khi máy bận hoặc pin yếu <= 20%), tạo báo cáo tuần.
    - Chuyển sang tab **Quản lý Bộ nhớ AI** để xem, thêm, sửa, xóa hoặc đặt lại các quy tắc AI đã học.
12. **Lịch sử hoạt động**: Xem toàn bộ phiên giao dịch (đường dẫn cũ → đường dẫn mới), nhấn **Hoàn tác**, **Làm lại** hoặc **Kiểm tra phục hồi** sau sự cố mất điện.
13. **Thùng rác**: Xem nhật ký toàn bộ tệp đã chuyển vào Thùng rác cùng nút mở nhanh **Windows Recycle Bin** để khôi phục.
14. **Cài đặt**: Chuyển Sáng/Tối/Theo Windows, Mica, quản lý thư mục & loại trừ, kết nối Ollama cục bộ / Gemini API (mã hóa DPAPI), tùy chỉnh mẫu đặt tên, giới hạn CPU/luồng và chế độ Demo tách biệt.

---

## 3. Bảng phím tắt

| Phím tắt | Chức năng |
|---|---|
| `Ctrl+K` | Nhảy tới thanh tìm kiếm toàn cục |
| `Ctrl+O` | Thêm thư mục quản lý |
| `Ctrl+I` | Đóng/mở thanh Chi tiết tệp bên phải (Inspector) |
| `Ctrl+Z` / `Ctrl+Y` | Hoàn tác / Làm lại giao dịch gần nhất |
| `Ctrl+T` | Mở tab mới (trong Trình quản lý file) |
| `Ctrl+\` | Bật/tắt chia đôi cửa sổ (trong Trình quản lý file) |
| `F2` | Đổi tên tệp đang chọn |
| `F5` | Quét cập nhật nhanh |
| `Delete` | Chuyển tệp đang chọn vào Thùng rác Windows (có xác nhận) |
| `Alt+1` … `Alt+9` | Chuyển nhanh giữa các màn hình chính |
