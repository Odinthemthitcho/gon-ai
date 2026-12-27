"""TransactionManager — Nhật ký giao dịch nguyên tử, hỗ trợ Undo/Redo và bảo vệ dữ liệu tuyệt đối."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import os
from pathlib import Path
import shutil

from gon_ai.config.logging_setup import get_logger
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import (
    FileChangedError,
    FileLockedError,
    FileSafetyError,
    RecycleBinError,
    has_sufficient_disk_space,
    is_file_locked,
    resolve_non_conflicting_path,
    send_to_recycle_bin_safe,
    verify_file_unchanged,
)
from gon_ai.security.permissions import PermissionManager

log = get_logger("transactions")


@dataclass
class PlannedOperation:
    """Một bước thao tác cụ thể trong kế hoạch giao dịch."""
    action: str  # "move", "rename", "copy", "trash", "mkdir"
    old_path: str
    new_path: str = ""
    expected_size: int | None = None
    expected_mtime_ns: int | None = None
    expected_sha256: str | None = None
    reason: str = ""
    allow_dev_project: bool = False
    allow_cloud_sync: bool = False


@dataclass
class ExecutionResult:
    transaction_id: int
    status: str
    total: int
    succeeded: int
    failed: int
    bytes_reclaimed: int
    errors: list[str] = field(default_factory=list)


class TransactionManager:
    """Thực thi mọi thao tác lên hệ thống tập tin thông qua nhật ký SQLite an toàn.

    Nguyên tắc bất biến:
    - Ghi đầy đủ old_path, new_path, kích thước, mtime_ns vào DB TRƯỚC khi chạm ổ đĩa.
    - Xác minh quyền qua PermissionManager và kiểm tra thay đổi / khóa tệp qua FileGuard.
    - Không bao giờ ghi đè đích đã tồn tại (tự sinh hậu tố ' (1)', ' (2)').
    - Không bao giờ xóa vĩnh viễn khi Recycle Bin thất bại.
    - Hỗ trợ Undo (hoàn tác) và Redo (làm lại) cho các thao tác move/rename/copy/mkdir.
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        permissions: PermissionManager,
    ) -> None:
        self.db = db
        self.repo = repo
        self.permissions = permissions
        self._redo_stack: list[int] = []

    def execute_batch(
        self,
        batch_type: str,
        description: str,
        operations: list[PlannedOperation],
        *,
        mark_classified: bool = False,
        record_redo_clear: bool = True,
    ) -> ExecutionResult:
        if not operations:
            return ExecutionResult(0, "COMPLETED", 0, 0, 0, 0)

        if record_redo_clear:
            self._redo_stack.clear()

        # 1. Tạo batch trong DB với trạng thái IN_PROGRESS (để RecoveryManager biết nếu mất điện)
        with self.db.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO transactions(batch_type, description, status, total_items, completed_items, bytes_reclaimed)
                VALUES (?, ?, 'IN_PROGRESS', ?, 0, 0)
                """,
                (batch_type, description, len(operations)),
            )
            txn_id = int(cur.lastrowid)
            item_ids: list[int] = []
            for op in operations:
                old_abs = os.path.abspath(op.old_path) if op.old_path else ""
                new_abs = os.path.abspath(op.new_path) if op.new_path else ""
                fsize = op.expected_size
                fmtime = op.expected_mtime_ns
                if fsize is None and old_abs and os.path.isfile(old_abs):
                    try:
                        st = os.stat(old_abs)
                        fsize = st.st_size
                        fmtime = st.st_mtime_ns if fmtime is None else fmtime
                    except OSError:
                        fsize = 0
                icur = conn.execute(
                    """
                    INSERT INTO transaction_items(
                        transaction_id, action, old_path, new_path, file_size,
                        mtime_ns_before, sha256_before, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING')
                    """,
                    (
                        txn_id,
                        op.action,
                        old_abs,
                        new_abs,
                        int(fsize or 0),
                        fmtime,
                        op.expected_sha256 or "",
                    ),
                )
                item_ids.append(int(icur.lastrowid))

        succeeded = 0
        failed = 0
        bytes_reclaimed = 0
        errors: list[str] = []

        # 2. Thực thi từng item có cập nhật trạng thái IN_PROGRESS -> COMPLETED / FAILED
        for item_id, op in zip(item_ids, operations):
            self.db.execute("UPDATE transaction_items SET status = 'IN_PROGRESS' WHERE id = ?", (item_id,))
            try:
                final_new_path, reclaimed = self._execute_single(op, mark_classified=mark_classified)
                now_str = datetime.now().isoformat(timespec="seconds")
                self.db.execute(
                    """
                    UPDATE transaction_items
                    SET status = 'COMPLETED', new_path = ?, executed_at = ?, error_message = ''
                    WHERE id = ?
                    """,
                    (final_new_path, now_str, item_id),
                )
                succeeded += 1
                bytes_reclaimed += reclaimed
            except Exception as exc:
                failed += 1
                err_msg = str(exc)
                errors.append(f"{os.path.basename(op.old_path)}: {err_msg}")
                log.warning("Transaction #%s item #%s failed: %s", txn_id, item_id, err_msg)
                self.db.execute(
                    "UPDATE transaction_items SET status = 'FAILED', error_message = ? WHERE id = ?",
                    (err_msg, item_id),
                )

        final_status = "COMPLETED" if failed == 0 else ("PARTIAL_FAILED" if succeeded > 0 else "FAILED")
        now_str = datetime.now().isoformat(timespec="seconds")
        self.db.execute(
            """
            UPDATE transactions
            SET status = ?, completed_items = ?, bytes_reclaimed = ?, completed_at = ?
            WHERE id = ?
            """,
            (final_status, succeeded, bytes_reclaimed, now_str, txn_id),
        )
        return ExecutionResult(
            transaction_id=txn_id,
            status=final_status,
            total=len(operations),
            succeeded=succeeded,
            failed=failed,
            bytes_reclaimed=bytes_reclaimed,
            errors=errors,
        )

    def _execute_single(self, op: PlannedOperation, *, mark_classified: bool = False) -> tuple[str, int]:
        old_abs = os.path.abspath(op.old_path) if op.old_path else ""
        new_abs = os.path.abspath(op.new_path) if op.new_path else ""

        if op.action == "mkdir":
            target = new_abs or old_abs
            dec = self.permissions.check_mutation_access(
                target,
                allow_dev_project=op.allow_dev_project,
                allow_cloud_sync=op.allow_cloud_sync,
            )
            if not dec.allowed:
                raise FileSafetyError(dec.message)
            os.makedirs(target, exist_ok=True)
            return target, 0

        # Kiểm tra quyền thao tác trên nguồn
        src_dec = self.permissions.check_mutation_access(
            old_abs,
            allow_dev_project=op.allow_dev_project,
            allow_cloud_sync=op.allow_cloud_sync,
        )
        if not src_dec.allowed:
            raise FileSafetyError(src_dec.message)

        if not os.path.exists(old_abs):
            raise FileChangedError(f"Đường dẫn không còn tồn tại: {old_abs}")

        is_file = os.path.isfile(old_abs)
        if is_file:
            if is_file_locked(old_abs):
                raise FileLockedError(f"Tệp đang được ứng dụng khác mở: {os.path.basename(old_abs)}")
            if op.expected_size is not None or op.expected_mtime_ns is not None or op.expected_sha256:
                verify_file_unchanged(
                    old_abs,
                    op.expected_size,
                    op.expected_mtime_ns,
                    op.expected_sha256,
                )

        if op.action == "trash":
            size = os.path.getsize(old_abs) if is_file else 0
            send_to_recycle_bin_safe(old_abs)
            self.repo.delete_file_record(old_abs)
            return "", size

        if op.action in ("move", "rename", "copy"):
            if not new_abs:
                raise FileSafetyError("Thiếu đường dẫn đích.")
            dst_dec = self.permissions.check_mutation_access(
                new_abs,
                allow_dev_project=op.allow_dev_project,
                allow_cloud_sync=op.allow_cloud_sync,
            )
            if not dst_dec.allowed:
                raise FileSafetyError(dst_dec.message)

            if os.path.normcase(old_abs) == os.path.normcase(new_abs) and op.action != "copy":
                return new_abs, 0

            # Đảm bảo thư mục đích tồn tại
            os.makedirs(os.path.dirname(new_abs), exist_ok=True)

            # Xử lý trùng tên không ghi đè (ngoại trừ đổi hoa/thường chính nó trên Windows)
            same_file_case_only = (
                op.action == "rename"
                and os.path.normcase(old_abs) == os.path.normcase(new_abs)
                and old_abs != new_abs
            )
            if not same_file_case_only:
                safe_dst = str(resolve_non_conflicting_path(new_abs))
            else:
                safe_dst = new_abs

            file_size = os.path.getsize(old_abs) if is_file else 0
            if op.action == "copy" or (
                os.path.splitdrive(old_abs)[0].lower() != os.path.splitdrive(safe_dst)[0].lower()
            ):
                if not has_sufficient_disk_space(os.path.dirname(safe_dst), file_size):
                    raise FileSafetyError("Ổ đĩa đích không đủ dung lượng trống.")

            if op.action == "copy":
                if is_file:
                    shutil.copy2(old_abs, safe_dst)
                else:
                    shutil.copytree(old_abs, safe_dst)
                return safe_dst, 0

            # move hoặc rename
            shutil.move(old_abs, safe_dst)
            if is_file:
                self.repo.update_file_path(
                    old_abs,
                    safe_dst,
                    is_classified=True if mark_classified else None,
                )
            return safe_dst, 0

        raise FileSafetyError(f"Hành động không được hỗ trợ: {op.action}")

    # ---------- Undo / Redo ----------

    def undo_transaction(self, transaction_id: int) -> ExecutionResult:
        """Hoàn tác một giao dịch đã thực hiện (theo thứ tự ngược lại)."""
        txn = self.db.query_one("SELECT * FROM transactions WHERE id = ?", (transaction_id,))
        if not txn:
            return ExecutionResult(transaction_id, "FAILED", 0, 0, 1, 0, ["Không tìm thấy giao dịch."])
        if txn["status"] == "UNDONE":
            return ExecutionResult(transaction_id, "UNDONE", 0, 0, 0, 0, ["Giao dịch này đã được hoàn tác trước đó."])

        items = self.db.query_all(
            """
            SELECT * FROM transaction_items
            WHERE transaction_id = ? AND status = 'COMPLETED'
            ORDER BY id DESC
            """,
            (transaction_id,),
        )
        succeeded = 0
        failed = 0
        errors: list[str] = []

        for item in items:
            action = item["action"]
            old_path = item["old_path"]
            new_path = item["new_path"]
            try:
                if action in ("move", "rename"):
                    if not new_path or not os.path.exists(new_path):
                        raise FileChangedError(f"Tệp đích không còn tại: {new_path}")
                    if os.path.isfile(new_path) and is_file_locked(new_path):
                        raise FileLockedError(f"Tệp đang bị khóa: {new_path}")
                    os.makedirs(os.path.dirname(old_path), exist_ok=True)
                    restore_target = str(resolve_non_conflicting_path(old_path))
                    shutil.move(new_path, restore_target)
                    if os.path.isfile(restore_target):
                        self.repo.update_file_path(new_path, restore_target)
                    self.db.execute(
                        "UPDATE transaction_items SET status = 'UNDONE' WHERE id = ?",
                        (item["id"],),
                    )
                    succeeded += 1
                elif action == "copy":
                    if new_path and os.path.exists(new_path):
                        send_to_recycle_bin_safe(new_path)
                        self.repo.delete_file_record(new_path)
                    self.db.execute(
                        "UPDATE transaction_items SET status = 'UNDONE' WHERE id = ?",
                        (item["id"],),
                    )
                    succeeded += 1
                elif action == "mkdir":
                    if new_path and os.path.isdir(new_path) and not os.listdir(new_path):
                        os.rmdir(new_path)
                    self.db.execute(
                        "UPDATE transaction_items SET status = 'UNDONE' WHERE id = ?",
                        (item["id"],),
                    )
                    succeeded += 1
                elif action == "trash":
                    # Tệp đã nằm trong Windows Recycle Bin — thông báo rõ cho người dùng khôi phục từ Thùng rác
                    errors.append(
                        f"'{os.path.basename(old_path)}' đang nằm trong Windows Recycle Bin — "
                        "vui lòng mở Thùng rác Windows để khôi phục về vị trí gốc."
                    )
                    failed += 1
            except Exception as exc:
                failed += 1
                errors.append(f"Không thể hoàn tác '{os.path.basename(old_path)}': {exc}")

        if succeeded > 0:
            now_str = datetime.now().isoformat(timespec="seconds")
            new_status = "UNDONE" if failed == 0 else "PARTIAL_UNDONE"
            self.db.execute(
                "UPDATE transactions SET status = ?, undone_at = ? WHERE id = ?",
                (new_status, now_str, transaction_id),
            )
            if failed == 0:
                self._redo_stack.append(transaction_id)
        else:
            new_status = "FAILED"

        return ExecutionResult(
            transaction_id=transaction_id,
            status=new_status,
            total=len(items),
            succeeded=succeeded,
            failed=failed,
            bytes_reclaimed=0,
            errors=errors,
        )

    def undo_latest(self) -> ExecutionResult | None:
        row = self.db.query_one(
            """
            SELECT id FROM transactions
            WHERE status IN ('COMPLETED', 'PARTIAL_FAILED')
              AND batch_type != 'trash'
            ORDER BY id DESC LIMIT 1
            """
        )
        if not row:
            return None
        return self.undo_transaction(int(row["id"]))

    def redo_latest(self) -> ExecutionResult | None:
        """Làm lại giao dịch vừa Undo gần nhất."""
        if not self._redo_stack:
            return None
        txn_id = self._redo_stack.pop()
        txn = self.db.query_one("SELECT * FROM transactions WHERE id = ?", (txn_id,))
        if not txn:
            return None
        items = self.db.query_all(
            "SELECT * FROM transaction_items WHERE transaction_id = ? ORDER BY id ASC",
            (txn_id,),
        )
        ops = [
            PlannedOperation(
                action=it["action"],
                old_path=it["old_path"],
                new_path=it["new_path"],
            )
            for it in items
            if it["action"] in ("move", "rename", "copy", "mkdir")
        ]
        if not ops:
            return None
        return self.execute_batch(
            txn["batch_type"],
            f"Làm lại: {txn['description']}",
            ops,
            record_redo_clear=False,
        )

    def list_transactions(self, limit: int = 100) -> list[dict]:
        return self.db.query_all("SELECT * FROM transactions ORDER BY id DESC LIMIT ?", (limit,))

    def get_transaction_items(self, transaction_id: int) -> list[dict]:
        return self.db.query_all(
            "SELECT * FROM transaction_items WHERE transaction_id = ? ORDER BY id ASC",
            (transaction_id,),
        )

    def list_recycled_items(self, limit: int = 200) -> list[dict]:
        return self.db.query_all(
            """
            SELECT ti.*, t.description AS batch_description, t.created_at AS batch_created_at
            FROM transaction_items ti
            JOIN transactions t ON t.id = ti.transaction_id
            WHERE ti.action = 'trash' AND ti.status = 'COMPLETED'
            ORDER BY ti.id DESC
            LIMIT ?
            """,
            (limit,),
        )
