"""InstantGatekeeper — Cổng Lọc Tức Thì Bé Gọn đón và xử lý MỌI tệp ngay khoảnh khắc tải xong hoặc lưu xuống."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import os
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Callable

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from gon_ai.ai.classifier import SmartOrganizeEngine
from gon_ai.config.logging_setup import get_logger
from gon_ai.config.settings import AIConfig, PerformanceConfig, PetAutopilotConfig
from gon_ai.constants import PARTIAL_DOWNLOAD_EXTS, TEMP_EXTS, format_size
from gon_ai.core.automation import inspect_system_health, wait_until_file_ready
from gon_ai.core.duplicate_detector import verify_bytes_equal
from gon_ai.core.indexer import FileIndexer
from gon_ai.core.pet_autopilot import PetMood, PetStatusUpdate
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import compute_sha256_streaming, is_file_locked
from gon_ai.security.permissions import PermissionManager, normalize_win_path
from gon_ai.transactions.manager import PlannedOperation, TransactionManager

log = get_logger("pet.gatekeeper")


@dataclass
class GateInterceptResult:
    action: str  # "routed", "blocked_duplicate", "cleaned_empty", "kept", "skipped_protected", "downloading", "error"
    source_path: str
    final_path: str = ""
    existing_original_path: str = ""
    transaction_id: int | None = None
    message: str = ""


def get_default_inbox_dir() -> Path:
    """Hộp đến chuyên dụng %USERPROFILE%\\GonAI_Inbox (có thể trỏ trình duyệt tải thẳng vào đây)."""
    p = Path.home() / "GonAI_Inbox"
    p.mkdir(parents=True, exist_ok=True)
    return p


def discover_default_gate_folders(permissions: PermissionManager) -> list[tuple[str, str]]:
    """Tự động phát hiện các cổng vào an toàn: Downloads cục bộ + Hộp đến GonAI_Inbox."""
    gates: list[tuple[str, str]] = []
    dl = Path.home() / "Downloads"
    if dl.is_dir() and permissions.validate_root_addition(dl).allowed and not permissions.is_cloud_sync_path(dl):
        gates.append(("Downloads", str(dl)))
    inbox = get_default_inbox_dir()
    if inbox.is_dir() and permissions.validate_root_addition(inbox).allowed and not permissions.is_cloud_sync_path(inbox):
        gates.append(("Hộp đến Bé Gọn", str(inbox)))
    return gates


def register_windows_sendto_shortcut(target_exe_or_script: str | None = None) -> tuple[bool, str]:
    """Đăng ký lối tắt 'Bé Gọn lọc ngay' trong Windows SendTo (%APPDATA%\\Microsoft\\Windows\\SendTo) không cần Admin."""
    if sys.platform != "win32":
        return False, "Chỉ hỗ trợ trên Windows."
    try:
        appdata = os.environ.get("APPDATA", "")
        if not appdata:
            return False, "Không tìm thấy APPDATA."
        sendto = Path(appdata) / "Microsoft" / "Windows" / "SendTo"
        if not sendto.is_dir():
            return False, "Không tìm thấy thư mục SendTo."
        inbox = get_default_inbox_dir()
        # Tạo file .cmd nhỏ gọn chép/chuyển tệp người dùng gửi thẳng vào Hộp đến Bé Gọn để cổng lọc xử lý tức thì
        cmd_path = sendto / "Bé Gọn lọc ngay.cmd"
        cmd_content = (
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            f'set "INBOX={inbox}"\r\n'
            'if not exist "%INBOX%" mkdir "%INBOX%"\r\n'
            ":loop\r\n"
            'if "%~1"=="" goto done\r\n'
            'move "%~1" "%INBOX%\\" >nul 2>&1 || copy /Y "%~1" "%INBOX%\\" >nul 2>&1\r\n'
            "shift\r\n"
            "goto loop\r\n"
            ":done\r\n"
        )
        cmd_path.write_text(cmd_content, encoding="utf-8")
        return True, str(cmd_path)
    except Exception as exc:
        return False, str(exc)


class _GateWatchHandler(FileSystemEventHandler):
    """Theo dõi sự kiện tạo/đổi tên trực tiếp ở tầng gốc cổng vào (Downloads / GonAI_Inbox / thư mục đang gác)."""

    def __init__(self, root_id: int, root_path: str, event_queue: queue.Queue) -> None:
        super().__init__()
        self.root_id = root_id
        self.root_path = os.path.abspath(root_path)
        self.root_norm = normalize_win_path(self.root_path)
        self.event_queue = event_queue

    def _is_top_level_or_inbox(self, path: str) -> bool:
        """Chỉ chặn lọc tệp mới rơi vào tầng đầu của cổng (tránh lặp vô hạn khi Bé Gọn đã đưa vào thư mục con)."""
        parent_norm = normalize_win_path(os.path.dirname(os.path.abspath(path)))
        return parent_norm == self.root_norm

    def on_created(self, event: FileSystemEvent) -> None:
        if not event.is_directory and self._is_top_level_or_inbox(event.src_path):
            self.event_queue.put(("created", self.root_id, self.root_path, event.src_path))

    def on_moved(self, event: FileSystemEvent) -> None:
        dest = getattr(event, "dest_path", "")
        if not event.is_directory and dest and self._is_top_level_or_inbox(dest):
            # Trình duyệt (Chrome/Edge/Firefox) vừa đổi tên .crdownload/.part -> tệp hoàn chỉnh!
            self.event_queue.put(("completed_move", self.root_id, self.root_path, dest))


class InstantGatekeeper:
    """Cổng Lọc Tức Thì Bé Gọn — mọi tệp mới tải / mới lưu / mới thả đều đi qua Bé Gọn lọc ngay lập tức (<1 giây).

    Quy trình tức thì cho mỗi tệp vừa vào cổng:
    1. Phát hiện đang tải (.crdownload/.part) -> Bé Gọn nổi trạng thái 'Đang đón tệp bạn tải...'.
    2. Ngay khi tải xong & hết khóa -> tính SHA-256 & lập chỉ mục tức thì.
    3. CHẶN TRÙNG TỨC THÌ: nếu đã có bản giống hệt SHA-256 trên máy -> chuyển bản tải thừa vào Recycle Bin & báo ngay kèm Hoàn tác!
    4. ĐỌC HIỂU + ĐẶT TÊN + PHÂN LUỒNG TỨC THÌ: đọc Word/PDF/OCR/Excel/PPTX/LTspice/ZIP/Ảnh, đặt tên có nghĩa nếu tên chung chung,
       và đưa thẳng vào đúng thư mục đích (tái sử dụng thư mục hiện có + tuân thủ HabitLearner).
    5. Ghi nhật ký giao dịch để Hoàn tác 1 chạm ngay trên bong bóng Bé Gọn.
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        permissions: PermissionManager,
        indexer: FileIndexer,
        organizer: SmartOrganizeEngine,
        txn_manager: TransactionManager,
        pet_cfg: PetAutopilotConfig,
        perf_cfg: PerformanceConfig,
        ai_cfg: AIConfig,
        on_status: Callable[[PetStatusUpdate], None] | None = None,
        on_intercepted: Callable[[GateInterceptResult], None] | None = None,
    ) -> None:
        self.db = db
        self.repo = repo
        self.permissions = permissions
        self.indexer = indexer
        self.organizer = organizer
        self.txn_manager = txn_manager
        self.pet_cfg = pet_cfg
        self.perf_cfg = perf_cfg
        self.ai_cfg = ai_cfg
        self.on_status = on_status
        self.on_intercepted = on_intercepted

        self._observer: Observer | None = None
        self._queue: queue.Queue[tuple[str, int, str, str]] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._paused = False
        self._recently_handled: dict[str, float] = {}
        self._watched_gates: list[str] = []

    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()

    @property
    def watched_gates(self) -> list[str]:
        return list(self._watched_gates)

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    def _emit_status(self, mood: PetMood, message: str, *, undo_txn_id: int | None = None) -> None:
        if self.on_status:
            try:
                self.on_status(PetStatusUpdate(mood=mood, message=message, undo_txn_id=undo_txn_id))
            except Exception:
                pass

    def _log_event(self, event_type: str, file_path: str, detail: str, status: str = "success") -> None:
        try:
            self.db.execute(
                "INSERT INTO automation_events(event_type, file_path, detail, status) VALUES (?, ?, ?, ?)",
                (event_type, file_path, detail, status),
            )
        except Exception:
            pass

    def start(self) -> None:
        if self.is_running or not self.pet_cfg.instant_gatekeeper_enabled:
            return
        self._stop_event.clear()
        obs = Observer()
        gates: list[str] = []

        for root in self.repo.list_roots():
            if not root.get("watch_enabled"):
                continue
            rpath = root["path"]
            if os.path.isdir(rpath) and not self.permissions.is_system_protected(rpath):
                try:
                    # recursive=False: chỉ gác tầng cổng vào để đón mọi tệp mới tải/lưu, tránh vòng lặp trong thư mục đã sắp!
                    handler = _GateWatchHandler(int(root["id"]), rpath, self._queue)
                    obs.schedule(handler, rpath, recursive=False)
                    gates.append(rpath)
                except Exception as exc:
                    log.warning("Gatekeeper could not watch '%s': %s", rpath, exc)

        self._watched_gates = gates
        if not gates:
            return

        obs.daemon = True
        obs.start()
        self._observer = obs
        self._thread = threading.Thread(target=self._worker_loop, name="GonAI-InstantGatekeeper", daemon=True)
        self._thread.start()
        log.info("InstantGatekeeper armed on %d gate(s): %s", len(gates), gates)

    def stop(self) -> None:
        self._stop_event.set()
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=2.5)
            except Exception:
                pass
            self._observer = None
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        self._watched_gates = []

    def restart(self) -> None:
        self.stop()
        self.start()

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                ev_kind, root_id, root_path, file_path = self._queue.get(timeout=0.4)
            except queue.Empty:
                continue

            if self._paused or not self.pet_cfg.instant_gatekeeper_enabled or not self.pet_cfg.enabled:
                continue

            ext = os.path.splitext(file_path)[1].lower()
            name = os.path.basename(file_path)

            # 1. Phát hiện trình duyệt vừa bắt đầu tải xuống -> Bé Gọn báo đang chờ đón ngay!
            if ext in PARTIAL_DOWNLOAD_EXTS:
                clean_dl = name
                for pext in PARTIAL_DOWNLOAD_EXTS:
                    if clean_dl.lower().endswith(pext):
                        clean_dl = clean_dl[: -len(pext)]
                self._emit_status(
                    PetMood.PATROLLING,
                    f"{self.pet_cfg.pet_name} thấy bạn đang tải '{clean_dl}' — xong là lọc ngay lập tức!",
                )
                self._log_event("gate_downloading", file_path, f"Đang chờ tải hoàn tất: {clean_dl}", "info")
                continue

            if ext in TEMP_EXTS or name.startswith("~$"):
                continue

            norm = normalize_win_path(file_path)
            now = time.monotonic()
            if norm in self._recently_handled and (now - self._recently_handled[norm]) < 4.0:
                continue
            self._recently_handled[norm] = now

            # Dọn bớt cache path cũ
            if len(self._recently_handled) > 500:
                cutoff = now - 60.0
                self._recently_handled = {k: v for k, v in self._recently_handled.items() if v >= cutoff}

            self.intercept_file(root_id, root_path, file_path)

    def intercept_file(
        self,
        root_id: int,
        root_path: str,
        file_path: str,
        *,
        settle_override: float | None = None,
    ) -> GateInterceptResult:
        """Chặn lọc trực tiếp 1 tệp vừa hạ cánh vào cổng: kiểm tra khóa -> chặn trùng SHA-256 -> đọc hiểu -> đặt tên -> phân luồng."""
        pet_name = self.pet_cfg.pet_name
        abs_path = os.path.abspath(file_path)

        # Chờ tệp ghi xong & trình duyệt nhả khóa (cực nhanh ~0.5s)
        settle = self.pet_cfg.gate_settle_seconds if settle_override is None else settle_override
        if not wait_until_file_ready(abs_path, settle_seconds=settle, timeout_seconds=25.0):
            return GateInterceptResult("error", abs_path, message="Tệp không còn tồn tại hoặc vẫn đang bị khóa.")

        # Kiểm tra quyền an toàn tuyệt đối (không chạm System/Cloud/Git/Symlink)
        dec = self.permissions.check_mutation_access(abs_path)
        if not dec.allowed:
            return GateInterceptResult("skipped_protected", abs_path, message=dec.message)

        try:
            st = os.stat(abs_path)
        except OSError as exc:
            return GateInterceptResult("error", abs_path, message=str(exc))

        # Kiểm tra tệp 0-byte vô nghĩa ngay tại cổng
        fname = os.path.basename(abs_path)
        if st.st_size == 0 and fname.lower() not in ("__init__.py", ".gitkeep", ".env"):
            if self.pet_cfg.auto_clean_tier1_junk_to_bin:
                t_res = self.txn_manager.execute_batch(
                    "gate_junk",
                    f"{pet_name} chặn tệp rỗng 0 byte tại cổng: {fname}",
                    [PlannedOperation(action="trash", old_path=abs_path, expected_size=0, reason="Tệp 0 byte rỗng mới vào cổng")],
                )
                if t_res.succeeded == 1:
                    msg = f"Đã lọc tệp rỗng '{fname}' vào Thùng rác ngay tại cổng!"
                    self._log_event("gate_junk", abs_path, msg, "success")
                    self._emit_status(PetMood.CLEANING, msg)
                    res = GateInterceptResult("cleaned_empty", abs_path, transaction_id=t_res.transaction_id, message=msg)
                    if self.on_intercepted:
                        self.on_intercepted(res)
                    return res

        # Bước 1: Tính SHA-256 & CHẶN TẢI TRÙNG LẶP TỨC THÌ NGAY TẠI CỔNG
        self._emit_status(PetMood.ORGANIZING, f"{pet_name} đang đọc & lọc tệp mới '{fname}'…")
        sha256 = ""
        try:
            sha256 = compute_sha256_streaming(abs_path)
        except OSError:
            pass

        if sha256 and self.pet_cfg.auto_block_duplicate_on_arrival:
            # Tìm bản gốc khác đường dẫn nhưng giống hệt SHA-256 (hoặc cùng kích thước chưa có hash)
            existing = self._find_existing_exact_duplicate(abs_path, int(st.st_size), sha256)
            if existing is not None:
                dup_op = PlannedOperation(
                    action="trash",
                    old_path=abs_path,
                    expected_size=int(st.st_size),
                    expected_mtime_ns=int(st.st_mtime_ns),
                    expected_sha256=sha256,
                    reason=f"Bản tải trùng hoàn toàn với '{existing['name']}'",
                )
                d_res = self.txn_manager.execute_batch(
                    "gate_block_dup",
                    f"{pet_name} chặn bản tải trùng tức thì: {fname}",
                    [dup_op],
                )
                if d_res.succeeded == 1:
                    parent_lbl = Path(existing["path"]).parent.name
                    msg = (
                        f"Chặn trùng tức thì! Bạn đã có '{existing['name']}' trong '{parent_lbl}' "
                        f"({format_size(int(st.st_size))}) — {pet_name} đã đưa bản tải lặp vào Thùng rác!"
                    )
                    self._log_event("gate_blocked_dup", abs_path, msg, "success")
                    self.repo.add_notification(f"{pet_name} đã chặn 1 tệp tải trùng", msg, "success")
                    self._emit_status(PetMood.HAPPY, msg)
                    res = GateInterceptResult(
                        action="blocked_duplicate",
                        source_path=abs_path,
                        existing_original_path=existing["path"],
                        transaction_id=d_res.transaction_id,
                        message=msg,
                    )
                    if self.on_intercepted:
                        self.on_intercepted(res)
                    return res

        # Bước 2: Lập chỉ mục & Đọc hiểu nội dung thực tế (Office, PDF+OCR, Ảnh, LTspice, Code, ZIP...)
        fid = self.indexer.index_single_file(root_id, abs_path, run_ocr=self.ai_cfg.enable_ocr, use_llm=False)
        if not fid:
            return GateInterceptResult("error", abs_path, message="Không thể lập chỉ mục tệp mới.")
        if sha256:
            self.repo.update_hashes(fid, sha256=sha256)

        frow = self.repo.get_file_by_id(fid)
        if not frow:
            return GateInterceptResult("error", abs_path, message="Không đọc được bản ghi tệp.")

        # Bước 3: Suy luận thư mục đích + tên mới siêu thông minh (HabitLearner + k-NN thư mục có sẵn + Ollama LLM + Deep NLP v2)
        if not self.pet_cfg.auto_organize_files:
            msg = f"{pet_name} đã lập chỉ mục tệp mới '{fname}'."
            self._emit_status(PetMood.IDLE, msg)
            return GateInterceptResult("kept", abs_path, final_path=abs_path, message=msg)

        decision = self.organizer.classify_incoming_file(
            frow,
            root_path,
            rename_generic=self.pet_cfg.auto_rename_generic,
            use_llm=True,
        )
        matched_rel = decision.rel_folder
        new_name = decision.new_name
        reason = decision.reason

        dest_path = os.path.abspath(os.path.join(root_path, matched_rel, new_name))
        if normalize_win_path(dest_path) == normalize_win_path(abs_path):
            msg = f"{pet_name} đã kiểm tra '{fname}' — vị trí đã tối ưu."
            self._emit_status(PetMood.IDLE, msg)
            return GateInterceptResult("kept", abs_path, final_path=abs_path, message=msg)

        # Đánh dấu đích đến trong cache trước khi move để tránh kích hoạt lại
        self._recently_handled[normalize_win_path(dest_path)] = time.monotonic()

        op = PlannedOperation(
            action="move",
            old_path=abs_path,
            new_path=dest_path,
            expected_size=int(frow["size_bytes"]),
            expected_mtime_ns=int(frow["mtime_ns"]),
            reason=f"Lọc tức thì tại cổng: {reason}",
        )
        m_res = self.txn_manager.execute_batch(
            "gate_route",
            f"{pet_name} lọc tức thì '{fname}' -> '{matched_rel}\\{new_name}'",
            [op],
            mark_classified=True,
        )
        if m_res.succeeded == 1:
            # Lấy lại đường dẫn cuối thực tế từ transaction_items (phòng trường hợp trùng tên thêm (1))
            t_items = self.txn_manager.get_transaction_items(m_res.transaction_id)
            actual_dest = t_items[0]["new_path"] if t_items else dest_path
            actual_name = os.path.basename(actual_dest)
            renamed_note = f" và đổi tên thành '{actual_name}'" if actual_name != fname else ""
            msg = f"Đã đón & lọc '{fname}'{renamed_note} vào '{matched_rel}' rồi nè!"
            self._log_event("gate_routed", actual_dest, msg, "success")
            self.repo.add_notification(f"{pet_name} vừa lọc tệp mới", msg, "success")
            self._emit_status(PetMood.HAPPY, msg, undo_txn_id=m_res.transaction_id)
            res = GateInterceptResult(
                action="routed",
                source_path=abs_path,
                final_path=actual_dest,
                transaction_id=m_res.transaction_id,
                message=msg,
            )
            if self.on_intercepted:
                self.on_intercepted(res)
            return res

        err_txt = "; ".join(m_res.errors) or "Không thể di chuyển tệp"
        self._log_event("gate_failed", abs_path, err_txt, "warning")
        return GateInterceptResult("error", abs_path, message=err_txt)

    def _find_existing_exact_duplicate(self, incoming_path: str, size_bytes: int, sha256: str) -> dict | None:
        """Kiểm tra ngay xem đã có tệp giống hệt nội dung trên đĩa hay chưa (chặn trùng ngay tại cổng)."""
        if size_bytes <= 0:
            return None
        inc_norm = normalize_win_path(incoming_path)

        # 1. Tra cứu trực tiếp theo SHA-256 đã có trong DB (O(log N))
        by_sha = self.db.query_all(
            "SELECT id, name, path, size_bytes FROM files WHERE is_missing = 0 AND sha256 = ?",
            (sha256,),
        )
        for row in by_sha:
            if normalize_win_path(row["path"]) == inc_norm:
                continue
            if os.path.isfile(row["path"]) and verify_bytes_equal(incoming_path, row["path"]):
                return row

        # 2. Kiểm tra thêm các tệp cùng kích thước chưa kịp tính SHA-256 trong DB
        same_size = self.db.query_all(
            "SELECT id, name, path, size_bytes, sha256 FROM files WHERE is_missing = 0 AND size_bytes = ? AND (sha256 IS NULL OR sha256 = '') LIMIT 30",
            (size_bytes,),
        )
        for row in same_size:
            if normalize_win_path(row["path"]) == inc_norm:
                continue
            if not os.path.isfile(row["path"]):
                continue
            try:
                other_sha = compute_sha256_streaming(row["path"])
                self.repo.update_hashes(int(row["id"]), sha256=other_sha)
                if other_sha == sha256 and verify_bytes_equal(incoming_path, row["path"]):
                    return row
            except OSError:
                continue
        return None
