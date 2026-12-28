"""FileIndexer — Điều phối quét gia tăng -> trích xuất nội dung + OCR -> phân tích AI -> chỉ mục FAISS."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import os
import time
from typing import Callable

from gon_ai.ai.embeddings import SemanticSearchEngine
from gon_ai.ai.provider import AIProviderManager
from gon_ai.config.logging_setup import get_logger
from gon_ai.config.settings import PerformanceConfig
from gon_ai.core.extractor import ContentExtractor, ExtractedContent
from gon_ai.core.scanner import FileScanner, ScanControl, ScanProgress, ScanSummary
from gon_ai.db.repositories import FileRepository

log = get_logger("indexer")


@dataclass
class IndexProgress:
    stage: str  # "scan", "extract", "embeddings", "done", "cancelled"
    current: int = 0
    total: int = 0
    message: str = ""
    files_per_sec: float = 0.0
    eta_sec: float | None = None


class FileIndexer:
    """Bộ máy lập chỉ mục Turbo Batch: trích xuất song song trong RAM, ghi SQLite theo lô 500 tệp & đồng bộ FTS5 1 lần duy nhất."""

    BULK_FAST_THRESHOLD = 80
    CHUNK_SIZE = 500

    def __init__(
        self,
        repo: FileRepository,
        scanner: FileScanner,
        extractor: ContentExtractor,
        ai_provider: AIProviderManager,
        search_engine: SemanticSearchEngine,
        perf: PerformanceConfig | None = None,
    ) -> None:
        self.repo = repo
        self.scanner = scanner
        self.extractor = extractor
        self.ai_provider = ai_provider
        self.search_engine = search_engine
        self.perf = perf or PerformanceConfig()

    def index_root(
        self,
        root_id: int,
        root_path: str,
        *,
        run_ocr: bool = True,
        use_llm: bool = False,
        control: ScanControl | None = None,
        on_progress: Callable[[IndexProgress], None] | None = None,
    ) -> ScanSummary:
        ctrl = control or ScanControl()

        def _on_scan_prog(sp: ScanProgress) -> None:
            if on_progress:
                on_progress(
                    IndexProgress(
                        stage="scan",
                        current=sp.scanned_files,
                        total=max(sp.scanned_files, 1),
                        message=f"Đang quét: {sp.scanned_files} tệp ({sp.new_or_updated} mới/thay đổi)",
                        files_per_sec=sp.files_per_sec,
                        eta_sec=sp.eta_sec,
                    )
                )

        summary = self.scanner.scan_root(root_id, root_path, control=ctrl, on_progress=_on_scan_prog)
        if summary.cancelled or ctrl.is_cancelled:
            if on_progress:
                on_progress(IndexProgress(stage="cancelled", message="Đã hủy quét."))
            return summary

        # Chỉ trích xuất nội dung cho các file mới/thay đổi hoặc chưa có bản ghi file_contents
        target_ids = list(dict.fromkeys(summary.changed_file_ids))
        missing_content_rows = self.repo.db.query_all(
            """
            SELECT f.id FROM files f
            LEFT JOIN file_contents fc ON fc.file_id = f.id
            WHERE f.root_id = ? AND f.is_missing = 0 AND fc.file_id IS NULL
            """,
            (root_id,),
        )
        seen_ids = set(target_ids)
        for row in missing_content_rows:
            fid = int(row["id"])
            if fid not in seen_ids:
                seen_ids.add(fid)
                target_ids.append(fid)

        total_extract = len(target_ids)
        if total_extract > 0:
            t0 = time.perf_counter()
            done_count = 0
            # Bật Turbo Fast Mode tự động cho tập lớn (> 80 tệp): tắt OCR CPU hàng loạt (đã có Cloud Vision & Gatekeeper lo ảnh mới)
            fast_mode = total_extract > self.BULK_FAST_THRESHOLD
            effective_ocr = run_ocr and not fast_mode
            cpu_cnt = os.cpu_count() or 8
            workers = max(2, min(max(self.perf.max_scan_workers, cpu_cnt), 12))

            def _extract_in_ram(frow: dict) -> dict | None:
                if not ctrl.wait_if_paused():
                    return None
                fid = int(frow["id"])
                # Tệp thuộc vùng dự án lập trình / Cloud bảo vệ trong quét lô lớn -> ghi metadata tức thì, không đọc sâu
                if fast_mode and frow.get("is_protected"):
                    ext_res = ExtractedContent(
                        text="",
                        metadata={"protected_fast_skip": True, "size_bytes": int(frow.get("size_bytes") or 0)},
                        status="ok",
                    )
                else:
                    ext_res = self.extractor.extract(
                        frow["path"],
                        run_ocr=effective_ocr,
                        fast_mode=fast_mode,
                    )

                und = self.ai_provider.analyze_document(
                    file_name=frow["name"],
                    file_path=frow["path"],
                    category=frow["category"],
                    extracted_text=ext_res.text,
                    metadata=ext_res.metadata,
                    use_llm=use_llm,
                )
                return {
                    "file_id": fid,
                    "extracted_text": ext_res.text,
                    "ocr_used": ext_res.ocr_used,
                    "metadata": ext_res.metadata,
                    "content_hash": ext_res.content_hash,
                    "extract_status": ext_res.status,
                    "error_message": ext_res.error,
                    "perceptual_hash": ext_res.perceptual_hash,
                    "analysis": {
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
                }

            mode_tag = "Siêu tốc" if fast_mode else "Chuyên sâu"
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for start_i in range(0, total_extract, self.CHUNK_SIZE):
                    if ctrl.is_cancelled:
                        break
                    chunk_ids = target_ids[start_i : start_i + self.CHUNK_SIZE]
                    chunk_rows = self.repo.get_files_by_ids(chunk_ids)
                    if not chunk_rows:
                        done_count += len(chunk_ids)
                        continue

                    batch_records: list[dict] = []
                    futures = [pool.submit(_extract_in_ram, frow) for frow in chunk_rows]
                    for fut in as_completed(futures):
                        if ctrl.is_cancelled:
                            break
                        try:
                            rec = fut.result()
                            if rec is not None:
                                batch_records.append(rec)
                        except Exception as exc:
                            log.debug("Index worker error: %s", exc)
                        done_count += 1
                        if on_progress and (done_count % 50 == 0 or done_count == total_extract):
                            elapsed = max(time.perf_counter() - t0, 0.001)
                            rate = done_count / elapsed
                            eta = (total_extract - done_count) / max(rate, 0.1)
                            on_progress(
                                IndexProgress(
                                    stage="extract",
                                    current=done_count,
                                    total=total_extract,
                                    message=f"Đang lập chỉ mục ({mode_tag}): {done_count:,}/{total_extract:,} tệp ({int(rate)} tệp/s)".replace(",", "."),
                                    files_per_sec=rate,
                                    eta_sec=eta,
                                )
                            )

                    # Ghi toàn bộ lô 500 tệp trong 1 giao dịch SQLite duy nhất (không tranh chấp khóa!)
                    if batch_records:
                        self.repo.save_indexing_batch(batch_records)

            # Đồng bộ FTS5 bằng 1 lệnh SQL thuần duy nhất (<0.4s cho 20.000 tệp!)
            if not ctrl.is_cancelled:
                if on_progress:
                    on_progress(IndexProgress(stage="embeddings", current=1, total=2, message="Đang đồng bộ chỉ mục toàn văn FTS5…"))
                self.repo.rebuild_fts_all()

        if not ctrl.is_cancelled and (total_extract > 0 or summary.removed_files > 0):
            if on_progress:
                on_progress(IndexProgress(stage="embeddings", current=2, total=2, message="Đang cập nhật chỉ mục tìm kiếm ngữ nghĩa FAISS…"))
            try:
                self.search_engine.rebuild_index()
            except Exception as exc:
                log.warning("Semantic index rebuild warning: %s", exc)

        if on_progress:
            on_progress(
                IndexProgress(
                    stage="cancelled" if ctrl.is_cancelled else "done",
                    current=total_extract,
                    total=total_extract,
                    message="Hoàn tất lập chỉ mục." if not ctrl.is_cancelled else "Đã hủy.",
                    eta_sec=0.0,
                )
            )
        return summary

    def index_single_file(self, root_id: int, file_path: str, *, run_ocr: bool = True, use_llm: bool = False) -> int | None:
        """Lập chỉ mục tức thời cho 1 file mới (dùng cho Watchdog thời gian thực)."""
        import os
        from gon_ai.constants import classify_extension
        p = os.path.abspath(file_path)
        if not os.path.isfile(p):
            return None
        try:
            st = os.stat(p)
        except OSError:
            return None
        name = os.path.basename(p)
        stem, ext = os.path.splitext(name)
        ext_low = ext.lower()
        in_dev, _ = self.scanner.permissions.is_inside_dev_project(p)
        in_cloud = self.scanner.permissions.is_cloud_sync_path(p)
        ids = self.repo.upsert_files_batch(
            [
                {
                    "root_id": root_id,
                    "path": p,
                    "parent_dir": os.path.dirname(p),
                    "name": name,
                    "stem": stem,
                    "extension": ext_low,
                    "category": classify_extension(ext_low),
                    "size_bytes": int(st.st_size),
                    "mtime_ns": int(st.st_mtime_ns),
                    "ctime_ns": int(st.st_ctime_ns),
                    "atime_ns": int(st.st_atime_ns),
                    "file_index": f"{st.st_dev}:{st.st_ino}" if st.st_ino else "",
                    "hardlink_count": int(getattr(st, "st_nlink", 1) or 1),
                    "is_protected": in_dev or in_cloud,
                }
            ]
        )
        if not ids:
            return None
        fid = ids[0]
        ext_res = self.extractor.extract(p, run_ocr=run_ocr)
        self.repo.save_content(
            fid,
            extracted_text=ext_res.text,
            ocr_used=ext_res.ocr_used,
            metadata=ext_res.metadata,
            content_hash=ext_res.content_hash,
            extract_status=ext_res.status,
            error_message=ext_res.error,
        )
        if ext_res.perceptual_hash:
            self.repo.update_hashes(fid, perceptual_hash=ext_res.perceptual_hash)
        und = self.ai_provider.analyze_document(
            file_name=name,
            file_path=p,
            category=classify_extension(ext_low),
            extracted_text=ext_res.text,
            metadata=ext_res.metadata,
            use_llm=use_llm,
        )
        self.repo.save_ai_analysis(
            fid,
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
        return fid
