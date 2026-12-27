"""SemanticSearchEngine — Tìm kiếm ngữ nghĩa đa ngôn ngữ kết hợp FAISS + TF-IDF/SVD tiếng Việt + SQLite FTS5."""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import os
import re
import threading
from typing import Any

import numpy as np

from gon_ai.ai.provider import strip_vietnamese_accents
from gon_ai.config.logging_setup import get_logger
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository

log = get_logger("ai.search")


@dataclass
class SearchHit:
    file_id: int
    path: str
    name: str
    category: str
    extension: str
    size_bytes: int
    mtime_ns: int
    score: float
    match_reason: str
    snippet: str = ""
    topic: str = ""
    project: str = ""
    title: str = ""
    is_favorite: bool = False
    color_tag: str = "none"


class SemanticSearchEngine:
    """Bộ máy tìm kiếm lai (Hybrid Semantic + Full-Text Search) cho tiếng Việt & tiếng Anh.

    Kiến trúc:
    1. Xây dựng không gian vector đa ngôn ngữ (word + char n-gram TF-IDF với song song bản có dấu & không dấu
       + nén chiều TruncatedSVD chuẩn hóa L2) -> lập chỉ mục thực bằng **FAISS IndexFlatIP** (fallback NumPy).
    2. Lưu cache vector vào bảng `file_embeddings`.
    3. Khi truy vấn ngôn ngữ tự nhiên: dung hợp kết quả bằng **Reciprocal Rank Fusion (RRF)** giữa
       SQLite FTS5 BM25 + FAISS Cosine Similarity + điểm khớp ngữ nghĩa tiêu đề/chủ đề/dự án.
    """

    MODEL_NAME = "gon-hybrid-tfidf-svd-v1"
    MAX_DIM = 128

    def __init__(self, db: DatabaseManager, repo: FileRepository) -> None:
        self.db = db
        self.repo = repo
        self._lock = threading.RLock()
        self._vectorizer = None
        self._svd = None
        self._faiss_index = None
        self._doc_ids: list[int] = []
        self._vectors: np.ndarray | None = None
        self._is_built = False

    def _compose_document_text(self, row: dict) -> str:
        name = row.get("name", "")
        title = row.get("ai_title", "") or ""
        topic = row.get("ai_topic", "") or ""
        project = row.get("ai_project", "") or ""
        subject = row.get("ai_subject", "") or ""
        summary = row.get("ai_summary", "") or ""
        raw_text = (row.get("extracted_text", "") or "")[:4000]
        try:
            kws = " ".join(json.loads(row.get("ai_keywords_json") or "[]"))
        except Exception:
            kws = ""
        # Lặp lại nhẹ các trường tiêu đề/dự án/chủ đề để tăng trọng số ngữ nghĩa
        combined = f"{name} {title} {title} {project} {project} {subject} {subject} {topic} {kws} {summary} {raw_text}"
        # Gắn thêm phiên bản không dấu để tìm tiếng Việt không dấu <-> có dấu cực chuẩn
        ascii_fold = strip_vietnamese_accents(combined[:2500])
        return f"{combined} {ascii_fold}"

    def rebuild_index(self) -> int:
        """Xây dựng lại chỉ mục vector FAISS từ toàn bộ tài liệu đã lập chỉ mục trong SQLite."""
        rows = self.db.query_all(
            """
            SELECT f.id, f.name, f.path, f.category,
                   COALESCE(fc.extracted_text, '') AS extracted_text,
                   COALESCE(fa.title, '') AS ai_title,
                   COALESCE(fa.summary, '') AS ai_summary,
                   COALESCE(fa.keywords_json, '[]') AS ai_keywords_json,
                   COALESCE(fa.topic, '') AS ai_topic,
                   COALESCE(fa.project, '') AS ai_project,
                   COALESCE(fa.subject, '') AS ai_subject
            FROM files f
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            WHERE f.is_missing = 0
            ORDER BY f.id ASC
            """
        )
        with self._lock:
            self._doc_ids = [int(r["id"]) for r in rows]
            if not rows:
                self._faiss_index = None
                self._vectors = None
                self._vectorizer = None
                self._svd = None
                self._is_built = True
                return 0

            corpus = [self._compose_document_text(r) for r in rows]
            from sklearn.decomposition import TruncatedSVD
            from sklearn.feature_extraction.text import TfidfVectorizer

            vec = TfidfVectorizer(
                analyzer="word",
                token_pattern=r"(?u)\b\w[\w#+.\-]{1,}\b",
                ngram_range=(1, 2),
                max_features=12000,
                sublinear_tf=True,
            )
            try:
                tfidf = vec.fit_transform(corpus)
            except ValueError:
                self._is_built = True
                return 0

            n_docs, n_feats = tfidf.shape
            if n_docs >= 4 and n_feats >= 4:
                dim = min(self.MAX_DIM, n_docs - 1, n_feats - 1)
                svd = TruncatedSVD(n_components=dim, random_state=42)
                dense = svd.fit_transform(tfidf).astype(np.float32)
            else:
                svd = None
                dense = tfidf.toarray().astype(np.float32)
                dim = dense.shape[1]

            # Chuẩn hóa L2 để tích vô hướng = Cosine Similarity
            norms = np.linalg.norm(dense, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            dense = np.ascontiguousarray(dense / norms, dtype=np.float32)

            self._vectorizer = vec
            self._svd = svd
            self._vectors = dense

            # Khởi tạo chỉ mục FAISS thực nếu faiss-cpu sẵn sàng
            try:
                import faiss
                index = faiss.IndexFlatIP(dim)
                index.add(dense)
                self._faiss_index = index
            except Exception as exc:
                log.debug("FAISS fallback to NumPy cosine: %s", exc)
                self._faiss_index = None

            # Lưu vector nén xuống SQLite để tái sử dụng / thống kê
            with self.db.transaction() as conn:
                conn.execute("DELETE FROM file_embeddings WHERE model_name = ?", (self.MODEL_NAME,))
                for fid, row_vec in zip(self._doc_ids, dense):
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO file_embeddings(file_id, model_name, dim, vector_blob)
                        VALUES (?, ?, ?, ?)
                        """,
                        (fid, self.MODEL_NAME, int(dim), row_vec.tobytes()),
                    )

            self._is_built = True
            return len(self._doc_ids)

    def _encode_query(self, query: str) -> np.ndarray | None:
        if self._vectorizer is None:
            return None
        q_norm = f"{query} {strip_vietnamese_accents(query)}"
        q_tfidf = self._vectorizer.transform([q_norm])
        if q_tfidf.nnz == 0:
            return None
        if self._svd is not None:
            q_vec = self._svd.transform(q_tfidf).astype(np.float32)
        else:
            q_vec = q_tfidf.toarray().astype(np.float32)
        norm = float(np.linalg.norm(q_vec))
        if norm == 0.0:
            return None
        return np.ascontiguousarray(q_vec / norm, dtype=np.float32)

    def search(
        self,
        query: str,
        *,
        category: str | None = None,
        extension: str | None = None,
        color_tag: str | None = None,
        min_size: int | None = None,
        max_size: int | None = None,
        limit: int = 50,
    ) -> list[SearchHit]:
        """Tìm kiếm tự nhiên tiếng Việt kết hợp FTS5 + FAISS Vector Similarity + bộ lọc."""
        q = (query or "").strip()
        if not q:
            return []

        if not self._is_built:
            self.rebuild_index()

        # 1. Lấy ứng viên từ SQLite FTS5
        fts_rows = self.repo.fts_search(q, limit=max(limit * 2, 80))
        rrf_scores: dict[int, float] = {}
        reasons: dict[int, list[str]] = {}
        snippets: dict[int, str] = {}

        for rank, r in enumerate(fts_rows, start=1):
            fid = int(r["id"])
            rrf_scores[fid] = rrf_scores.get(fid, 0.0) + 1.0 / (40.0 + rank)
            reasons.setdefault(fid, []).append("Khớp toàn văn FTS5")
            if r.get("snippet_text"):
                snippets[fid] = str(r["snippet_text"])

        # 2. Lấy ứng viên từ FAISS / Vector Cosine Similarity
        with self._lock:
            q_vec = self._encode_query(q)
            if q_vec is not None and self._doc_ids:
                top_k = min(len(self._doc_ids), max(limit * 2, 60))
                if self._faiss_index is not None:
                    scores, indices = self._faiss_index.search(q_vec, top_k)
                    pairs = [(int(indices[0][i]), float(scores[0][i])) for i in range(top_k) if indices[0][i] >= 0]
                elif self._vectors is not None:
                    sims = (self._vectors @ q_vec.T).ravel()
                    order = np.argsort(-sims)[:top_k]
                    pairs = [(int(idx), float(sims[idx])) for idx in order]
                else:
                    pairs = []

                for rank, (idx, sim) in enumerate(pairs, start=1):
                    if sim < 0.10:
                        continue
                    fid = self._doc_ids[idx]
                    rrf_scores[fid] = rrf_scores.get(fid, 0.0) + (1.2 * sim) / (30.0 + rank) + (sim * 0.04)
                    reasons.setdefault(fid, []).append(f"Ngữ nghĩa ({int(sim * 100)}%)")

        # 3. Bổ sung tìm kiếm mờ theo tên/đường dẫn không dấu nếu truy vấn rất ngắn hoặc đặc thù
        q_ascii = strip_vietnamese_accents(q)
        q_tokens = [t for t in re.split(r"\s+", q_ascii) if len(t) >= 2]
        if len(rrf_scores) < limit and q_tokens:
            all_meta = self.db.query_all(
                """
                SELECT f.id, f.name, f.path, COALESCE(fa.title,'') AS title,
                       COALESCE(fa.topic,'') AS topic, COALESCE(fa.project,'') AS project
                FROM files f
                LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
                WHERE f.is_missing = 0
                LIMIT 5000
                """
            )
            for m in all_meta:
                blob = strip_vietnamese_accents(f"{m['name']} {m['path']} {m['title']} {m['topic']} {m['project']}")
                matched = sum(1 for tok in q_tokens if tok in blob)
                if matched > 0:
                    fid = int(m["id"])
                    boost = 0.025 * (matched / len(q_tokens))
                    rrf_scores[fid] = rrf_scores.get(fid, 0.0) + boost
                    if fid not in reasons:
                        reasons[fid] = ["Khớp tên/chủ đề"]

        if not rrf_scores:
            return []

        # 4. Nạp thông tin đầy đủ & áp dụng bộ lọc
        top_ids = sorted(rrf_scores.keys(), key=lambda x: rrf_scores[x], reverse=True)[: limit * 3]
        placeholders = ",".join("?" for _ in top_ids)
        rows = self.db.query_all(
            f"""
            SELECT f.*, fa.title AS ai_title, fa.summary AS ai_summary,
                   fa.topic AS ai_topic, fa.project AS ai_project
            FROM files f
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            WHERE f.id IN ({placeholders}) AND f.is_missing = 0
            """,
            tuple(top_ids),
        )
        row_map = {int(r["id"]): r for r in rows}

        hits: list[SearchHit] = []
        max_raw = max(rrf_scores.values()) or 1.0
        for fid in top_ids:
            r = row_map.get(fid)
            if not r:
                continue
            if category and category != "all" and r["category"] != category:
                continue
            if extension:
                ext = extension.lower() if extension.startswith(".") else "." + extension.lower()
                if r["extension"] != ext:
                    continue
            if color_tag and color_tag != "all" and r["color_tag"] != color_tag:
                continue
            if min_size is not None and int(r["size_bytes"]) < min_size:
                continue
            if max_size is not None and int(r["size_bytes"]) > max_size:
                continue

            norm_score = min(round((rrf_scores[fid] / max_raw) * 100.0, 1), 99.9)
            snippet = snippets.get(fid) or (r.get("ai_summary") or "")[:180]
            hits.append(
                SearchHit(
                    file_id=fid,
                    path=r["path"],
                    name=r["name"],
                    category=r["category"],
                    extension=r["extension"],
                    size_bytes=int(r["size_bytes"]),
                    mtime_ns=int(r["mtime_ns"]),
                    score=norm_score,
                    match_reason=" · ".join(dict.fromkeys(reasons.get(fid, ["Liên quan"]))),
                    snippet=snippet,
                    topic=r.get("ai_topic") or "",
                    project=r.get("ai_project") or "",
                    title=r.get("ai_title") or r["name"],
                    is_favorite=bool(r["is_favorite"]),
                    color_tag=r.get("color_tag") or "none",
                )
            )
            if len(hits) >= limit:
                break

        return hits

    def find_similar_text_pairs(self, threshold: float = 0.78, max_pairs: int = 200) -> list[tuple[int, int, float]]:
        """Tìm các cặp tài liệu có nội dung văn bản tương đồng cao (phục vụ Trùng lặp Cấp 4)."""
        if not self._is_built:
            self.rebuild_index()
        with self._lock:
            if self._vectors is None or len(self._doc_ids) < 2:
                return []
            # Chỉ so sánh trên các file văn bản/tài liệu để tránh nhiễu từ ảnh trống text
            doc_rows = self.db.query_all(
                """
                SELECT f.id, LENGTH(COALESCE(fc.extracted_text, '')) AS tlen, f.sha256
                FROM files f
                LEFT JOIN file_contents fc ON fc.file_id = f.id
                WHERE f.is_missing = 0 AND f.category IN ('document', 'code', 'engineering')
                """
            )
            eligible = {int(r["id"]): (int(r["tlen"]), r["sha256"] or "") for r in doc_rows if int(r["tlen"]) >= 80}
            idxs = [i for i, fid in enumerate(self._doc_ids) if fid in eligible]
            if len(idxs) < 2:
                return []

            sub_vecs = self._vectors[idxs]
            sub_ids = [self._doc_ids[i] for i in idxs]
            n = len(sub_ids)
            pairs: list[tuple[int, int, float]] = []

            # Tính theo khối để tiết kiệm RAM nếu n lớn
            block = 256
            for i0 in range(0, n, block):
                i1 = min(i0 + block, n)
                sim_block = sub_vecs[i0:i1] @ sub_vecs.T
                for bi in range(i1 - i0):
                    gi = i0 + bi
                    fid_a = sub_ids[gi]
                    sha_a = eligible[fid_a][1]
                    row_sims = sim_block[bi]
                    for gj in range(gi + 1, n):
                        s = float(row_sims[gj])
                        if s >= threshold:
                            fid_b = sub_ids[gj]
                            sha_b = eligible[fid_b][1]
                            # Bỏ qua nếu đã trùng SHA-256 tuyệt đối (thuộc Cấp 3)
                            if sha_a and sha_b and sha_a == sha_b:
                                continue
                            pairs.append((fid_a, fid_b, round(min(s, 0.999), 3)))
                            if len(pairs) >= max_pairs:
                                return pairs
            return pairs
