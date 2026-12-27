# GỌN AI — Tài liệu Cơ sở dữ liệu (Database Design)

## 1. Công nghệ lưu trữ

- **Hệ quản trị**: SQLite 3 (tích hợp sẵn Python, không cần cài server ngoài, độ tin cậy cao).
- **Cấu hình tối ưu hiệu năng & an toàn**:
  - `PRAGMA journal_mode = WAL;` — Cho phép đọc song song khi ghi nền.
  - `PRAGMA synchronous = NORMAL;` — Cân bằng tốc độ ghi lô lớn và độ bền giao dịch.
  - `PRAGMA foreign_keys = ON;` — Đảm bảo toàn vẹn tham chiếu.
  - `PRAGMA temp_store = MEMORY;` — Tăng tốc sắp xếp và gom nhóm.
  - `PRAGMA mmap_size = 268435456;` — Memory-map 256 MB cho truy vấn lớn.
- **Tìm kiếm toàn văn**: Bảng ảo `files_fts` sử dụng **FTS5** với tokenizer `unicode61 remove_diacritics 2` hỗ trợ tìm tiếng Việt có dấu và không dấu.

---

## 2. Sơ đồ quan hệ bảng (ER Overview)

```
managed_roots (1) ──────< files (N) ────── (0..1) file_contents
                            │  │  │
                            │  │  ├────── (0..1) file_ai_analysis
                            │  │  ├────── (0..1) file_embeddings
                            │  │  ├──────< file_tags >────── tags
                            │  │  └──────< duplicate_members >── duplicate_groups
                            │  └─────────< junk_findings
                            └──────────── (FTS5) files_fts

transactions (1) ────────< transaction_items (N)
storage_snapshots (time-series per root/drive)
user_habits / learned_rules (AI Memory)
automation_rules & automation_events
scan_jobs (checkpoint & telemetry)
```

---

## 3. Chi tiết các bảng chính

### 3.1. `managed_roots` — Thư mục được người dùng cấp quyền quản lý
| Cột | Kiểu | Mô tả |
|---|---|---|
| `id` | INTEGER PK | Khóa chính |
| `path` | TEXT UNIQUE | Đường dẫn chuẩn hóa tuyệt đối |
| `display_name` | TEXT | Tên hiển thị |
| `enabled` | INTEGER | 1 = đang quản lý |
| `watch_enabled` | INTEGER | 1 = theo dõi thời gian thực |
| `automation_mode` | TEXT | `manual` / `semi_auto` / `auto` |
| `is_demo` | INTEGER | 1 = thư mục thử nghiệm riêng biệt |
| `last_scan_at` | TEXT | Thời điểm quét gần nhất (ISO-8601) |
| `created_at` | TEXT | Thời điểm thêm |

### 3.2. `files` — Chỉ mục file cốt lõi
| Cột | Kiểu | Mô tả |
|---|---|---|
| `id` | INTEGER PK | ID file |
| `root_id` | INTEGER FK | Tham chiếu `managed_roots(id)` |
| `path` | TEXT UNIQUE | Đường dẫn đầy đủ |
| `parent_dir` | TEXT | Thư mục cha (có index) |
| `name` | TEXT | Tên file đầy đủ |
| `stem` | TEXT | Tên không gồm phần mở rộng |
| `extension` | TEXT | Phần mở rộng viết thường (vd `.pdf`) |
| `category` | TEXT | Nhóm loại file (`document`, `image`, `video`, `audio`, `code`, `engineering`, `archive`, `installer`, `other`) |
| `size_bytes` | INTEGER | Kích thước tính bằng byte (có index) |
| `mtime_ns` | INTEGER | Thời gian sửa đổi chính xác tới nano giây (dùng cho Incremental Scan) |
| `ctime_ns` | INTEGER | Thời gian tạo |
| `atime_ns` | INTEGER | Thời gian truy cập gần nhất |
| `file_index` | TEXT | Định danh inode Windows (`st_dev:st_ino`) để nhận diện **hardlink** |
| `hardlink_count` | INTEGER | Số liên kết cứng (`st_nlink`) |
| `quick_hash` | TEXT | Hash nhanh từng phần (Cấp 2) |
| `sha256` | TEXT | Hash toàn phần SHA-256 (Cấp 3, có index) |
| `perceptual_hash` | TEXT | dHash 64-bit cho hình ảnh (Cấp 4) |
| `is_favorite` | INTEGER | Đánh dấu yêu thích |
| `color_tag` | TEXT | Thẻ màu (`none`, `teal`, `blue`, `amber`, `rose`, `violet`, `emerald`) |
| `is_classified` | INTEGER | 0 = chưa phân loại, 1 = đã phân loại |
| `is_protected` | INTEGER | 1 = nằm trong dự án lập trình / vùng bảo vệ |
| `is_missing` | INTEGER | Đánh dấu tạm trong quá trình quét gia tăng |
| `open_count` | INTEGER | Số lần người dùng mở file (học thói quen) |
| `last_opened_at` | TEXT | Lần mở gần nhất |
| `indexed_at` | TEXT | Thời điểm lập chỉ mục |

### 3.3. `file_contents` & `files_fts` — Nội dung trích xuất và FTS5
- `file_contents(file_id PK, extracted_text, ocr_used, metadata_json, content_hash, extracted_at, extract_status, error_message)`
- `files_fts` (Virtual FTS5): lập chỉ mục `name`, `path`, `title`, `summary`, `keywords`, `topic`, `project`, `subject`, `extracted_text` giúp tìm kiếm ngôn ngữ tự nhiên siêu nhanh ngay cả với hàng trăm nghìn tài liệu.

### 3.4. `file_ai_analysis` — Kết quả đọc hiểu AI
| Cột | Kiểu | Mô tả |
|---|---|---|
| `file_id` | INTEGER PK FK | Khóa ngoại tới `files` |
| `title` | TEXT | Tiêu đề trích xuất |
| `summary` | TEXT | Tóm tắt nội dung chính |
| `keywords_json` | TEXT | Mảng từ khóa JSON |
| `topic` | TEXT | Chủ đề chính |
| `project` | TEXT | Dự án liên quan |
| `subject` | TEXT | Môn học / lĩnh vực |
| `version_label` | TEXT | Phiên bản (vd `v2`, `final`, `2026-03`) |
| `doc_date` | TEXT | Ngày tài liệu phát hiện trong nội dung |
| `suggested_folder` | TEXT | Thư mục đích AI đề xuất |
| `suggested_name` | TEXT | Tên file AI đề xuất |
| `confidence` | REAL | Độ tin cậy `0.0..1.0` |
| `model_used` | TEXT | Mô hình đã phân tích (`offline-nlp`, `ollama:qwen2.5:3b`, `gemini:...`) |
| `analyzed_at` | TEXT | Thời điểm phân tích |

### 3.5. `file_embeddings` — Kho Vector cho Tìm kiếm Ngữ nghĩa
- Lưu vector chuẩn hóa dạng nhị phân `BLOB` (`float32`), tên không gian vector (`model_name`), chiều vector (`dim`), thời gian cập nhật. Khi kích hoạt FAISS, chỉ mục FAISS đồng bộ từ bảng này và lưu cache ra đĩa.

### 3.6. `duplicate_groups` & `duplicate_members` — Nhóm trùng lặp đa cấp
- `duplicate_groups(id, match_type, signature, total_size, reclaimable_bytes, member_count, created_at)`
  - `match_type`: `exact` (Cấp 3), `similar_doc` (Cấp 4), `similar_image` (Cấp 4), `version_cluster` (Cấp 4), `same_name_diff` (Cấp 4).
- `duplicate_members(group_id, file_id, similarity, is_recommended_keep, keep_reason, is_hardlink_shared)`.

### 3.7. `junk_findings` — Kết quả phân tích file rác 4 nhóm
- `junk_findings(id, file_id, target_path, is_dir, size_bytes, mtime_iso, tier, category, reason, confidence, risk_level, reclaimable_bytes, recommended_action, is_ignored, detected_at)`
  - `tier`: `1` (Đề xuất dọn dẹp), `2` (Cần xem xét), `3` (Có thể lưu trữ), `4` (Được bảo vệ).

### 3.8. `transactions` & `transaction_items` — Nhật ký giao dịch & Phục hồi
- `transactions(id, batch_type, description, status, total_items, completed_items, bytes_reclaimed, created_at, completed_at, undone_at)`
  - `status`: `PENDING`, `IN_PROGRESS`, `COMPLETED`, `PARTIAL_FAILED`, `UNDONE`, `RECOVERED`.
- `transaction_items(id, transaction_id, action, old_path, new_path, file_size, mtime_ns_before, sha256_before, status, error_message, executed_at)`
  - Hỗ trợ kiểm tra thay đổi trước khi thao tác, hoàn tác (`Undo`), làm lại (`Redo`) và khôi phục sau sự cố mất điện (`RecoveryManager`).

### 3.9. `storage_snapshots` — Chuỗi thời gian dung lượng
- `storage_snapshots(id, scope_key, total_bytes, used_bytes, free_bytes, indexed_files, reclaimed_cumulative, captured_at)`
- Phục vụ biểu đồ thay đổi dung lượng theo thời gian, phát hiện thư mục tăng trưởng bất thường và dự báo xu hướng đầy ổ đĩa (hồi quy tuyến tính khi có đủ điểm dữ liệu).

### 3.10. `learned_rules` — Bộ nhớ AI tự học thói quen
- `learned_rules(id, rule_type, pattern_key, target_value, weight, hit_count, source, enabled, updated_at)`
  - `rule_type`: `folder_preference`, `naming_style`, `classification_correction`, `never_delete`, `priority_folder`, `active_project`.
- Người dùng có thể xem, sửa, bật/tắt, xóa hoặc đặt lại toàn bộ trên giao diện.

---

## 4. Chỉ mục hiệu năng (Indexes)

- `idx_files_parent_dir ON files(parent_dir)`
- `idx_files_root_size ON files(root_id, size_bytes DESC)`
- `idx_files_size ON files(size_bytes)` (tăng tốc phát hiện trùng lặp Cấp 1)
- `idx_files_sha256 ON files(sha256)` (tăng tốc Cấp 3)
- `idx_files_category ON files(category)`
- `idx_files_mtime ON files(mtime_ns DESC)` (tài liệu gần đây)
- `idx_files_favorite ON files(is_favorite)`
- `idx_txn_items_txn ON transaction_items(transaction_id, id)`
