"""HabitLearner — Bộ nhớ AI tự học thói quen người dùng & trang quản lý quy tắc đã học."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from gon_ai.ai.provider import strip_vietnamese_accents
from gon_ai.db.database import DatabaseManager

RULE_TYPE_LABELS_VI: dict[str, str] = {
    "classification_correction": "Sửa phân loại thư mục",
    "folder_preference": "Thư mục ưu tiên theo chủ đề",
    "naming_style": "Thói quen đặt tên tệp",
    "never_delete": "Tệp/Thư mục luôn giữ lại",
    "priority_folder": "Thư mục làm việc ưu tiên",
    "active_project": "Dự án & Chủ đề thường xuyên",
}


class HabitLearner:
    """Ghi nhớ phản hồi và thói quen của người dùng để cá nhân hóa phân loại, đặt tên và dọn dẹp."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def add_or_update_rule(
        self,
        rule_type: str,
        pattern_key: str,
        target_value: str,
        *,
        weight: float = 1.0,
        source: str = "user",
    ) -> int:
        key = pattern_key.strip()
        val = target_value.strip()
        if not key:
            return 0
        with self.db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO learned_rules(rule_type, pattern_key, target_value, weight, hit_count, source, enabled)
                VALUES (?, ?, ?, ?, 1, ?, 1)
                ON CONFLICT(rule_type, pattern_key) DO UPDATE SET
                    target_value = excluded.target_value,
                    weight = MIN(learned_rules.weight + 0.2, 5.0),
                    hit_count = learned_rules.hit_count + 1,
                    enabled = 1,
                    updated_at = datetime('now', 'localtime')
                """,
                (rule_type, key, val, weight, source),
            )
            row = conn.execute(
                "SELECT id FROM learned_rules WHERE rule_type = ? AND pattern_key = ?",
                (rule_type, key),
            ).fetchone()
            return int(row["id"]) if row else 0

    def record_classification_correction(
        self,
        *,
        file_name: str,
        ai_topic: str,
        ai_project: str,
        ai_subject: str,
        chosen_rel_folder: str,
    ) -> None:
        """Ghi nhận khi người dùng chỉnh sửa thư mục phân loại mà AI đề xuất."""
        keys = [k.strip() for k in (ai_project, ai_subject, ai_topic) if k and len(k.strip()) >= 3]
        if not keys:
            stem = Path(file_name).stem
            tokens = [t for t in strip_vietnamese_accents(stem).split() if len(t) >= 4]
            if tokens:
                keys = [" ".join(tokens[:2])]
        for k in keys[:2]:
            self.add_or_update_rule("classification_correction", k, chosen_rel_folder, weight=1.5, source="correction")

    def record_naming_feedback(self, old_name: str, user_chosen_name: str) -> None:
        """Học phong cách đặt tên khi người dùng tự đổi tên file (dấu gạch ngang/gạch dưới/tiền tố ngày)."""
        stem = Path(user_chosen_name).stem
        if "_" in stem and " " not in stem:
            style = "underscore"
        elif "-" in stem and " " not in stem:
            style = "kebab"
        else:
            style = "vietnamese_spaces"
        self.add_or_update_rule("naming_style", "preferred_separator", style, weight=1.0, source="observed")
        if len(stem) >= 10 and stem[:4].isdigit() and stem[4] in ("-", "_"):
            self.add_or_update_rule("naming_style", "prefer_date_prefix", "true", weight=1.0, source="observed")

    def record_never_delete(self, file_path: str) -> None:
        self.add_or_update_rule("never_delete", os.path.abspath(file_path), "keep", weight=2.0, source="user")

    def record_file_opened(self, file_row: dict) -> None:
        """Học thư mục ưu tiên & dự án/chủ đề người dùng thường xuyên làm việc."""
        parent = file_row.get("parent_dir") or ""
        if parent:
            self.add_or_update_rule("priority_folder", parent, Path(parent).name, weight=0.6, source="observed")
        topic = file_row.get("ai_project") or file_row.get("ai_subject") or file_row.get("ai_topic") or ""
        if topic and topic not in ("Tài liệu chung", "Dữ liệu chung"):
            self.add_or_update_rule("active_project", topic, "frequent", weight=0.8, source="observed")

    def list_rules(self, rule_type: str | None = None) -> list[dict]:
        if rule_type and rule_type != "all":
            return self.db.query_all(
                "SELECT * FROM learned_rules WHERE rule_type = ? ORDER BY enabled DESC, weight DESC, hit_count DESC",
                (rule_type,),
            )
        return self.db.query_all(
            "SELECT * FROM learned_rules ORDER BY enabled DESC, updated_at DESC"
        )

    def update_rule(self, rule_id: int, *, pattern_key: str, target_value: str, enabled: bool) -> None:
        self.db.execute(
            """
            UPDATE learned_rules
            SET pattern_key = ?, target_value = ?, enabled = ?, updated_at = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (pattern_key.strip(), target_value.strip(), 1 if enabled else 0, rule_id),
        )

    def toggle_rule(self, rule_id: int, enabled: bool) -> None:
        self.db.execute("UPDATE learned_rules SET enabled = ? WHERE id = ?", (1 if enabled else 0, rule_id))

    def delete_rule(self, rule_id: int) -> None:
        self.db.execute("DELETE FROM learned_rules WHERE id = ?", (rule_id,))

    def reset_all_rules(self) -> None:
        self.db.execute("DELETE FROM learned_rules")

    def get_habit_summary(self) -> dict[str, Any]:
        total = self.db.query_one("SELECT COUNT(*) AS cnt FROM learned_rules WHERE enabled = 1") or {}
        top_opened = self.db.query_all(
            "SELECT id, name, path, open_count, last_opened_at FROM files WHERE is_missing = 0 AND open_count > 0 ORDER BY open_count DESC LIMIT 8"
        )
        top_projects = self.db.query_all(
            "SELECT pattern_key, hit_count FROM learned_rules WHERE rule_type = 'active_project' AND enabled = 1 ORDER BY hit_count DESC LIMIT 6"
        )
        return {
            "active_rules_count": int(total.get("cnt", 0)),
            "frequent_files": top_opened,
            "active_projects": top_projects,
        }
