"""SmartOrganizeEngine v2 — Kết hợp Cloud AI đa nhà cung cấp (Gemini 2.5 + Vision / Groq / OpenRouter / DeepSeek / OpenAI) + Phân cụm TF-IDF Cosine + k-NN khớp thư mục có sẵn + HabitLearner."""

from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
from pathlib import Path
import re
from typing import Any, Callable

import numpy as np

from gon_ai.ai.provider import AIProviderManager, strip_vietnamese_accents
from gon_ai.config.settings import NamingRuleConfig
from gon_ai.constants import PARTIAL_DOWNLOAD_EXTS, TEMP_EXTS
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import sanitize_windows_filename
from gon_ai.security.permissions import PermissionManager

# Mẫu tên file chung chung / vô nghĩa cần AI đặt tên lại từ nội dung thực
_GENERIC_STEM_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"^document\s*(?:\(\d+\)|\d+)?$", re.IGNORECASE),
    re.compile(r"^new\s+microsoft\s+(?:word|excel|powerpoint)\s+.*$", re.IGNORECASE),
    re.compile(r"^presentation\s*(?:\(\d+\)|\d+)?$", re.IGNORECASE),
    re.compile(r"^book\s*(?:\(\d+\)|\d+)?$", re.IGNORECASE),
    re.compile(r"^untitled[\s_\-]*(?:\(\d+\)|\d+)?$", re.IGNORECASE),
    re.compile(r"^file[\s_\-]*(?:\(\d+\)|\d+)?$", re.IGNORECASE),
    re.compile(r"^download(?:ed)?[\s_\-]*(?:\(\d+\)|\d+)?$", re.IGNORECASE),
    re.compile(r"^\d{4,}$"),
    re.compile(r"^[0-9a-f]{8,}$", re.IGNORECASE),
    re.compile(r"^z\d{10,}_[0-9a-f]+$", re.IGNORECASE),
    re.compile(r"^(?:img|dsc|pxl|vid|scan|doc|capture|screenshot)[\s_\-]?\d{3,}$", re.IGNORECASE),
    re.compile(r"^copy\s+of\s+.+$", re.IGNORECASE),
)

_SUBROLE_SIGNALS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    ("Mạch mô phỏng LTspice", (".asc", ".asy", ".plt", ".cir", ".net"), ("ltspice", "schematic", "spice")),
    ("Thuyết trình", (".pptx", ".ppt", ".odp"), ("thuyet trinh", "slide", "presentation")),
    ("Dataset", (".csv", ".tsv", ".parquet", ".arff"), ("dataset", "du lieu mau", "training data")),
    ("Đề thi & Đáp án", (), ("de thi", "cuoi ky", "giua ky", "dap an", "kiem tra", "exam")),
    ("Bài tập", (), ("bai tap", "homework", "lab ", "thuc hanh", "assignment")),
    ("Giáo trình & Tham khảo", (), ("giao trinh", "tai lieu tham khao", "textbook", "chuong ", "bai giang", "lecture")),
    ("Báo cáo", (), ("bao cao", "report", "luan van", "do an", "tong ket")),
    ("Hình ảnh mô phỏng", (".png", ".jpg", ".jpeg", ".webp"), ("mo phong", "waveform", "bieu do", "plot", "simulation")),
    ("Mã nguồn", (".py", ".dart", ".cs", ".cpp", ".c", ".js", ".ts", ".java", ".ipynb"), ()),
]


@dataclass
class OrganizeProposalItem:
    file_id: int
    old_path: str
    new_path: str
    old_name: str
    new_name: str
    target_rel_folder: str
    reason: str
    confidence: float
    action: str  # "move", "rename", "move_and_rename", "keep"
    topic: str = ""
    size_bytes: int = 0
    mtime_ns: int = 0
    selected: bool = True


@dataclass
class OrganizePlan:
    root_path: str
    total_analyzed: int
    skipped_protected: int
    proposed_folders: list[str] = field(default_factory=list)
    reused_folders: list[str] = field(default_factory=list)
    items: list[OrganizeProposalItem] = field(default_factory=list)
    summary: str = ""
    model_used: str = "offline-nlp-v2"


@dataclass
class SingleFileDecision:
    rel_folder: str
    new_name: str
    confidence: float
    reason: str
    model_used: str
    reused_existing: bool = False


def is_generic_filename(stem: str) -> bool:
    s = stem.strip()
    if len(s) <= 2:
        return True
    return any(p.match(s) for p in _GENERIC_STEM_PATTERNS)


def _sanitize_rel_folder(raw_folder: str) -> str:
    """Làm sạch đường dẫn tương đối từ AI/LLM (chống '..' traversal, giới hạn <= 3 cấp, hợp lệ Windows)."""
    if not raw_folder:
        return "Tài liệu"
    cleaned = raw_folder.replace("/", "\\").strip(" \\.")
    parts = []
    for p in cleaned.split("\\"):
        seg = p.strip(" .")
        if not seg or seg in (".", "..") or ":" in seg:
            continue
        parts.append(sanitize_windows_filename(seg, max_length=48, fallback="Nhóm"))
        if len(parts) >= 3:
            break
    return os.path.join(*parts) if parts else "Tài liệu"


class SmartOrganizeEngine:
    """Bộ máy phân loại thông minh 3 tầng (HabitLearner → Cloud AI đa phương thức → Hybrid TF-IDF Clustering & k-NN Folder Match)."""

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        permissions: PermissionManager,
        ai_provider: AIProviderManager,
        naming_config: NamingRuleConfig | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.permissions = permissions
        self.ai_provider = ai_provider
        self.naming_config = naming_config or NamingRuleConfig()

    def _load_learned_folder_rules(self) -> dict[str, str]:
        rows = self.db.query_all(
            """
            SELECT pattern_key, target_value FROM learned_rules
            WHERE enabled = 1 AND rule_type IN ('classification_correction', 'folder_preference')
            ORDER BY weight DESC, hit_count DESC
            """
        )
        return {strip_vietnamese_accents(r["pattern_key"]): r["target_value"] for r in rows}

    def _load_learned_rules_pairs(self) -> list[tuple[str, str]]:
        rows = self.db.query_all(
            """
            SELECT pattern_key, target_value FROM learned_rules
            WHERE enabled = 1 AND rule_type IN ('classification_correction', 'folder_preference')
            ORDER BY weight DESC, hit_count DESC
            LIMIT 20
            """
        )
        return [(r["pattern_key"], r["target_value"]) for r in rows]

    def _discover_existing_folders(self, root_path: str) -> dict[str, str]:
        """Quét các thư mục cấp 1-2 đã tồn tại trong root (bỏ qua dự án code/ẩn) để ưu tiên tái sử dụng."""
        existing: dict[str, str] = {}
        root_p = Path(root_path)
        if not root_p.is_dir():
            return existing
        try:
            for d1 in root_p.iterdir():
                if not d1.is_dir() or d1.name.startswith("."):
                    continue
                in_dev, _ = self.permissions.is_inside_dev_project(d1)
                if in_dev:
                    continue
                rel1 = d1.name
                existing[strip_vietnamese_accents(rel1)] = rel1
                try:
                    for d2 in d1.iterdir():
                        if not d2.is_dir() or d2.name.startswith("."):
                            continue
                        rel2 = os.path.join(rel1, d2.name)
                        existing[strip_vietnamese_accents(d2.name)] = rel2
                        existing[strip_vietnamese_accents(rel2)] = rel2
                except OSError:
                    pass
        except OSError:
            pass
        return existing

    def _match_existing_folder(self, candidate: str, existing_map: dict[str, str]) -> tuple[str, bool]:
        cand_norm = strip_vietnamese_accents(candidate).strip()
        if cand_norm in existing_map:
            return existing_map[cand_norm], True
        # Kiểm tra khớp cấp cuối (VD: candidate='Học tập\\Toán rời rạc' và đã có sẵn thư mục 'Toán rời rạc')
        leaf = strip_vietnamese_accents(Path(candidate).name)
        if leaf and leaf in existing_map:
            return existing_map[leaf], True
        cand_tokens = set(cand_norm.replace("\\", " ").split())
        if len(cand_tokens) >= 2:
            for ex_norm, ex_rel in existing_map.items():
                ex_tokens = set(ex_norm.replace("\\", " ").split())
                if not ex_tokens:
                    continue
                overlap = len(cand_tokens & ex_tokens) / max(len(cand_tokens), len(ex_tokens))
                if overlap >= 0.7:
                    return ex_rel, True
        return candidate, False

    # ==================== k-NN KHỚP THƯ MỤC ĐÃ TỔ CHỨC BẰNG VECTOR TF-IDF ====================

    def match_nearest_existing_folder(self, file_row: dict, root_path: str, threshold: float = 0.36) -> tuple[str, float] | None:
        """So sánh nội dung tệp mới với tất cả các thư mục con đã có tài liệu trong root bằng Cosine TF-IDF."""
        root_abs = os.path.abspath(root_path)
        root_norm = os.path.normcase(root_abs)
        prefix = root_norm if root_norm.endswith(os.sep) else root_norm + os.sep

        rows = self.db.query_all(
            """
            SELECT f.id, f.parent_dir, f.name,
                   COALESCE(fa.title, '') AS title,
                   COALESCE(fa.topic, '') AS topic,
                   COALESCE(fc.extracted_text, '') AS extracted_text
            FROM files f
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            WHERE f.is_missing = 0 AND f.is_protected = 0
            LIMIT 2500
            """
        )

        folder_docs: dict[str, list[str]] = defaultdict(list)
        folder_rel_display: dict[str, str] = {}
        cur_fid = int(file_row.get("id") or -1)

        for r in rows:
            if int(r["id"]) == cur_fid:
                continue
            pdir = os.path.abspath(r["parent_dir"])
            pnorm = os.path.normcase(pdir)
            if not pnorm.startswith(prefix):
                continue
            rel = pdir[len(root_abs) :].lstrip("\\/")
            if not rel:
                continue
            low_rel = rel.lower()
            if low_rel in ("downloads_cu", "temp", "tmp", "new folder", "unsorted"):
                continue
            folder_rel_display[pnorm] = rel
            snippet = f"{rel} {r['name']} {r['title']} {r['topic']} {(r['extracted_text'] or '')[:600]}"
            folder_docs[pnorm].append(f"{snippet} {strip_vietnamese_accents(snippet)}")

        if not folder_docs:
            return None

        target_txt = (
            f"{file_row.get('name', '')} {file_row.get('ai_title') or ''} "
            f"{file_row.get('ai_topic') or ''} {(file_row.get('extracted_text') or '')[:1500]}"
        )
        target_txt = f"{target_txt} {strip_vietnamese_accents(target_txt)}"
        if len(target_txt.strip()) < 15:
            return None

        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
            from gon_ai.ai.provider import _STOPWORDS

            keys = list(folder_docs.keys())
            corpus = [" ".join(folder_docs[k])[:12000] for k in keys]
            corpus.append(target_txt)

            # 1. TF-IDF Cosine Similarity (rất mạnh khi có nhiều thư mục)
            vec = TfidfVectorizer(
                token_pattern=r"(?u)\b\w[\w#+.\-]{1,}\b",
                ngram_range=(1, 2),
                max_features=8000,
                sublinear_tf=True,
            )
            mat = vec.fit_transform(corpus)
            q_vec = mat[-1]
            f_mat = mat[:-1]
            tfidf_sims = (f_mat @ q_vec.T).toarray().ravel()

            # 2. Trọng số trùng khớp tập từ khóa thực (ổn định ngay cả khi mới chỉ có 1-2 thư mục)
            def _tokset(s: str) -> set[str]:
                return {
                    t for t in re.findall(r"[a-z0-9]{2,}", strip_vietnamese_accents(s))
                    if t not in _STOPWORDS and not t.isdigit()
                }

            q_toks = _tokset(target_txt)
            best_score = 0.0
            best_folder = ""
            for idx, k in enumerate(keys):
                sim_t = float(tfidf_sims[idx])
                f_toks = _tokset(corpus[idx])
                overlap = 0.0
                if len(q_toks) >= 3 and len(f_toks) >= 3:
                    inter = len(q_toks & f_toks)
                    if inter >= 3:
                        overlap = inter / min(len(q_toks), len(f_toks))
                # Dùng kết hợp: khi chỉ có 1-2 thư mục, overlap giúp không bị lệch IDF
                combined = max(sim_t, overlap * 0.85)
                if combined > best_score:
                    best_score = combined
                    best_folder = folder_rel_display[k]

            if best_score >= threshold and best_folder:
                return best_folder, round(min(best_score, 0.99), 3)
        except Exception:
            return None
        return None

    # ==================== PHÂN CỤM NGỮ NGHĨA KHÔNG GIÁM SÁT CHO TỆP CHƯA RÕ CHỦ ĐỀ ====================

    def _discover_unsupervised_clusters(self, generic_rows: list[dict]) -> dict[int, str]:
        """Dùng TF-IDF + Agglomerative Cosine Clustering tự tìm nhóm & đặt tên cụm cho các tệp chưa rơi vào nhóm rõ ràng."""
        if len(generic_rows) < 3:
            return {}
        docs: list[str] = []
        valid_rows: list[dict] = []
        for r in generic_rows:
            raw = f"{r.get('ai_title') or ''} {r.get('stem') or ''} {(r.get('extracted_text') or '')[:1400]}".strip()
            if len(raw) >= 25:
                valid_rows.append(r)
                docs.append(raw)
        if len(valid_rows) < 3:
            return {}

        try:
            from sklearn.cluster import AgglomerativeClustering
            from sklearn.feature_extraction.text import TfidfVectorizer

            vec = TfidfVectorizer(
                token_pattern=r"(?u)\b[A-Za-zÀ-ỹ][A-Za-zÀ-ỹ0-9]{2,}\b",
                ngram_range=(1, 2),
                max_features=4000,
                min_df=2,
                sublinear_tf=True,
            )
            X = vec.fit_transform(docs)
            if X.shape[1] < 2:
                return {}
            dense = X.toarray()
            norms = np.linalg.norm(dense, axis=1, keepdims=True)
            valid_mask = (norms.ravel() > 0)
            if int(valid_mask.sum()) < 3:
                return {}

            sub_dense = dense[valid_mask] / norms[valid_mask]
            sub_rows = [valid_rows[i] for i in range(len(valid_rows)) if valid_mask[i]]
            dist_mat = np.clip(1.0 - (sub_dense @ sub_dense.T), 0.0, 2.0)

            clustering = AgglomerativeClustering(
                n_clusters=None,
                metric="precomputed",
                linkage="average",
                distance_threshold=0.68,
            )
            labels = clustering.fit_predict(dist_mat)
            feat_names = vec.get_feature_names_out()

            by_cluster: dict[int, list[int]] = defaultdict(list)
            for idx, lbl in enumerate(labels):
                by_cluster[int(lbl)].append(idx)

            result: dict[int, str] = {}
            for lbl, idxs in by_cluster.items():
                if len(idxs) < 2:
                    continue
                centroid = sub_dense[idxs].mean(axis=0)
                top_indices = np.argsort(-centroid)[:6]
                # Ưu tiên cụm từ ghép 2 chữ (bigram) giàu nghĩa nhất để đặt tên thư mục cụm
                chosen_label = ""
                for ti in top_indices:
                    term = str(feat_names[ti]).strip()
                    if " " in term and len(term) >= 6:
                        chosen_label = term.title()
                        break
                if not chosen_label and len(top_indices) > 0:
                    words = [str(feat_names[ti]).title() for ti in top_indices[:2]]
                    chosen_label = " & ".join(words)
                if chosen_label:
                    clean_lbl = sanitize_windows_filename(chosen_label, max_length=42)
                    for idx in idxs:
                        result[int(sub_rows[idx]["id"])] = clean_lbl
            return result
        except Exception:
            return {}

    # ==================== ĐỀ XUẤT TÊN TỆP THÔNG MINH ====================

    def suggest_filename(self, file_row: dict, *, force_rename_all: bool = False) -> tuple[str, str]:
        old_name = file_row["name"]
        stem = file_row["stem"]
        ext = file_row["extension"]
        if self.naming_config.lowercase_extension:
            ext = ext.lower()

        generic = is_generic_filename(stem)
        if self.naming_config.preserve_meaningful_names and not generic and not force_rename_all:
            return old_name, "Giữ nguyên tên hiện tại (đã có ý nghĩa rõ ràng)"

        ai_title = (file_row.get("ai_title") or "").strip()
        ai_subject = (file_row.get("ai_subject") or "").strip()
        ai_project = (file_row.get("ai_project") or "").strip()
        ai_version = (file_row.get("ai_version") or "").strip()
        ai_date = (file_row.get("ai_doc_date") or "").strip()

        candidate_title = ai_title
        if not candidate_title or strip_vietnamese_accents(candidate_title) == strip_vietnamese_accents(stem):
            if ai_project and ai_subject:
                candidate_title = f"{ai_subject} - {ai_project}"
            elif ai_project:
                candidate_title = ai_project
            elif ai_subject:
                candidate_title = ai_subject
            else:
                return old_name, "Chưa đủ nội dung để đổi tên an toàn"

        if len(candidate_title.strip()) < 4 or is_generic_filename(candidate_title):
            return old_name, "Giữ nguyên tên gốc để bảo toàn ngữ cảnh"

        tpl = self.naming_config.template or "{title}"
        rendered = (
            tpl.replace("{title}", candidate_title)
            .replace("{project}", ai_project)
            .replace("{subject}", ai_subject)
            .replace("{topic}", file_row.get("ai_topic") or "")
            .replace("{version}", ai_version)
            .replace("{date}", ai_date)
        )
        rendered = re.sub(r"\s*[-_]\s*$", "", rendered).strip(" -_")
        rendered = re.sub(r"\s{2,}", " ", rendered)

        if self.naming_config.include_date_prefix:
            date_str = ai_date
            if not date_str and file_row.get("mtime_ns"):
                dt = datetime.fromtimestamp(int(file_row["mtime_ns"]) / 1e9)
                date_str = dt.strftime(self.naming_config.date_format)
            if date_str and not rendered.startswith(date_str):
                sep = self.naming_config.separator or " "
                rendered = f"{date_str}{sep}{rendered}"

        if ai_version and ai_version.lower() not in rendered.lower():
            rendered = f"{rendered} ({ai_version})"

        safe_stem = sanitize_windows_filename(rendered, max_length=self.naming_config.max_length, fallback=stem)
        new_name = f"{safe_stem}{ext}"
        if new_name == old_name:
            return old_name, "Tên đã chuẩn"
        return new_name, f"Đặt tên từ nội dung thực ({ai_title[:48]})"

    def _detect_subrole(self, file_row: dict) -> str:
        ext = (file_row.get("extension") or "").lower()
        norm = strip_vietnamese_accents(
            f"{file_row.get('name','')} {file_row.get('ai_title','')} {file_row.get('ai_summary','')[:300]}"
        )
        for label, exts, kws in _SUBROLE_SIGNALS:
            if ext in exts:
                return label
            if kws and any(k in norm for k in kws):
                return label
        return ""

    def _determine_domain_and_group(
        self,
        file_row: dict,
        learned_rules: dict[str, str],
    ) -> tuple[str, str, str, float, str]:
        """Xác định (nhóm_chính, nhóm_con, vai_trò, độ_tin_cậy, lý_do) kết hợp HabitLearner + Deep NLP v2."""
        name = file_row.get("name", "")
        title = file_row.get("ai_title") or ""
        topic = file_row.get("ai_topic") or ""
        project = file_row.get("ai_project") or ""
        subject = file_row.get("ai_subject") or ""
        category = file_row.get("category") or "other"
        summary = file_row.get("ai_summary") or ""
        conf = float(file_row.get("ai_confidence") or 0.65)

        searchable = strip_vietnamese_accents(f"{name} {title} {topic} {project} {subject} {summary[:400]}")

        # 1. Ưu tiên tuyệt đối các quy tắc đã học từ người dùng (HabitLearner)
        for pattern_norm, target_folder in learned_rules.items():
            if pattern_norm and pattern_norm in searchable:
                parts = [p for p in Path(target_folder).parts if p]
                top = parts[0] if parts else target_folder
                sub = os.path.join(*parts[1:]) if len(parts) > 1 else ""
                return top, sub, "", 0.96, f"Áp dụng quy tắc đã học từ bạn ('{pattern_norm}')"

        # 2. Chạy bộ chấm điểm đa lĩnh vực v2 trên nội dung thực
        meta = {}
        try:
            meta = json.loads(file_row.get("metadata_json") or "{}")
        except Exception:
            pass
        dom_v2, top_v2, score_v2 = self.ai_provider._score_domain_and_topic(
            file_name=name,
            stem=file_row.get("stem") or Path(name).stem,
            title=title,
            text=file_row.get("extracted_text") or summary,
            category=category,
            project=project,
            subject=subject,
            metadata=meta,
            file_path=file_row.get("path") or "",
        )
        role = self._detect_subrole(file_row) if dom_v2 in ("Học tập", "Dự án", "Công việc") else ""

        if score_v2 >= 2.5:
            clean_top = sanitize_windows_filename(dom_v2, max_length=45)
            clean_sub = sanitize_windows_filename(top_v2, max_length=52)
            return clean_top, clean_sub, role, max(conf, min(0.68 + score_v2 * 0.06, 0.94)), f"Nhận diện sâu: {clean_top} / {clean_sub}"

        if subject:
            sub_clean = sanitize_windows_filename(subject, max_length=52)
            return "Học tập", sub_clean, role, max(conf, 0.86), f"Phát hiện môn học: {sub_clean}"

        if project:
            proj_clean = sanitize_windows_filename(project, max_length=52)
            if any(w in searchable for w in ("do an", "luan van", "khoa luan", "hoc ky", "sinh vien", "ltspice")):
                return "Học tập", proj_clean, role, max(conf, 0.87), f"Phát hiện đồ án học tập: {proj_clean}"
            if category == "code" or any(w in searchable for w in ("flutter", "python", "csharp", "api", "app", "backend", "frontend")):
                return "Lập trình", proj_clean, role, max(conf, 0.87), f"Phát hiện dự án phần mềm: {proj_clean}"
            return "Dự án", proj_clean, role, max(conf, 0.84), f"Phát hiện dự án: {proj_clean}"

        clean_dom = sanitize_windows_filename(dom_v2, max_length=45)
        clean_sub = sanitize_windows_filename(top_v2, max_length=52)
        return clean_dom, clean_sub, role, max(conf, 0.68), f"Phân loại nội dung ({clean_dom} / {clean_sub})"

    # ==================== PHÂN LOẠI TỨC THÌ 1 TỆP (DÙNG CHO BÉ GỌN GATEKEEPER) ====================

    def classify_incoming_file(
        self,
        file_row: dict,
        root_path: str,
        *,
        rename_generic: bool = True,
        use_llm: bool = True,
    ) -> SingleFileDecision:
        """Quyết định thông minh nhất cho 1 tệp mới đi vào cổng Bé Gọn:
        HabitLearner -> k-NN Khớp thư mục có sẵn -> Ollama LLM cục bộ (nếu có) -> Deep NLP v2.
        """
        learned_map = self._load_learned_folder_rules()
        existing_map = self._discover_existing_folders(root_path)
        existing_list = sorted(set(existing_map.values()))

        # 1. Tính gợi ý sơ bộ từ Deep NLP v2 (+ HabitLearner)
        top, sub, role, conf, reason = self._determine_domain_and_group(file_row, learned_map)
        raw_rel = os.path.join(top, sub) if sub else top
        matched_rel, reused = self._match_existing_folder(raw_rel, existing_map)
        hint_name, rename_reason = self.suggest_filename(file_row) if rename_generic else (file_row["name"], "")

        # Nếu trúng quy tắc HabitLearner người dùng đã dạy trực tiếp -> tôn trọng tuyệt đối ngay lập tức!
        if conf >= 0.95 and reason.startswith("Áp dụng quy tắc đã học"):
            return SingleFileDecision(
                rel_folder=_sanitize_rel_folder(matched_rel),
                new_name=hint_name,
                confidence=conf,
                reason=reason,
                model_used="habit-memory",
                reused_existing=reused,
            )

        # 2. Thử k-NN Cosine khớp trực tiếp với các thư mục đã có tài liệu tương đồng trong root
        knn_match = self.match_nearest_existing_folder(file_row, root_path, threshold=0.32)
        if knn_match is not None:
            knn_folder, knn_sim = knn_match
            # Nếu khớp nội dung tốt (>= 0.45 hoặc >= 0.32 khi phân loại sơ bộ chưa chắc chắn) -> đưa thẳng vào thư mục có sẵn!
            if knn_sim >= 0.45 or (knn_sim >= 0.32 and conf < 0.80):
                matched_rel = knn_folder
                reused = True
                conf = max(conf, min(0.76 + knn_sim * 0.28, 0.95))
                reason = f"Nội dung tương đồng {int(knn_sim * 100)}% với thư mục '{knn_folder}'"

        # 3. Nếu có Cloud AI (Gemini / Groq / OpenRouter / DeepSeek / OpenAI) -> nhờ LLM + Vision suy luận sâu!
        if use_llm and self.ai_provider.has_live_llm():
            meta = {}
            try:
                meta = json.loads(file_row.get("metadata_json") or "{}")
            except Exception:
                pass
            llm_res = self.ai_provider.classify_single_file_llm(
                file_name=file_row["name"],
                extension=file_row["extension"],
                category=file_row["category"],
                extracted_text=file_row.get("extracted_text") or "",
                metadata=meta,
                existing_folders=existing_list,
                learned_rules=self._load_learned_rules_pairs(),
                offline_hint_folder=matched_rel,
                offline_hint_name=hint_name,
                file_path=file_row.get("path") or "",
            )
            if llm_res and llm_res.get("folder"):
                llm_folder = _sanitize_rel_folder(str(llm_res["folder"]))
                llm_folder, llm_reused = self._match_existing_folder(llm_folder, existing_map)
                llm_name = self._validate_llm_filename(file_row, str(llm_res.get("filename") or ""), rename_generic=rename_generic)
                llm_conf = min(max(float(llm_res.get("confidence", 0.88)), 0.55), 0.98)
                llm_reason = str(llm_res.get("reason") or f"AI suy luận: {llm_folder}")[:120]
                # Cập nhật lại bảng file_ai_analysis để Inspector & Tìm kiếm cũng hưởng kết quả thông minh từ LLM!
                self.repo.save_ai_analysis(
                    int(file_row["id"]),
                    {
                        "title": str(llm_res.get("title") or file_row.get("ai_title") or Path(llm_name).stem)[:140],
                        "summary": str(file_row.get("ai_summary") or llm_reason)[:300],
                        "keywords": json.loads(file_row.get("ai_keywords_json") or "[]"),
                        "topic": str(llm_res.get("topic") or Path(llm_folder).name)[:80],
                        "project": str(llm_res.get("project") or file_row.get("ai_project") or "")[:80],
                        "subject": str(llm_res.get("subject") or file_row.get("ai_subject") or "")[:80],
                        "version_label": file_row.get("ai_version") or "",
                        "doc_date": file_row.get("ai_doc_date") or "",
                        "suggested_folder": llm_folder,
                        "suggested_name": llm_name,
                        "confidence": llm_conf,
                        "model_used": llm_res.get("model_used", "cloud-ai"),
                    },
                )
                return SingleFileDecision(
                    rel_folder=llm_folder,
                    new_name=llm_name,
                    confidence=llm_conf,
                    reason=llm_reason,
                    model_used=str(llm_res.get("model_used", "cloud-ai")),
                    reused_existing=llm_reused,
                )

        return SingleFileDecision(
            rel_folder=_sanitize_rel_folder(matched_rel),
            new_name=hint_name,
            confidence=round(conf, 2),
            reason=reason,
            model_used="offline-nlp-v2",
            reused_existing=reused,
        )

    def _validate_llm_filename(self, file_row: dict, proposed: str, *, rename_generic: bool) -> str:
        """Bảo vệ an toàn tuyệt đối tên file do LLM đề xuất: luôn giữ đuôi file gốc & tôn trọng tên có nghĩa."""
        old_name = file_row["name"]
        orig_ext = file_row["extension"]
        if not rename_generic or not proposed.strip():
            return old_name
        if self.naming_config.preserve_meaningful_names and not is_generic_filename(file_row["stem"]):
            return old_name
        p_stem = Path(proposed.strip()).stem
        if len(p_stem) < 3 or is_generic_filename(p_stem):
            return old_name
        safe_stem = sanitize_windows_filename(p_stem, max_length=self.naming_config.max_length, fallback=file_row["stem"])
        ext = orig_ext.lower() if self.naming_config.lowercase_extension else orig_ext
        return f"{safe_stem}{ext}"

    # ==================== LẬP KẾ HOẠCH TỔ CHỨC TOÀN THƯ MỤC (CORPUS ARCHITECT) ====================

    def build_plan(
        self,
        root_id: int,
        *,
        rename_generic_files: bool = True,
        force_rename_all: bool = False,
        only_unclassified: bool = False,
        use_llm: bool = True,
        custom_instruction: str = "",
        on_progress: Callable[[str], None] | None = None,
    ) -> OrganizePlan:
        root_row = self.db.query_one("SELECT * FROM managed_roots WHERE id = ?", (root_id,))
        if not root_row:
            return OrganizePlan(root_path="", total_analyzed=0, skipped_protected=0, summary="Không tìm thấy thư mục gốc.")

        root_path = root_row["path"]
        rows = self.db.query_all(
            """
            SELECT f.*, fc.extracted_text, fc.metadata_json,
                   fa.title AS ai_title, fa.summary AS ai_summary,
                   fa.keywords_json AS ai_keywords_json, fa.topic AS ai_topic,
                   fa.project AS ai_project, fa.subject AS ai_subject,
                   fa.version_label AS ai_version, fa.doc_date AS ai_doc_date,
                   fa.confidence AS ai_confidence, fa.model_used AS ai_model
            FROM files f
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            LEFT JOIN file_ai_analysis fa ON fa.file_id = f.id
            WHERE f.root_id = ? AND f.is_missing = 0
            ORDER BY f.path ASC
            """,
            (root_id,),
        )

        existing_folders = self._discover_existing_folders(root_path)
        existing_list = sorted(set(existing_folders.values()))
        learned_rules = self._load_learned_folder_rules()
        learned_pairs = self._load_learned_rules_pairs()

        eligible: list[dict] = []
        skipped_protected = 0
        for r in rows:
            if only_unclassified and r["is_classified"]:
                continue
            # Không đưa tệp tạm, tệp tải dang dở, tệp 0-byte vô nghĩa vào cấu trúc thư mục tài liệu
            ext_low = (r.get("extension") or "").lower()
            name_low = (r.get("name") or "").lower()
            if ext_low in PARTIAL_DOWNLOAD_EXTS or ext_low in TEMP_EXTS or name_low.startswith("~$"):
                continue
            if int(r.get("size_bytes") or 0) == 0 and name_low not in ("__init__.py", ".gitkeep", ".env"):
                continue
            dec = self.permissions.check_mutation_access(r["path"])
            if not dec.allowed or r["is_protected"]:
                skipped_protected += 1
                continue
            eligible.append(r)

        if not eligible:
            return OrganizePlan(
                root_path=root_path,
                total_analyzed=0,
                skipped_protected=skipped_protected,
                summary="Không có tệp nào cần sắp xếp trong phạm vi an toàn.",
            )

        # Bước 1: Bảo đảm mỗi tệp có phân tích Deep Offline NLP v2
        for r in eligible:
            if not r.get("ai_title") or r.get("ai_model") == "offline-nlp":
                meta = {}
                try:
                    meta = json.loads(r.get("metadata_json") or "{}")
                except Exception:
                    pass
                und = self.ai_provider.analyze_document(
                    file_name=r["name"],
                    file_path=r["path"],
                    category=r["category"],
                    extracted_text=r.get("extracted_text") or "",
                    metadata=meta,
                    use_llm=False,
                )
                r["ai_title"] = und.title
                r["ai_summary"] = und.summary
                r["ai_topic"] = und.topic
                r["ai_project"] = und.project
                r["ai_subject"] = und.subject
                r["ai_version"] = und.version_label
                r["ai_doc_date"] = und.doc_date
                r["ai_confidence"] = und.confidence
                self.repo.save_ai_analysis(
                    int(r["id"]),
                    {
                        "title": und.title,
                        "summary": und.summary,
                        "keywords": und.keywords,
                        "topic": und.topic,
                        "project": und.project,
                        "subject": und.subject,
                        "version_label": und.version_label,
                        "doc_date": und.doc_date,
                        "confidence": und.confidence,
                        "model_used": und.model_used,
                    },
                )

        # Bước 2: Phân tích sơ bộ + phát hiện cụm ngữ nghĩa không giám sát cho các tệp rơi vào 'Tài liệu chung'
        prelim: list[list[Any]] = []
        generic_bucket: list[dict] = []
        for r in eligible:
            top, sub, role, conf, reason = self._determine_domain_and_group(r, learned_rules)
            if sub == "Tài liệu chung":
                generic_bucket.append(r)
            prelim.append([r, top, sub, role, conf, reason])

        # Phân cụm TF-IDF + Agglomerative Cosine trên các tài liệu chưa rõ chủ đề cố định!
        discovered_clusters = self._discover_unsupervised_clusters(generic_bucket)
        for row_entry in prelim:
            r = row_entry[0]
            fid = int(r["id"])
            if fid in discovered_clusters:
                row_entry[1] = "Tài liệu"
                row_entry[2] = discovered_clusters[fid]
                row_entry[4] = max(row_entry[4], 0.80)
                row_entry[5] = f"Phân cụm ngữ nghĩa tự động: {discovered_clusters[fid]}"

        # Bước 3: Tăng cường toàn diện bằng Cloud AI (Gemini 2.5 + Vision nhìn ảnh / Groq / OpenRouter / DeepSeek / OpenAI)!
        llm_overrides: dict[int, dict] = {}
        used_model_label = "Offline NLP v2 (Hybrid Clustering)"
        live_status = self.ai_provider.probe_status() if use_llm else None
        if use_llm and live_status and live_status.active_backend in ("gemini", "openai_compat"):
            vision_candidates: list[tuple[dict, str, str]] = []
            batch_payload: list[dict] = []

            for r, top, sub, role, conf, reason in prelim:
                # Tôn trọng tuyệt đối quy tắc người dùng đã trực tiếp dạy trong HabitLearner (trừ khi có yêu cầu tùy chỉnh mới)
                if not custom_instruction.strip() and conf >= 0.95 and reason.startswith("Áp dụng quy tắc đã học"):
                    continue
                hint_f = os.path.join(top, sub) if sub else top
                text_snip = (r.get("extracted_text") or r.get("ai_summary") or "").strip()
                # Ảnh -> đưa thẳng qua Cloud Vision để AI nhìn trực tiếp hình ảnh (biên lai, Zalo, chụp màn hình, sơ đồ)!
                if (
                    live_status.vision_available
                    and r["category"] == "image"
                    and os.path.isfile(r["path"])
                    and len(vision_candidates) < 16
                ):
                    vision_candidates.append((r, hint_f, r["name"]))
                    continue

                meta_str = ""
                if r.get("metadata_json"):
                    try:
                        m = json.loads(r["metadata_json"])
                        compact_m = {
                            k: v for k, v in m.items()
                            if k in ("title", "headings", "slide_titles", "sheets", "tool", "sample_entries")
                        }
                        if compact_m:
                            meta_str = json.dumps(compact_m, ensure_ascii=False)[:260]
                    except Exception:
                        pass

                rel_parent = ""
                try:
                    rp = os.path.relpath(os.path.dirname(r["path"]), root_path)
                    if rp not in (".", ""):
                        rel_parent = rp.replace("\\", "/")
                except Exception:
                    pass

                batch_payload.append({
                    "id": int(r["id"]),
                    "name": r["name"],
                    "ext": r["extension"],
                    "cat": r["category"],
                    "title": r.get("ai_title") or r["stem"],
                    "snippet": text_snip[:520],
                    "meta": meta_str,
                    "parent": rel_parent,
                    "hint_folder": hint_f,
                })

            vision_used_count = 0
            text_model_tag = ""

            # 3a. Cloud Vision song song cho hình ảnh (nhìn trực tiếp ảnh Zalo, biên lai, chụp màn hình, sơ đồ!)
            if vision_candidates:
                if on_progress:
                    on_progress(f"Cloud Vision ({live_status.label}) đang nhìn và đọc hiểu {len(vision_candidates)} hình ảnh…")

                def _classify_img(item: tuple[dict, str, str]) -> tuple[int, dict | None]:
                    row_i, h_folder, h_name = item
                    meta_i = {}
                    try:
                        meta_i = json.loads(row_i.get("metadata_json") or "{}")
                    except Exception:
                        pass
                    extra_txt = (row_i.get("extracted_text") or "").strip()
                    if custom_instruction.strip():
                        extra_txt = f"[Yêu cầu người dùng: {custom_instruction.strip()}]\n{extra_txt}"
                    res = self.ai_provider.classify_single_file_llm(
                        file_name=row_i["name"],
                        extension=row_i["extension"],
                        category="image",
                        extracted_text=extra_txt,
                        metadata=meta_i,
                        existing_folders=existing_list,
                        learned_rules=learned_pairs,
                        offline_hint_folder=h_folder,
                        offline_hint_name=h_name,
                        file_path=row_i["path"],
                    )
                    return int(row_i["id"]), res

                with ThreadPoolExecutor(max_workers=4) as pool:
                    futs = [pool.submit(_classify_img, vc) for vc in vision_candidates]
                    for fut in as_completed(futs):
                        try:
                            fid_i, res_i = fut.result()
                            if res_i and res_i.get("folder"):
                                llm_overrides[fid_i] = res_i
                                vision_used_count += 1
                                if not text_model_tag:
                                    text_model_tag = str(res_i.get("model_used") or live_status.label)
                        except Exception:
                            pass

            # 3b. Cloud AI Batch Architect cho toàn bộ tài liệu, mã nguồn, tệp nén, bộ cài (lô 20 tệp/lần)
            if batch_payload:
                chunk_sz = 20
                chunks = [batch_payload[i : i + chunk_sz] for i in range(0, min(len(batch_payload), 240), chunk_sz)]
                for c_idx, chunk in enumerate(chunks, start=1):
                    if on_progress:
                        on_progress(f"Cloud AI ({live_status.label}) đang đọc hiểu & thiết kế cấu trúc lô {c_idx}/{len(chunks)}…")
                    decisions, m_used = self.ai_provider.architect_batch_llm(
                        chunk,
                        existing_list,
                        learned_pairs,
                        custom_instruction=custom_instruction,
                    )
                    if decisions:
                        llm_overrides.update(decisions)
                        text_model_tag = m_used

            if llm_overrides:
                base_tag = text_model_tag or live_status.label
                if vision_used_count > 0 and "+vision" not in base_tag.lower():
                    used_model_label = f"Cloud AI ({base_tag} + Vision {vision_used_count} ảnh)"
                else:
                    used_model_label = f"Cloud AI ({base_tag})"

        # Đếm mật độ nhóm để chỉ tách thư mục vai trò cấp 3 khi nhóm cấp 2 có >= 4 tệp
        sub_counts: Counter[tuple[str, str]] = Counter()
        for r, top, sub, role, conf, reason in prelim:
            sub_counts[(top, sub)] += 1

        # Bước 4: Dựng kế hoạch Trước -> Sau chuẩn xác, chống xung đột tên
        proposals: list[OrganizeProposalItem] = []
        proposed_folders_set: set[str] = set()
        reused_folders_set: set[str] = set()
        used_dest_paths: set[str] = set()

        for r, top, sub, role, conf, reason in prelim:
            fid = int(r["id"])
            ov = llm_overrides.get(fid)
            if ov and ov.get("folder"):
                raw_rel = _sanitize_rel_folder(str(ov["folder"]))
                matched_rel, is_reused = self._match_existing_folder(raw_rel, existing_folders)
                new_name = self._validate_llm_filename(
                    r,
                    str(ov.get("filename") or ""),
                    rename_generic=(rename_generic_files or force_rename_all),
                )
                if new_name == r["name"] and (rename_generic_files or force_rename_all) and is_generic_filename(r["stem"]):
                    new_name, _ = self.suggest_filename(r, force_rename_all=force_rename_all)
                conf = min(max(float(ov.get("confidence", 0.90)), 0.60), 0.98)
                reason = str(ov.get("reason") or f"Cloud AI tổ chức vào '{matched_rel}'")[:120]
                # Lưu kết quả phân tích sâu từ Cloud AI ngược vào SQLite để Inspector & Tìm kiếm cũng hưởng lợi!
                try:
                    self.repo.save_ai_analysis(
                        fid,
                        {
                            "title": str(ov.get("title") or r.get("ai_title") or Path(new_name).stem)[:140],
                            "summary": str(r.get("ai_summary") or reason)[:300],
                            "keywords": json.loads(r.get("ai_keywords_json") or "[]"),
                            "topic": str(ov.get("topic") or Path(matched_rel).name)[:80],
                            "project": str(r.get("ai_project") or ""),
                            "subject": str(r.get("ai_subject") or ""),
                            "version_label": str(r.get("ai_version") or ""),
                            "doc_date": str(r.get("ai_doc_date") or ""),
                            "suggested_folder": matched_rel,
                            "suggested_name": new_name,
                            "confidence": conf,
                            "model_used": str(ov.get("model_used") or used_model_label),
                        },
                    )
                except Exception:
                    pass
            else:
                parts = [top]
                if sub:
                    parts.append(sub)
                    if role and sub_counts[(top, sub)] >= 4:
                        parts.append(role)
                raw_rel = _sanitize_rel_folder(os.path.join(*parts))
                matched_rel, is_reused = self._match_existing_folder(raw_rel, existing_folders)
                if not is_reused and sub:
                    m_sub, r_sub = self._match_existing_folder(sub, existing_folders)
                    if r_sub:
                        matched_rel = os.path.join(m_sub, role) if (role and len(parts) == 3) else m_sub
                        is_reused = True
                if rename_generic_files or force_rename_all:
                    new_name, rename_reason = self.suggest_filename(r, force_rename_all=force_rename_all)
                else:
                    new_name, rename_reason = r["name"], ""
                if new_name != r["name"] and rename_reason:
                    reason = f"{reason} · {rename_reason}"

            if is_reused:
                reused_folders_set.add(matched_rel)
            proposed_folders_set.add(matched_rel)

            dest_dir = os.path.join(root_path, matched_rel)
            cand_path = os.path.join(dest_dir, new_name)
            norm_cand = os.path.normcase(os.path.abspath(cand_path))
            if norm_cand in used_dest_paths:
                p_c = Path(cand_path)
                idx = 1
                while os.path.normcase(os.path.abspath(str(p_c.with_stem(f"{p_c.stem} ({idx})")))) in used_dest_paths:
                    idx += 1
                p_c = p_c.with_stem(f"{p_c.stem} ({idx})")
                cand_path = str(p_c)
                new_name = p_c.name
                norm_cand = os.path.normcase(os.path.abspath(cand_path))
            used_dest_paths.add(norm_cand)

            old_abs = os.path.abspath(r["path"])
            same_dir = os.path.normcase(os.path.dirname(old_abs)) == os.path.normcase(os.path.abspath(dest_dir))
            same_name = r["name"] == new_name

            if same_dir and same_name:
                action = "keep"
                full_reason = "Đã ở vị trí và tên tối ưu"
            elif same_dir and not same_name:
                action = "rename"
                full_reason = reason
            elif not same_dir and same_name:
                action = "move"
                full_reason = reason
            else:
                action = "move_and_rename"
                full_reason = reason

            proposals.append(
                OrganizeProposalItem(
                    file_id=fid,
                    old_path=old_abs,
                    new_path=os.path.abspath(cand_path),
                    old_name=r["name"],
                    new_name=new_name,
                    target_rel_folder=matched_rel,
                    reason=full_reason,
                    confidence=round(conf, 2),
                    action=action,
                    topic=r.get("ai_topic") or top,
                    size_bytes=int(r["size_bytes"]),
                    mtime_ns=int(r["mtime_ns"]),
                    selected=(action != "keep"),
                )
            )

        actionable = [p for p in proposals if p.action != "keep"]
        summary = (
            f"Đã phân tích {len(eligible)} tệp (bảo vệ nguyên vẹn {skipped_protected} tệp hệ thống/dự án). "
            f"Đề xuất tổ chức {len(actionable)} tệp vào {len(proposed_folders_set)} nhóm thư mục "
            f"(tái sử dụng {len(reused_folders_set)} thư mục hiện có)."
        )
        return OrganizePlan(
            root_path=root_path,
            total_analyzed=len(eligible),
            skipped_protected=skipped_protected,
            proposed_folders=sorted(proposed_folders_set),
            reused_folders=sorted(reused_folders_set),
            items=proposals,
            summary=summary,
            model_used=used_model_label,
        )
