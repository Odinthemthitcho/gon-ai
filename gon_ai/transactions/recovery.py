"""RecoveryManager — Phát hiện và phục hồi an toàn các giao dịch dang dở sau khi mất điện hoặc đóng đột ngột."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import os
import shutil

from gon_ai.config.logging_setup import get_logger
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.security.file_guard import resolve_non_conflicting_path

log = get_logger("recovery")


@dataclass
class RecoveryReport:
    interrupted_batches: int = 0
    reconciled_completed: int = 0
    rolled_back_items: int = 0
    marked_interrupted: int = 0
    details: list[str] = field(default_factory=list)


class RecoveryManager:
    """Quét nhật ký giao dịch khi khởi động để xử lý các batch bị gián đoạn (IN_PROGRESS / PENDING)."""

    def __init__(self, db: DatabaseManager, repo: FileRepository) -> None:
        self.db = db
        self.repo = repo

    def find_interrupted_transactions(self) -> list[dict]:
        return self.db.query_all(
            "SELECT * FROM transactions WHERE status IN ('IN_PROGRESS', 'PENDING') ORDER BY id ASC"
        )

    def recover_all(self, *, strategy: str = "reconcile") -> RecoveryReport:
        """Phục hồi các giao dịch dang dở.

        strategy:
        - 'reconcile' (mặc định): Đối chiếu trạng thái thực tế trên ổ đĩa (nếu tệp đã di chuyển xong
          thì xác nhận COMPLETED; nếu chưa di chuyển thì đánh dấu INTERRUPTED, đồng bộ lại DB).
        - 'rollback': Hoàn tác toàn bộ các mục đã thực thi dở trong batch bị gián đoạn về vị trí cũ.
        """
        report = RecoveryReport()
        interrupted = self.find_interrupted_transactions()
        report.interrupted_batches = len(interrupted)

        for txn in interrupted:
            txn_id = int(txn["id"])
            items = self.db.query_all(
                "SELECT * FROM transaction_items WHERE transaction_id = ? ORDER BY id DESC",
                (txn_id,),
            )
            completed_count = 0
            for item in items:
                item_id = int(item["id"])
                action = item["action"]
                old_path = item["old_path"]
                new_path = item["new_path"]
                status = item["status"]

                if strategy == "rollback":
                    if action in ("move", "rename") and new_path and os.path.exists(new_path):
                        try:
                            os.makedirs(os.path.dirname(old_path), exist_ok=True)
                            target = str(resolve_non_conflicting_path(old_path))
                            shutil.move(new_path, target)
                            if os.path.isfile(target):
                                self.repo.update_file_path(new_path, target)
                            self.db.execute(
                                "UPDATE transaction_items SET status = 'ROLLED_BACK' WHERE id = ?",
                                (item_id,),
                            )
                            report.rolled_back_items += 1
                            report.details.append(
                                f"Đã hoàn nguyên tệp bị gián đoạn về vị trí cũ: {os.path.basename(target)}"
                            )
                            continue
                        except Exception as exc:
                            log.error("Rollback thất bại cho item #%s: %s", item_id, exc)
                    self.db.execute(
                        "UPDATE transaction_items SET status = 'INTERRUPTED' WHERE id = ?",
                        (item_id,),
                    )
                    report.marked_interrupted += 1
                    continue

                # strategy == 'reconcile'
                if status == "COMPLETED":
                    completed_count += 1
                    continue

                if action in ("move", "rename"):
                    old_exists = bool(old_path and os.path.exists(old_path))
                    new_exists = bool(new_path and os.path.exists(new_path))
                    if not old_exists and new_exists:
                        # OS đã hoàn tất move trước khi mất điện
                        if os.path.isfile(new_path):
                            self.repo.update_file_path(old_path, new_path)
                        self.db.execute(
                            "UPDATE transaction_items SET status = 'COMPLETED', executed_at = ? WHERE id = ?",
                            (datetime.now().isoformat(timespec="seconds"), item_id),
                        )
                        completed_count += 1
                        report.reconciled_completed += 1
                        report.details.append(
                            f"Đã đồng bộ lại tệp đã di chuyển xong trước sự cố: {os.path.basename(new_path)}"
                        )
                    else:
                        self.db.execute(
                            "UPDATE transaction_items SET status = 'INTERRUPTED', error_message = ? WHERE id = ?",
                            ("Bị gián đoạn trước khi hoàn tất; tệp gốc được bảo toàn.", item_id),
                        )
                        report.marked_interrupted += 1
                elif action == "trash":
                    if old_path and not os.path.exists(old_path):
                        self.repo.delete_file_record(old_path)
                        self.db.execute(
                            "UPDATE transaction_items SET status = 'COMPLETED' WHERE id = ?",
                            (item_id,),
                        )
                        completed_count += 1
                        report.reconciled_completed += 1
                    else:
                        self.db.execute(
                            "UPDATE transaction_items SET status = 'INTERRUPTED' WHERE id = ?",
                            (item_id,),
                        )
                        report.marked_interrupted += 1
                else:
                    self.db.execute(
                        "UPDATE transaction_items SET status = 'INTERRUPTED' WHERE id = ?",
                        (item_id,),
                    )
                    report.marked_interrupted += 1

            now_str = datetime.now().isoformat(timespec="seconds")
            final_txn_status = "ROLLED_BACK" if strategy == "rollback" else "RECOVERED"
            self.db.execute(
                """
                UPDATE transactions
                SET status = ?, completed_items = ?, completed_at = ?
                WHERE id = ?
                """,
                (final_txn_status, completed_count, now_str, txn_id),
            )
            report.details.append(
                f"Đã khôi phục phiên giao dịch #{txn_id} ({txn['description']}) với trạng thái {final_txn_status}."
            )
            log.info("Recovered interrupted transaction #%s -> %s", txn_id, final_txn_status)

        return report
