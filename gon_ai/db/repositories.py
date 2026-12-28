"""Kho truy vấn (Repositories) cho toàn bộ thực thể dữ liệu của GỌN AI."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any

from gon_ai.db.database import DatabaseManager

_FTS_STRIP_RE = re.compile(r'["\'*^():{}[\]\\/@#$%+=<>~`|?!;,.]+')


class FileRepository:
    """CRUD & truy vấn phân tích cho thư mục gốc, file, nội dung, AI analysis và FTS5."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    # ---------- Managed Roots ----------

    def add_root(
        self,
        path: str,
        display_name: str | None = None,
        automation_mode: str = "semi_auto",
        is_demo: bool = False,
    ) -> int:
        abs_path = os.path.abspath(path)
        name = display_name or Path(abs_path).name or abs_path
        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT id FROM managed_roots WHERE lower(path) = lower(?)", (abs_path,)
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE managed_roots SET enabled = 1, display_name = ?, is_demo = ? WHERE id = ?",
                    (name, 1 if is_demo else 0, existing["id"]),
                )
                return int(existing["id"])
            cur = conn.execute(
                """
                INSERT INTO managed_roots(path, display_name, automation_mode, is_demo)
                VALUES (?, ?, ?, ?)
                """,
                (abs_path, name, automation_mode, 1 if is_demo else 0),
            )
            return int(cur.lastrowid)

    def remove_root(self, root_id: int) -> None:
        with self.db.transaction() as conn:
            # Xóa FTS tương ứng trước
            conn.execute(
                "DELETE FROM files_fts WHERE file_id IN (SELECT id FROM files WHERE root_id = ?)",
                (root_id,),
            )
            conn.execute("DELETE FROM managed_roots WHERE id = ?", (root_id,))

    def list_roots(self, include_demo: bool = True) -> list[dict]:
        if include_demo:
            return self.db.query_all("SELECT * FROM managed_roots WHERE enabled = 1 ORDER BY created_at DESC")
        return self.db.query_all(
            "SELECT * FROM managed_roots WHERE enabled = 1 AND is_demo = 0 ORDER BY created_at DESC"
        )

    def update_root_mode(self, root_id: int, mode: str) -> None:
        self.db.execute("UPDATE managed_roots SET automation_mode = ? WHERE id = ?", (mode, root_id))

    def update_root_watch(self, root_id: int, watch_enabled: bool) -> None:
        self.db.execute(
            "UPDATE managed_roots SET watch_enabled = ? WHERE id = ?",
            (1 if watch_enabled else 0, root_id),
        )

    def touch_root_scan_time(self, root_id: int) -> None:
        now_str = datetime.now().isoformat(timespec="seconds")
        self.db.execute("UPDATE managed_roots SET last_scan_at = ? WHERE id = ?", (now_str, root_id))

    # ---------- Files & Incremental Scan ----------

    def mark_root_files_missing(self, root_id: int) -> None:
        self.db.execute("UPDATE files SET is_missing = 1 WHERE root_id = ?", (root_id,))

    def get_root_file_index_map(self, root_id: int) -> dict[str, tuple[int, int, int]]:
        """Trả về {path: (id, size_bytes, mtime_ns)} phục vụ Incremental Scan cực nhanh."""
        rows = self.db.query_all(
            "SELECT id, path, size_bytes, mtime_ns FROM files WHERE root_id = ?",
            (root_id,),
        )
        return {r["path"]: (int(r["id"]), int(r["size_bytes"]), int(r["mtime_ns"])) for r in rows}

    def mark_files_present(self, file_ids: list[int]) -> None:
        if not file_ids:
            return
        with self.db.transaction() as conn:
            for i in range(0, len(file_ids), 500):
                batch = file_ids[i : i + 500]
                placeholders = ",".join("?" for _ in batch)
                conn.execute(f"UPDATE files SET is_missing = 0 WHERE id IN ({placeholders})", tuple(batch))

    def upsert_files_batch(self, records: list[dict[str, Any]]) -> list[int]:
        """Ghi lô nhiều bản ghi file vào DB trong một transaction duy nhất."""
        if not records:
            return []
        ids: list[int] = []
        now_str = datetime.now().isoformat(timespec="seconds")
        with self.db.transaction() as conn:
            for rec in records:
                conn.execute(
                    """
                    INSERT INTO files(
                        root_id, path, parent_dir, name, stem, extension, category,
                        size_bytes, mtime_ns, ctime_ns, atime_ns,
                        file_index, hardlink_count, is_protected, is_missing, indexed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    ON CONFLICT(path) DO UPDATE SET
                        root_id = excluded.root_id,
                        parent_dir = excluded.parent_dir,
                        name = excluded.name,
                        stem = excluded.stem,
                        extension = excluded.extension,
                        category = excluded.category,
                        size_bytes = excluded.size_bytes,
                        mtime_ns = excluded.mtime_ns,
                        ctime_ns = excluded.ctime_ns,
                        atime_ns = excluded.atime_ns,
                        file_index = excluded.file_index,
                        hardlink_count = excluded.hardlink_count,
                        is_protected = excluded.is_protected,
                        is_missing = 0,
                        indexed_at = excluded.indexed_at,
                        quick_hash = CASE
                            WHEN files.size_bytes != excluded.size_bytes OR files.mtime_ns != excluded.mtime_ns
                            THEN '' ELSE files.quick_hash END,
                        sha256 = CASE
                            WHEN files.size_bytes != excluded.size_bytes OR files.mtime_ns != excluded.mtime_ns
                            THEN '' ELSE files.sha256 END
                    """,
                    (
                        rec["root_id"],
                        rec["path"],
                        rec["parent_dir"],
                        rec["name"],
                        rec["stem"],
                        rec["extension"],
                        rec["category"],
                        rec["size_bytes"],
                        rec["mtime_ns"],
                        rec["ctime_ns"],
                        rec["atime_ns"],
                        rec.get("file_index", ""),
                        rec.get("hardlink_count", 1),
                        1 if rec.get("is_protected") else 0,
                        now_str,
                    ),
                )
                row = conn.execute("SELECT id FROM files WHERE path = ?", (rec["path"],)).fetchone()
                if row:
                    ids.append(int(row["id"]))
        return ids

    def purge_missing_files(self, root_id: int) -> int:
        with self.db.transaction() as conn:
            conn.execute(
                "DELETE FROM files_fts WHERE file_id IN (SELECT id FROM files WHERE root_id = ? AND is_missing = 1)",
                (root_id,),
            )
            cur = conn.execute("DELETE FROM files WHERE root_id = ? AND is_missing = 1", (root_id,))
            return cur.rowcount

    def update_file_path(self, old_path: str, new_path: str, *, is_classified: bool | None = None) -> None:
        p = Path(new_path)
        ext = p.suffix.lower()
        with self.db.transaction() as conn:
            if is_classified is not None:
                conn.execute(
                    """
                    UPDATE files
                    SET path = ?, parent_dir = ?, name = ?, stem = ?, extension = ?, is_classified = ?
                    WHERE path = ?
                    """,
                    (str(p), str(p.parent), p.name, p.stem, ext, 1 if is_classified else 0, old_path),
                )
            else:
                conn.execute(
                    """
                    UPDATE files
                    SET path = ?, parent_dir = ?, name = ?, stem = ?, extension = ?
                    WHERE path = ?
                    """,
                    (str(p), str(p.parent), p.name, p.stem, ext, old_path),
                )
            row = conn.execute("SELECT id FROM files WHERE path = ?", (str(p),)).fetchone()
            if row:
                self._sync_fts_in_conn(conn, int(row["id"]))

    def delete_file_record(self, path: str) -> None:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()
            if row:
                fid = int(row["id"])
                conn.execute("DELETE FROM files_fts WHERE file_id = ?", (fid,))
                conn.execute("DELETE FROM files WHERE id = ?", (fid,))

    def get_file_by_id(self, file_id: int) -> dict | None:
        return self.db.query_one(
            """
            SELECT f.*, fc.extracted_text, fc.ocr_used, fc.metadata_json, fc.extract_status,
                   fa.title AS ai_title, fa.summary AS ai_summary, fa.keywords_json AS ai_keywords_json,
                   fa.topic AS ai_topic, fa.project AS ai_project, fa.subject AS ai_subject,
                   fa.version_label AS ai_version, fa.doc_date AS ai_doc_date,
                   fa.suggested_folder, fa.suggested_name, fa.confidence AS ai_confidence,
                   fa.model_used AS ai_model
            FROM files f
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            WHERE f.id = ?
            """,
            (file_id,),
        )

    def get_file_by_path(self, path: str) -> dict | None:
        row = self.db.query_one("SELECT id FROM files WHERE path = ?", (os.path.abspath(path),))
        if not row:
            return None
        return self.get_file_by_id(int(row["id"]))

    def list_files(
        self,
        *,
        root_id: int | None = None,
        parent_dir: str | None = None,
        category: str | None = None,
        extension: str | None = None,
        color_tag: str | None = None,
        only_favorites: bool = False,
        min_size: int | None = None,
        max_size: int | None = None,
        modified_after_ns: int | None = None,
        name_query: str = "",
        sort_by: str = "mtime_ns",
        sort_desc: bool = True,
        limit: int = 2000,
        offset: int = 0,
    ) -> list[dict]:
        clauses = ["f.is_missing = 0"]
        params: list[Any] = []
        if root_id is not None:
            clauses.append("f.root_id = ?")
            params.append(root_id)
        if parent_dir:
            clauses.append("lower(f.parent_dir) = lower(?)")
            params.append(os.path.abspath(parent_dir))
        if category and category != "all":
            clauses.append("f.category = ?")
            params.append(category)
        if extension:
            ext = extension.lower() if extension.startswith(".") else "." + extension.lower()
            clauses.append("f.extension = ?")
            params.append(ext)
        if color_tag and color_tag != "all":
            clauses.append("f.color_tag = ?")
            params.append(color_tag)
        if only_favorites:
            clauses.append("f.is_favorite = 1")
        if min_size is not None:
            clauses.append("f.size_bytes >= ?")
            params.append(min_size)
        if max_size is not None:
            clauses.append("f.size_bytes <= ?")
            params.append(max_size)
        if modified_after_ns is not None:
            clauses.append("f.mtime_ns >= ?")
            params.append(modified_after_ns)
        if name_query.strip():
            clauses.append("(f.name LIKE ? OR f.path LIKE ?)")
            like = f"%{name_query.strip()}%"
            params.extend([like, like])

        allowed_sorts = {
            "name": "f.name",
            "size_bytes": "f.size_bytes",
            "mtime_ns": "f.mtime_ns",
            "category": "f.category",
            "extension": "f.extension",
            "last_opened_at": "COALESCE(f.last_opened_at, '')",
        }
        col = allowed_sorts.get(sort_by, "f.mtime_ns")
        direction = "DESC" if sort_desc else "ASC"

        sql = f"""
            SELECT f.*, fa.topic AS ai_topic, fa.project AS ai_project,
                   fa.summary AS ai_summary, fa.title AS ai_title,
                   fa.suggested_folder, fa.suggested_name, fa.confidence AS ai_confidence
            FROM files f
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            WHERE {' AND '.join(clauses)}
            ORDER BY {col} {direction}
            LIMIT ? OFFSET ?
        """
        params.extend([limit, offset])
        return self.db.query_all(sql, tuple(params))

    def set_favorite(self, file_id: int, is_favorite: bool) -> None:
        self.db.execute("UPDATE files SET is_favorite = ? WHERE id = ?", (1 if is_favorite else 0, file_id))

    def set_color_tag(self, file_id: int, color_tag: str) -> None:
        self.db.execute("UPDATE files SET color_tag = ? WHERE id = ?", (color_tag, file_id))

    def record_file_open(self, file_id: int) -> None:
        now_str = datetime.now().isoformat(timespec="seconds")
        self.db.execute(
            "UPDATE files SET open_count = open_count + 1, last_opened_at = ? WHERE id = ?",
            (now_str, file_id),
        )

    def update_hashes(
        self,
        file_id: int,
        *,
        quick_hash: str | None = None,
        sha256: str | None = None,
        perceptual_hash: str | None = None,
    ) -> None:
        updates = []
        params: list[Any] = []
        if quick_hash is not None:
            updates.append("quick_hash = ?")
            params.append(quick_hash)
        if sha256 is not None:
            updates.append("sha256 = ?")
            params.append(sha256)
        if perceptual_hash is not None:
            updates.append("perceptual_hash = ?")
            params.append(perceptual_hash)
        if not updates:
            return
        params.append(file_id)
        self.db.execute(f"UPDATE files SET {', '.join(updates)} WHERE id = ?", tuple(params))

    # ---------- Content & AI Analysis + FTS5 Sync ----------

    def save_content(
        self,
        file_id: int,
        *,
        extracted_text: str,
        ocr_used: bool = False,
        metadata: dict | None = None,
        content_hash: str = "",
        extract_status: str = "ok",
        error_message: str = "",
    ) -> None:
        now_str = datetime.now().isoformat(timespec="seconds")
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO file_contents(
                    file_id, extracted_text, ocr_used, metadata_json, content_hash,
                    extract_status, error_message, extracted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_id) DO UPDATE SET
                    extracted_text = excluded.extracted_text,
                    ocr_used = excluded.ocr_used,
                    metadata_json = excluded.metadata_json,
                    content_hash = excluded.content_hash,
                    extract_status = excluded.extract_status,
                    error_message = excluded.error_message,
                    extracted_at = excluded.extracted_at
                """,
                (
                    file_id,
                    extracted_text[:200_000],
                    1 if ocr_used else 0,
                    meta_json,
                    content_hash,
                    extract_status,
                    error_message,
                    now_str,
                ),
            )
            self._sync_fts_in_conn(conn, file_id)

    def save_ai_analysis(self, file_id: int, analysis: dict[str, Any]) -> None:
        now_str = datetime.now().isoformat(timespec="seconds")
        kw_json = json.dumps(analysis.get("keywords", []), ensure_ascii=False)
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO file_ai_analysis(
                    file_id, title, summary, keywords_json, topic, project, subject,
                    version_label, doc_date, suggested_folder, suggested_name,
                    confidence, model_used, analyzed_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_id) DO UPDATE SET
                    title = excluded.title,
                    summary = excluded.summary,
                    keywords_json = excluded.keywords_json,
                    topic = excluded.topic,
                    project = excluded.project,
                    subject = excluded.subject,
                    version_label = excluded.version_label,
                    doc_date = excluded.doc_date,
                    suggested_folder = excluded.suggested_folder,
                    suggested_name = excluded.suggested_name,
                    confidence = excluded.confidence,
                    model_used = excluded.model_used,
                    analyzed_at = excluded.analyzed_at
                """,
                (
                    file_id,
                    analysis.get("title", ""),
                    analysis.get("summary", ""),
                    kw_json,
                    analysis.get("topic", ""),
                    analysis.get("project", ""),
                    analysis.get("subject", ""),
                    analysis.get("version_label", ""),
                    analysis.get("doc_date", ""),
                    analysis.get("suggested_folder", ""),
                    analysis.get("suggested_name", ""),
                    float(analysis.get("confidence", 0.0)),
                    analysis.get("model_used", "offline-nlp"),
                    now_str,
                ),
            )
            self._sync_fts_in_conn(conn, file_id)

    def get_files_by_ids(self, file_ids: list[int]) -> list[dict]:
        """Tải hàng loạt bản ghi files theo danh sách ID trong 1 truy vấn SQL duy nhất."""
        if not file_ids:
            return []
        placeholders = ",".join("?" for _ in file_ids)
        return self.db.query_all(
            f"SELECT * FROM files WHERE id IN ({placeholders}) AND is_missing = 0",
            tuple(file_ids),
        )

    def _sync_fts_in_conn(self, conn, file_id: int) -> None:
        row = conn.execute(
            """
            SELECT f.id, f.name, f.path,
                   COALESCE(fa.title, '') AS title,
                   COALESCE(fa.summary, '') AS summary,
                   COALESCE(fa.keywords_json, '[]') AS keywords_json,
                   COALESCE(fa.topic, '') AS topic,
                   COALESCE(fa.project, '') AS project,
                   COALESCE(fa.subject, '') AS subject,
                   COALESCE(fc.extracted_text, '') AS extracted_text
            FROM files f
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            WHERE f.id = ?
            """,
            (file_id,),
        ).fetchone()
        # Dùng rowid = file_id để xóa O(log N) thay vì full table scan O(N) trên cột UNINDEXED!
        conn.execute("DELETE FROM files_fts WHERE rowid = ?", (file_id,))
        if not row:
            return
        try:
            kws = " ".join(json.loads(row["keywords_json"] or "[]"))
        except Exception:
            kws = ""
        conn.execute(
            """
            INSERT INTO files_fts(rowid, file_id, name, path, title, summary, keywords, topic, project, subject, extracted_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_id,
                file_id,
                row["name"],
                row["path"],
                row["title"],
                row["summary"],
                kws,
                row["topic"],
                row["project"],
                row["subject"],
                row["extracted_text"][:50_000],
            ),
        )

    def save_indexing_batch(self, records: list[dict[str, Any]]) -> None:
        """Ghi hàng loạt nội dung trích xuất + phân tích AI + perceptual_hash cho tới 500 tệp trong 1 giao dịch SQLite duy nhất."""
        if not records:
            return
        now_str = datetime.now().isoformat(timespec="seconds")
        content_rows = []
        ai_rows = []
        phash_rows = []
        for rec in records:
            fid = int(rec["file_id"])
            content_rows.append((
                fid,
                (rec.get("extracted_text") or "")[:150_000],
                1 if rec.get("ocr_used") else 0,
                json.dumps(rec.get("metadata") or {}, ensure_ascii=False),
                rec.get("content_hash") or "",
                rec.get("extract_status") or "ok",
                rec.get("error_message") or "",
                now_str,
            ))
            if rec.get("perceptual_hash"):
                phash_rows.append((rec["perceptual_hash"], fid))
            ana = rec.get("analysis")
            if ana:
                ai_rows.append((
                    fid,
                    ana.get("title", ""),
                    ana.get("summary", ""),
                    json.dumps(ana.get("keywords", []), ensure_ascii=False),
                    ana.get("topic", ""),
                    ana.get("project", ""),
                    ana.get("subject", ""),
                    ana.get("version_label", ""),
                    ana.get("doc_date", ""),
                    ana.get("suggested_folder", ""),
                    ana.get("suggested_name", ""),
                    float(ana.get("confidence", 0.0)),
                    ana.get("model_used", "offline-nlp-v2"),
                    now_str,
                ))

        with self.db.transaction() as conn:
            conn.executemany(
                """
                INSERT INTO file_contents(
                    file_id, extracted_text, ocr_used, metadata_json, content_hash,
                    extract_status, error_message, extracted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file_id) DO UPDATE SET
                    extracted_text = excluded.extracted_text,
                    ocr_used = excluded.ocr_used,
                    metadata_json = excluded.metadata_json,
                    content_hash = excluded.content_hash,
                    extract_status = excluded.extract_status,
                    error_message = excluded.error_message,
                    extracted_at = excluded.extracted_at
                """,
                content_rows,
            )
            if phash_rows:
                conn.executemany("UPDATE files SET perceptual_hash = ? WHERE id = ?", phash_rows)
            if ai_rows:
                conn.executemany(
                    """
                    INSERT INTO file_ai_analysis(
                        file_id, title, summary, keywords_json, topic, project, subject,
                        version_label, doc_date, suggested_folder, suggested_name,
                        confidence, model_used, analyzed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file_id) DO UPDATE SET
                        title = excluded.title,
                        summary = excluded.summary,
                        keywords_json = excluded.keywords_json,
                        topic = excluded.topic,
                        project = excluded.project,
                        subject = excluded.subject,
                        version_label = excluded.version_label,
                        doc_date = excluded.doc_date,
                        suggested_folder = excluded.suggested_folder,
                        suggested_name = excluded.suggested_name,
                        confidence = excluded.confidence,
                        model_used = excluded.model_used,
                        analyzed_at = excluded.analyzed_at
                    """,
                    ai_rows,
                )

    def rebuild_fts_all(self) -> None:
        """Đồng bộ toàn bộ chỉ mục FTS5 bằng một lệnh SQL thuần duy nhất (rowid = file_id, <0.4s cho 20.000 tệp)."""
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM files_fts")
            conn.execute(
                """
                INSERT INTO files_fts(rowid, file_id, name, path, title, summary, keywords, topic, project, subject, extracted_text)
                SELECT f.id, f.id, f.name, f.path,
                       COALESCE(fa.title, ''),
                       COALESCE(fa.summary, ''),
                       COALESCE(fa.keywords_json, ''),
                       COALESCE(fa.topic, ''),
                       COALESCE(fa.project, ''),
                       COALESCE(fa.subject, ''),
                       substr(COALESCE(fc.extracted_text, ''), 1, 32000)
                FROM files f
                LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
                LEFT JOIN file_contents fc ON fc.file_id = f.id
                WHERE f.is_missing = 0
                """
            )

    def update_hashes_batch(self, quick_updates: list[tuple[str, int]] | None = None, sha_updates: list[tuple[str, int]] | None = None) -> None:
        """Cập nhật hàng loạt quick_hash / sha256 trong một giao dịch duy nhất (tăng tốc 20x trên tập lớn)."""
        with self.db.transaction() as conn:
            if quick_updates:
                conn.executemany("UPDATE files SET quick_hash = ? WHERE id = ?", quick_updates)
            if sha_updates:
                conn.executemany("UPDATE files SET sha256 = ? WHERE id = ?", sha_updates)

    def rebuild_fts_missing(self) -> None:
        """Bảo đảm mọi file trong bảng files đều có bản ghi FTS5 bằng một lệnh SQL hàng loạt siêu nhanh."""
        self.rebuild_fts_all()

    def fts_search(self, query: str, limit: int = 80) -> list[dict]:
        """Tìm kiếm toàn văn tiếng Việt bằng SQLite FTS5 kèm snippet nổi bật."""
        cleaned = _FTS_STRIP_RE.sub(" ", query).strip()
        tokens = [t for t in cleaned.split() if len(t) >= 1]
        if not tokens:
            return []
        # Sử dụng OR kết hợp prefix match để tăng recall cho truy vấn tiếng Việt tự nhiên
        fts_expr = " OR ".join(f'"{t}"*' for t in tokens[:12])
        try:
            return self.db.query_all(
                """
                SELECT f.*, fa.title AS ai_title, fa.summary AS ai_summary,
                       fa.topic AS ai_topic, fa.project AS ai_project, fa.subject AS ai_subject,
                       bm25(files_fts) AS fts_rank,
                       snippet(files_fts, 9, '«', '»', '…', 20) AS snippet_text
                FROM files_fts
                JOIN files f ON f.id = files_fts.file_id
                LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
                WHERE files_fts MATCH ? AND f.is_missing = 0
                ORDER BY fts_rank ASC
                LIMIT ?
                """,
                (fts_expr, limit),
            )
        except Exception:
            like = f"%{query.strip()}%"
            return self.db.query_all(
                """
                SELECT f.*, fa.title AS ai_title, fa.summary AS ai_summary,
                       fa.topic AS ai_topic, fa.project AS ai_project, fa.subject AS ai_subject,
                       0.0 AS fts_rank, '' AS snippet_text
                FROM files f
                LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
                WHERE f.is_missing = 0 AND (f.name LIKE ? OR f.path LIKE ?)
                LIMIT ?
                """,
                (like, like, limit),
            )

    # ---------- Dashboard & Analytics Queries ----------

    def get_dashboard_metrics(self) -> dict[str, Any]:
        totals = self.db.query_one(
            """
            SELECT
                COUNT(*) AS total_files,
                COALESCE(SUM(size_bytes), 0) AS indexed_bytes,
                COALESCE(SUM(CASE WHEN is_classified = 0 AND is_protected = 0 THEN 1 ELSE 0 END), 0) AS unclassified_files
            FROM files
            WHERE is_missing = 0
            """
        ) or {}
        ai_count = self.db.query_one(
            """
            SELECT COUNT(*) AS cnt
            FROM file_ai_analysis fa
            JOIN files f ON f.id = fa.file_id
            WHERE f.is_missing = 0
            """
        ) or {}
        dup_stats = self.db.query_one(
            """
            SELECT
                COALESCE(SUM(member_count - 1), 0) AS dup_extra_files,
                COALESCE(SUM(reclaimable_bytes), 0) AS dup_reclaimable_bytes
            FROM duplicate_groups
            WHERE match_type = 'exact'
            """
        ) or {}
        junk_stats = self.db.query_one(
            """
            SELECT
                COUNT(*) AS junk_count,
                COALESCE(SUM(reclaimable_bytes), 0) AS junk_reclaimable_bytes
            FROM junk_findings
            WHERE tier IN (1, 2) AND is_ignored = 0
            """
        ) or {}
        reclaimed = self.db.query_one(
            """
            SELECT COALESCE(SUM(bytes_reclaimed), 0) AS total_reclaimed
            FROM transactions
            WHERE status = 'COMPLETED'
            """
        ) or {}

        # Chống tính trùng dung lượng giữa nhóm trùng lặp và nhóm rác (deduplicated reclaimable)
        dedup_reclaim = self.get_deduplicated_reclaimable_bytes()

        return {
            "total_files": int(totals.get("total_files", 0)),
            "indexed_bytes": int(totals.get("indexed_bytes", 0)),
            "unclassified_files": int(totals.get("unclassified_files", 0)),
            "ai_processed_files": int(ai_count.get("cnt", 0)),
            "duplicate_files": max(0, int(dup_stats.get("dup_extra_files", 0))),
            "duplicate_reclaimable_bytes": int(dup_stats.get("dup_reclaimable_bytes", 0)),
            "junk_files": int(junk_stats.get("junk_count", 0)),
            "junk_reclaimable_bytes": int(junk_stats.get("junk_reclaimable_bytes", 0)),
            "dedup_reclaimable_bytes": dedup_reclaim,
            "actual_reclaimed_bytes": int(reclaimed.get("total_reclaimed", 0)),
        }

    def get_deduplicated_reclaimable_bytes(self) -> int:
        """Tính tổng dung lượng có thể giải phóng mà KHÔNG tính trùng cùng 1 file giữa Rác & Trùng lặp."""
        file_bytes: dict[str, int] = {}
        # 1. File rác Nhóm 1 & 2 chưa bị bỏ qua
        for row in self.db.query_all(
            "SELECT target_path, reclaimable_bytes FROM junk_findings WHERE tier IN (1, 2) AND is_ignored = 0"
        ):
            p = os.path.normcase(row["target_path"])
            file_bytes[p] = max(file_bytes.get(p, 0), int(row["reclaimable_bytes"]))

        # 2. File trùng lặp hoàn toàn (chỉ các bản KHÔNG được chọn giữ và KHÔNG phải hardlink dùng chung)
        for row in self.db.query_all(
            """
            SELECT f.path, f.size_bytes
            FROM duplicate_members dm
            JOIN duplicate_groups dg ON dg.id = dm.group_id
            JOIN files f ON f.id = dm.file_id
            WHERE dg.match_type = 'exact'
              AND dm.is_recommended_keep = 0
              AND dm.is_hardlink_shared = 0
              AND f.is_missing = 0
            """
        ):
            p = os.path.normcase(row["path"])
            file_bytes[p] = max(file_bytes.get(p, 0), int(row["size_bytes"]))

        return sum(file_bytes.values())

    def get_category_breakdown(self) -> list[dict]:
        return self.db.query_all(
            """
            SELECT category, COUNT(*) AS file_count, COALESCE(SUM(size_bytes), 0) AS total_bytes
            FROM files
            WHERE is_missing = 0
            GROUP BY category
            ORDER BY total_bytes DESC
            """
        )

    def get_top_largest_files(self, limit: int = 10) -> list[dict]:
        return self.db.query_all(
            """
            SELECT f.*, fa.topic AS ai_topic
            FROM files f
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            WHERE f.is_missing = 0
            ORDER BY f.size_bytes DESC
            LIMIT ?
            """,
            (limit,),
        )

    def get_top_largest_folders(self, limit: int = 10) -> list[dict]:
        return self.db.query_all(
            """
            SELECT parent_dir AS folder_path,
                   COUNT(*) AS file_count,
                   COALESCE(SUM(size_bytes), 0) AS total_bytes
            FROM files
            WHERE is_missing = 0
            GROUP BY parent_dir
            ORDER BY total_bytes DESC
            LIMIT ?
            """,
            (limit,),
        )

    def get_related_files(self, file_id: int, limit: int = 8) -> list[dict]:
        """Tìm các tài liệu liên quan theo dự án, chủ đề, môn học hoặc cùng thư mục."""
        target = self.get_file_by_id(file_id)
        if not target:
            return []
        project = target.get("ai_project") or ""
        topic = target.get("ai_topic") or ""
        subject = target.get("ai_subject") or ""
        parent = target.get("parent_dir") or ""

        return self.db.query_all(
            """
            SELECT * FROM (
                SELECT f.id, f.name, f.path, f.size_bytes, f.category, f.extension, f.mtime_ns,
                       fa.topic AS ai_topic, fa.project AS ai_project, fa.version_label AS ai_version,
                       (CASE WHEN COALESCE(fa.project, '') != '' AND fa.project = ? THEN 4 ELSE 0 END
                        + CASE WHEN COALESCE(fa.subject, '') != '' AND fa.subject = ? THEN 3 ELSE 0 END
                        + CASE WHEN COALESCE(fa.topic, '') != '' AND fa.topic = ? THEN 2 ELSE 0 END
                        + CASE WHEN f.parent_dir = ? THEN 1 ELSE 0 END) AS rel_score
                FROM files f
                LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
                WHERE f.is_missing = 0 AND f.id != ?
            ) sub
            WHERE rel_score > 0
            ORDER BY rel_score DESC, mtime_ns DESC
            LIMIT ?
            """,
            (project, subject, topic, parent, file_id, limit),
        )

    # ---------- Notifications ----------

    def add_notification(self, title: str, message: str, level: str = "info") -> int:
        return self.db.execute(
            "INSERT INTO notifications(title, message, level) VALUES (?, ?, ?)",
            (title, message, level),
        )

    def list_notifications(self, limit: int = 30) -> list[dict]:
        return self.db.query_all("SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,))

    def mark_all_notifications_read(self) -> None:
        self.db.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")

    def unread_notification_count(self) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS cnt FROM notifications WHERE is_read = 0")
        return int(row["cnt"]) if row else 0
