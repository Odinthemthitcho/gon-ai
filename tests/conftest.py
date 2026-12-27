"""Fixtures môi trường kiểm thử tách biệt hoàn toàn (tuyệt đối không chạm dữ liệu cá nhân thật)."""

from __future__ import annotations

from pathlib import Path
import pytest

from gon_ai.ai.assistant import ConversationalAssistant
from gon_ai.ai.classifier import SmartOrganizeEngine
from gon_ai.ai.embeddings import SemanticSearchEngine
from gon_ai.ai.provider import AIProviderManager
from gon_ai.config.settings import AIConfig, AutomationConfig, NamingRuleConfig, PerformanceConfig, SettingsManager
from gon_ai.core.automation import AutomationEngine
from gon_ai.core.demo_workspace import create_demo_workspace
from gon_ai.core.duplicate_detector import DuplicateDetector
from gon_ai.core.extractor import ContentExtractor
from gon_ai.core.indexer import FileIndexer
from gon_ai.core.junk_detector import JunkDetector
from gon_ai.core.learning import HabitLearner
from gon_ai.core.ocr_engine import OCREngine
from gon_ai.core.scanner import FileScanner
from gon_ai.core.storage_analyzer import StorageAnalyzer
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.permissions import PermissionManager
from gon_ai.transactions.manager import TransactionManager
from gon_ai.transactions.recovery import RecoveryManager


@pytest.fixture()
def isolated_env(tmp_path: Path):
    """Tạo toàn bộ stack GỌN AI với DB và thư mục dữ liệu thử nghiệm độc lập."""
    data_dir = tmp_path / "appdata"
    workspace = tmp_path / "workspace"
    create_demo_workspace(workspace)

    settings_mgr = SettingsManager(data_dir=data_dir)
    settings_mgr.settings.ai.provider = "offline"
    settings_mgr.save()

    db = DatabaseManager(data_dir / "test_gon_ai.db")
    repo = FileRepository(db)
    root_id = repo.add_root(str(workspace), display_name="ThuMucThuNghiem", is_demo=True)

    perms = PermissionManager(allowed_roots=[str(workspace)])
    txn_mgr = TransactionManager(db, repo, perms)
    recovery = RecoveryManager(db, repo)
    ocr = OCREngine(enabled=True)
    extractor = ContentExtractor(ocr=ocr)
    ai_provider = AIProviderManager(AIConfig(provider="offline"))
    search_engine = SemanticSearchEngine(db, repo)
    scanner = FileScanner(repo, perms, PerformanceConfig())
    indexer = FileIndexer(repo, scanner, extractor, ai_provider, search_engine)
    organizer = SmartOrganizeEngine(db, repo, perms, ai_provider, NamingRuleConfig())
    dup_detector = DuplicateDetector(db, repo, search_engine)
    junk_detector = JunkDetector(db, repo, perms)
    storage = StorageAnalyzer(db, repo)
    habits = HabitLearner(db)
    assistant = ConversationalAssistant(db, repo, search_engine, organizer, junk_detector, dup_detector, ai_provider)
    automation = AutomationEngine(
        db=db,
        repo=repo,
        permissions=perms,
        indexer=indexer,
        organizer=organizer,
        txn_manager=txn_mgr,
        auto_cfg=AutomationConfig(settle_seconds=0.2),
        perf_cfg=PerformanceConfig(),
        ai_cfg=AIConfig(provider="offline", auto_classify_confidence=0.6),
    )

    yield {
        "tmp": tmp_path,
        "data_dir": data_dir,
        "workspace": workspace,
        "root_id": root_id,
        "settings_mgr": settings_mgr,
        "db": db,
        "repo": repo,
        "perms": perms,
        "txn_mgr": txn_mgr,
        "recovery": recovery,
        "extractor": extractor,
        "ai_provider": ai_provider,
        "search": search_engine,
        "scanner": scanner,
        "indexer": indexer,
        "organizer": organizer,
        "dup": dup_detector,
        "junk": junk_detector,
        "storage": storage,
        "habits": habits,
        "assistant": assistant,
        "automation": automation,
    }
    automation.stop()
    db.close_all()
