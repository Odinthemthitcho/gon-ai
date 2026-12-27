"""Đo hiệu suất thực tế của GỌN AI trên tập dữ liệu lớn (10.000 tệp thật trong sandbox)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import tempfile
import time

import psutil

from gon_ai.ai.embeddings import SemanticSearchEngine
from gon_ai.config.settings import PerformanceConfig
from gon_ai.core.duplicate_detector import DuplicateDetector
from gon_ai.core.scanner import FileScanner
from gon_ai.core.storage_analyzer import StorageAnalyzer
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.permissions import PermissionManager


def run_benchmark(num_files: int = 10_000) -> dict:
    proc = psutil.Process(os.getpid())
    tmp = Path(tempfile.mkdtemp(prefix="gon_ai_bench_"))
    try:
        ws = tmp / "large_dataset"
        ws.mkdir()

        # 1. Sinh 10.000 tệp phân bổ trong 50 thư mục (kèm 200 bản trùng lặp thực)
        t_gen0 = time.perf_counter()
        dirs = [ws / f"Folder_{i:02d}" for i in range(50)]
        for d in dirs:
            d.mkdir()
        dup_payload = b"Benchmark duplicate content block " * 256  # ~8.7 KB
        for i in range(num_files):
            d = dirs[i % len(dirs)]
            if i < 200:
                (d / f"dup_{i:04d}.txt").write_bytes(dup_payload)
            else:
                (d / f"tai_lieu_{i:05d}.txt").write_text(
                    f"Tài liệu số {i} môn Khai phá dữ liệu và Đồ án Colpitts",
                    encoding="utf-8",
                )
        t_gen = time.perf_counter() - t_gen0

        db = DatabaseManager(tmp / "bench.db")
        repo = FileRepository(db)
        root_id = repo.add_root(str(ws), display_name="Benchmark10K")
        perms = PermissionManager(allowed_roots=[str(ws)])
        scanner = FileScanner(repo, perms, PerformanceConfig(pause_when_system_busy=False))

        # 2. Đo Full Scan 10.000 tệp
        rss_before = proc.memory_info().rss / (1024 * 1024)
        t0 = time.perf_counter()
        s1 = scanner.scan_root(root_id, str(ws))
        t_full = time.perf_counter() - t0

        # 3. Đo Incremental Scan lần 2 (không file nào đổi)
        t1 = time.perf_counter()
        s2 = scanner.scan_root(root_id, str(ws))
        t_inc = time.perf_counter() - t1

        # 4. Đo Duplicate Scan Cấp 1 -> 3 trên 10.000 tệp
        dup = DuplicateDetector(db, repo)
        t2 = time.perf_counter()
        dres = dup.scan_all()
        t_dup = time.perf_counter() - t2

        # 5. Đo FTS5 Search trên 10.000 bản ghi
        t3 = time.perf_counter()
        hits = repo.fts_search("tai_lieu_05000")
        t_fts_ms = (time.perf_counter() - t3) * 1000.0

        # 6. Đo Treemap trên 10.000 tệp
        st = StorageAnalyzer(db, repo)
        t4 = time.perf_counter()
        tm = st.build_treemap()
        t_treemap_ms = (time.perf_counter() - t4) * 1000.0

        rss_after = proc.memory_info().rss / (1024 * 1024)
        db.close_all()

        return {
            "num_files": num_files,
            "dataset_gen_sec": round(t_gen, 2),
            "full_scan_sec": round(t_full, 2),
            "full_scan_files_per_sec": round(s1.total_scanned / max(t_full, 0.001), 1),
            "incremental_scan_sec": round(t_inc, 2),
            "incremental_scan_files_per_sec": round(s2.total_scanned / max(t_inc, 0.001), 1),
            "incremental_unchanged_skipped": s2.unchanged_skipped,
            "duplicate_scan_sec": round(t_dup, 2),
            "duplicate_exact_groups": dres.exact_groups,
            "fts5_search_ms": round(t_fts_ms, 2),
            "fts5_hits": len(hits),
            "treemap_build_ms": round(t_treemap_ms, 2),
            "treemap_children": len(tm.children),
            "rss_before_mb": round(rss_before, 1),
            "rss_after_mb": round(rss_after, 1),
            "rss_delta_mb": round(rss_after - rss_before, 1),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    result = run_benchmark(10_000)
    print(json.dumps(result, indent=2, ensure_ascii=False))
