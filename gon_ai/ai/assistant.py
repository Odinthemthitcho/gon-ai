"""ConversationalAssistant — Trợ lý AI tiếng Việt truy vấn dữ liệu thực tế & tạo kế hoạch có kiểm duyệt."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re

from gon_ai.ai.classifier import SmartOrganizeEngine
from gon_ai.ai.embeddings import SemanticSearchEngine
from gon_ai.ai.provider import AIProviderManager, strip_vietnamese_accents
from gon_ai.constants import format_size
from gon_ai.core.duplicate_detector import DuplicateDetector
from gon_ai.core.junk_detector import JunkDetector
from gon_ai.db.database import DatabaseManager
from gon_ai.db.repositories import FileRepository
from gon_ai.transactions.manager import PlannedOperation


@dataclass
class AssistantActionPlan:
    plan_id: str
    title: str
    description: str
    batch_type: str  # "organize", "cleanup", "dedup"
    operations: list[PlannedOperation] = field(default_factory=list)
    estimated_reclaim_bytes: int = 0


@dataclass
class AssistantResponse:
    reply_text: str
    files: list[dict] = field(default_factory=list)
    action_plan: AssistantActionPlan | None = None
    intent: str = "search"
    model_used: str = "offline-nlp"


_SIZE_GOAL_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(gb|mb|tb)", re.IGNORECASE)


class ConversationalAssistant:
    """Trợ lý AI tiếng Việt gắn trực tiếp với chỉ mục SQLite/FTS5/FAISS.

    An toàn bắt buộc:
    - KHÔNG BAO GIỜ cho phép mô hình AI sinh hay thực thi lệnh shell/hệ thống tùy ý.
    - Mọi thao tác sửa/di chuyển/xóa chỉ được đóng gói thành `AssistantActionPlan` cụ thể,
      chỉ chạy qua `TransactionManager` sau khi người dùng bấm duyệt rõ ràng.
    """

    def __init__(
        self,
        db: DatabaseManager,
        repo: FileRepository,
        search_engine: SemanticSearchEngine,
        organizer: SmartOrganizeEngine,
        junk_detector: JunkDetector,
        dup_detector: DuplicateDetector,
        ai_provider: AIProviderManager,
    ) -> None:
        self.db = db
        self.repo = repo
        self.search_engine = search_engine
        self.organizer = organizer
        self.junk_detector = junk_detector
        self.dup_detector = dup_detector
        self.ai_provider = ai_provider

    def ask(self, user_message: str) -> AssistantResponse:
        msg = (user_message or "").strip()
        if not msg:
            return AssistantResponse("Bạn hãy nhập câu hỏi hoặc yêu cầu quản lý tệp bằng tiếng Việt.")

        norm = strip_vietnamese_accents(msg)
        metrics = self.repo.get_dashboard_metrics()
        if metrics["total_files"] == 0:
            return AssistantResponse(
                "Hiện chưa có thư mục nào được lập chỉ mục. Hãy bấm nút '+ Thêm thư mục' ở thanh trên "
                "để GỌN AI quét và đọc hiểu dữ liệu trước khi tra cứu."
            )

        # 1. Yêu cầu giải phóng X GB / MB dung lượng
        if any(k in norm for k in ("giai phong", "don bot", "giam dung luong", "trong o dia")) or _SIZE_GOAL_RE.search(norm):
            if any(k in norm for k in ("giai phong", "dung luong", "de xuat", "don", "xoa")):
                return self._handle_free_space_goal(msg, norm)

        # 2. Kiểm tra file rác
        if any(k in norm for k in ("file rac", "tep rac", "rac nao", "don dep", "tam thoi")):
            return self._handle_junk_query()

        # 3. File tải nhiều lần / trùng lặp
        if any(k in norm for k in ("tai nhieu lan", "trung lap", "trung nhau", "giong nhau", "ban sao")):
            return self._handle_duplicates_query()

        # 4. File chiếm nhiều dung lượng nhất
        if any(k in norm for k in ("dung luong lon", "nhieu dung luong", "file lon nhat", "nang nhat", "chiem nhieu")):
            return self._handle_largest_files()

        # 5. Phân loại / tổ chức / gom dữ liệu theo môn học / Downloads
        if any(k in norm for k in ("phan loai", "sap xep", "gom toan bo", "to chuc lai", "theo mon hoc")):
            return self._handle_organize_request(msg, norm)

        # 6. Tìm bản báo cáo hoàn chỉnh mới nhất
        if "moi nhat" in norm and any(k in norm for k in ("bao cao", "hoan chinh", "ban cuoi", "final", "tai lieu")):
            return self._handle_latest_report(msg)

        # 7. Tìm kiếm ngữ nghĩa tổng quát (đồ án, Flutter, LTspice, Toán rời rạc, v.v.)
        return self._handle_semantic_search(msg)

    def _handle_largest_files(self) -> AssistantResponse:
        rows = self.repo.get_top_largest_files(limit=15)
        total = sum(int(r["size_bytes"]) for r in rows)
        lines = [f"Đây là **{len(rows)} tệp chiếm nhiều dung lượng nhất** (tổng {format_size(total)}):"]
        for i, r in enumerate(rows[:5], start=1):
            lines.append(f"{i}. `{r['name']}` — **{format_size(r['size_bytes'])}**")
        lines.append("\nBạn có thể nhấn vào từng tệp bên dưới để xem chi tiết hoặc mở trong Windows Explorer.")
        return AssistantResponse("\n".join(lines), files=rows, intent="largest")

    def _handle_junk_query(self) -> AssistantResponse:
        findings = self.junk_detector.list_findings(include_ignored=False)
        if not findings:
            self.junk_detector.analyze()
            findings = self.junk_detector.list_findings(include_ignored=False)

        actionable = [f for f in findings if int(f["tier"]) in (1, 2)]
        tier1 = [f for f in actionable if int(f["tier"]) == 1]
        tier2 = [f for f in actionable if int(f["tier"]) == 2]
        reclaim = sum(int(f["reclaimable_bytes"]) for f in actionable)

        if not actionable:
            return AssistantResponse(
                "Hệ thống đã kiểm tra toàn bộ thư mục quản lý và **không phát hiện tệp rác** nào đáng kể ở Nhóm 1 & 2.",
                intent="junk",
            )

        ops = [
            PlannedOperation(
                action="trash",
                old_path=f["target_path"],
                expected_size=int(f["size_bytes"]) if not f["is_dir"] else None,
                reason=f["reason"],
            )
            for f in tier1
            if os.path.exists(f["target_path"])
        ]
        file_cards = [
            {
                "id": f.get("file_id") or 0,
                "name": f["file_name"],
                "path": f["target_path"],
                "size_bytes": int(f["size_bytes"]),
                "category": f"Nhóm {f['tier']}",
                "ai_topic": f["reason"],
            }
            for f in actionable[:20]
        ]

        plan = None
        if ops:
            tier1_bytes = sum(int(f["reclaimable_bytes"]) for f in tier1)
            plan = AssistantActionPlan(
                plan_id="junk_tier1_plan",
                title=f"Dọn {len(ops)} tệp rác Nhóm 1 đã xác minh ({format_size(tier1_bytes)})",
                description="Chuyển toàn bộ tệp rác Nhóm 1 vào Windows Recycle Bin (an toàn, không xóa vĩnh viễn).",
                batch_type="cleanup",
                operations=ops,
                estimated_reclaim_bytes=tier1_bytes,
            )

        reply = (
            f"Đã phát hiện **{len(actionable)} tệp rác/dư thừa** có thể xử lý (tổng **{format_size(reclaim)}**):\n"
            f"- **Nhóm 1 (Đề xuất dọn dẹp an toàn)**: {len(tier1)} mục\n"
            f"- **Nhóm 2 (Cần bạn xem xét)**: {len(tier2)} mục\n\n"
            "Mọi thao tác xóa đều chuyển vào Windows Recycle Bin và yêu cầu bạn duyệt trước."
        )
        return AssistantResponse(reply, files=file_cards, action_plan=plan, intent="junk")

    def _handle_duplicates_query(self) -> AssistantResponse:
        groups = self.dup_detector.list_groups("exact")
        if not groups:
            self.dup_detector.scan_all()
            groups = self.dup_detector.list_groups("exact")

        if not groups:
            return AssistantResponse("Không phát hiện tệp trùng lặp hoàn toàn nào trong các thư mục đang quản lý.", intent="duplicates")

        total_reclaim = sum(g.reclaimable_bytes for g in groups)
        extras: list[dict] = []
        ops: list[PlannedOperation] = []
        for g in groups:
            for m in g.members:
                if not m.is_recommended_keep and not m.is_hardlink_shared:
                    extras.append(
                        {
                            "id": m.file_id,
                            "name": m.name,
                            "path": m.path,
                            "size_bytes": m.size_bytes,
                            "category": "Trùng hoàn toàn",
                            "ai_topic": m.keep_reason,
                        }
                    )
                    if os.path.exists(m.path):
                        ops.append(
                            PlannedOperation(
                                action="trash",
                                old_path=m.path,
                                expected_size=m.size_bytes,
                                expected_mtime_ns=m.mtime_ns,
                                reason="Bản sao trùng SHA-256 (giữ lại bản chính)",
                            )
                        )

        plan = (
            AssistantActionPlan(
                plan_id="dedup_exact_plan",
                title=f"Chuyển {len(ops)} bản trùng lặp thừa vào Thùng rác ({format_size(total_reclaim)})",
                description="Luôn giữ lại bản chính tốt nhất trong từng nhóm trùng SHA-256.",
                batch_type="dedup",
                operations=ops,
                estimated_reclaim_bytes=total_reclaim,
            )
            if ops
            else None
        )
        reply = (
            f"Phát hiện **{len(groups)} nhóm tệp trùng lặp/tải nhiều lần** với **{len(extras)} bản dư** "
            f"(có thể giải phóng **{format_size(total_reclaim)}**, luôn giữ lại ít nhất 1 bản chính)."
        )
        return AssistantResponse(reply, files=extras[:25], action_plan=plan, intent="duplicates")

    def _handle_free_space_goal(self, msg: str, norm: str) -> AssistantResponse:
        target_bytes = 0
        m = _SIZE_GOAL_RE.search(norm)
        if m:
            num = float(m.group(1).replace(",", "."))
            unit = m.group(2).lower()
            mult = {"mb": 1024**2, "gb": 1024**3, "tb": 1024**4}[unit]
            target_bytes = int(num * mult)

        # Đảm bảo đã có kết quả trùng lặp và rác mới nhất
        if not self.junk_detector.list_findings():
            self.dup_detector.scan_all()
            self.junk_detector.analyze()

        seen: set[str] = set()
        candidates: list[dict] = []
        ops: list[PlannedOperation] = []
        accum = 0

        # Ưu tiên 1: File rác Nhóm 1 -> Nhóm 2
        for f in self.junk_detector.list_findings(include_ignored=False):
            if int(f["tier"]) not in (1, 2):
                continue
            p_norm = os.path.normcase(f["target_path"])
            if p_norm in seen or not os.path.exists(f["target_path"]):
                continue
            seen.add(p_norm)
            sz = int(f["reclaimable_bytes"])
            candidates.append(
                {
                    "id": f.get("file_id") or 0,
                    "name": f["file_name"],
                    "path": f["target_path"],
                    "size_bytes": sz,
                    "category": f"Rác Nhóm {f['tier']}",
                    "ai_topic": f["reason"],
                }
            )
            ops.append(PlannedOperation(action="trash", old_path=f["target_path"], expected_size=sz, reason=f["reason"]))
            accum += sz
            if target_bytes > 0 and accum >= target_bytes:
                break

        # Ưu tiên 2: Trùng lặp hoàn toàn chưa nằm trong danh sách rác
        if target_bytes == 0 or accum < target_bytes:
            for g in self.dup_detector.list_groups("exact"):
                for mem in g.members:
                    if mem.is_recommended_keep or mem.is_hardlink_shared:
                        continue
                    p_norm = os.path.normcase(mem.path)
                    if p_norm in seen or not os.path.exists(mem.path):
                        continue
                    seen.add(p_norm)
                    candidates.append(
                        {
                            "id": mem.file_id,
                            "name": mem.name,
                            "path": mem.path,
                            "size_bytes": mem.size_bytes,
                            "category": "Trùng lặp",
                            "ai_topic": mem.keep_reason,
                        }
                    )
                    ops.append(
                        PlannedOperation(
                            action="trash",
                            old_path=mem.path,
                            expected_size=mem.size_bytes,
                            expected_mtime_ns=mem.mtime_ns,
                            reason="Bản sao trùng hoàn toàn",
                        )
                    )
                    accum += mem.size_bytes
                    if target_bytes > 0 and accum >= target_bytes:
                        break
                if target_bytes > 0 and accum >= target_bytes:
                    break

        goal_label = format_size(target_bytes) if target_bytes > 0 else "tối đa dung lượng an toàn"
        if not candidates:
            # Nếu không có rác/trùng, đề xuất xem các file lớn nhất để người dùng tự cân nhắc lưu trữ
            largest = self.repo.get_top_largest_files(limit=10)
            return AssistantResponse(
                f"Không tìm thấy tệp rác hay tệp trùng lặp an toàn để giải phóng {goal_label}. "
                f"Dưới đây là 10 tệp lớn nhất để bạn cân nhắc chuyển sang ổ lưu trữ ngoài (không tự đề xuất xóa):",
                files=largest,
                intent="free_space",
            )

        note = ""
        if target_bytes > 0 and accum < target_bytes:
            note = (
                f"\nLưu ý: Tổng dung lượng rác & trùng lặp an toàn hiện có là **{format_size(accum)}** "
                f"(thấp hơn mục tiêu {goal_label}). Để đạt thêm dung lượng, hãy xem mục **Phân tích dung lượng** để lưu trữ các tệp lớn ít dùng."
            )

        plan = AssistantActionPlan(
            plan_id="free_space_plan",
            title=f"Giải phóng {format_size(accum)} từ {len(ops)} tệp an toàn",
            description="Chuyển các tệp rác xác minh & bản trùng thừa (đã chống tính trùng) vào Windows Recycle Bin.",
            batch_type="cleanup",
            operations=ops,
            estimated_reclaim_bytes=accum,
        )
        reply = (
            f"Để hướng tới mục tiêu giải phóng **{goal_label}**, GỌN AI đề xuất xử lý **{len(candidates)} tệp** "
            f"(đã loại trừ tính trùng dung lượng), giúp giải phóng thực tế **{format_size(accum)}**."
            + note
        )
        return AssistantResponse(reply, files=candidates[:25], action_plan=plan, intent="free_space")

    def _handle_organize_request(self, msg: str, norm: str) -> AssistantResponse:
        roots = self.repo.list_roots()
        if not roots:
            return AssistantResponse("Chưa có thư mục nào được quản lý để sắp xếp.")

        # Chọn root khớp tên người dùng nhắc (ví dụ "Downloads"), nếu không chọn root đầu tiên
        chosen = roots[0]
        for r in roots:
            if strip_vietnamese_accents(r["display_name"]) in norm:
                chosen = r
                break

        plan = self.organizer.build_plan(int(chosen["id"]), rename_generic_files=True)
        actionable = [it for it in plan.items if it.action != "keep"]
        if not actionable:
            return AssistantResponse(
                f"Thư mục **{chosen['display_name']}** hiện đã gọn gàng hoặc các tệp bên trong thuộc vùng bảo vệ (dự án lập trình/cloud).",
                intent="organize",
            )

        ops = [
            PlannedOperation(
                action="move" if it.action in ("move", "move_and_rename") else "rename",
                old_path=it.old_path,
                new_path=it.new_path,
                expected_size=it.size_bytes,
                expected_mtime_ns=it.mtime_ns,
                reason=it.reason,
            )
            for it in actionable
        ]
        action_plan = AssistantActionPlan(
            plan_id=f"org_root_{chosen['id']}",
            title=f"Tổ chức {len(ops)} tệp trong '{chosen['display_name']}' thành {len(plan.proposed_folders)} nhóm",
            description=plan.summary,
            batch_type="organize",
            operations=ops,
        )
        file_cards = [
            {
                "id": it.file_id,
                "name": f"{it.old_name}  →  {it.target_rel_folder}\\{it.new_name}",
                "path": it.old_path,
                "size_bytes": it.size_bytes,
                "category": f"{int(it.confidence * 100)}%",
                "ai_topic": it.reason,
            }
            for it in actionable[:20]
        ]
        folder_preview = ", ".join(f"`{f}`" for f in plan.proposed_folders[:8])
        reply = (
            f"{plan.summary}\n\n"
            f"**Các nhóm thư mục đề xuất**: {folder_preview}\n\n"
            "Hãy xem danh sách bên dưới và bấm **Duyệt & Thực thi kế hoạch** nếu bạn đồng ý (có thể Hoàn tác bất kỳ lúc nào)."
        )
        return AssistantResponse(reply, files=file_cards, action_plan=action_plan, intent="organize", model_used=plan.model_used)

    def _handle_latest_report(self, msg: str) -> AssistantResponse:
        hits = self.search_engine.search(msg, category="document", limit=25)
        if not hits:
            hits = self.search_engine.search("báo cáo report final hoàn chỉnh", category="document", limit=25)
        if not hits:
            return AssistantResponse("Không tìm thấy tài liệu báo cáo nào trong chỉ mục hiện tại.", intent="search")

        # Ưu tiên bản có chữ final/hoàn chỉnh + thời gian sửa mới nhất
        def _rank(h):
            n = strip_vietnamese_accents(f"{h.name} {h.title}")
            bonus = 2 if any(k in n for k in ("final", "hoan chinh", "ban cuoi", "chinh thuc")) else 0
            return (bonus, h.mtime_ns, h.score)

        hits.sort(key=_rank, reverse=True)
        files = [
            {
                "id": h.file_id,
                "name": h.name,
                "path": h.path,
                "size_bytes": h.size_bytes,
                "category": h.category,
                "ai_topic": h.topic or h.match_reason,
            }
            for h in hits[:12]
        ]
        top = hits[0]
        reply = (
            f"Bản báo cáo hoàn chỉnh/mới nhất phù hợp nhất là **`{top.name}`** "
            f"({format_size(top.size_bytes)} — chủ đề: {top.topic or 'Tài liệu'}).\n"
            f"Tìm thấy tổng cộng {len(hits)} tài liệu liên quan bên dưới:"
        )
        return AssistantResponse(reply, files=files, intent="search")

    def _handle_semantic_search(self, msg: str) -> AssistantResponse:
        # Làm sạch các từ dẫn truy vấn tiếng Việt tự nhiên để tăng độ chính xác tìm kiếm
        cleaned = re.sub(
            r"\b(tìm|tất cả|các|những|file|tệp|tài liệu|liên quan đến|của tôi|giúp tôi|hãy|xem|cho tôi)\b",
            " ",
            msg,
            flags=re.IGNORECASE,
        )
        query = re.sub(r"\s+", " ", cleaned).strip() or msg
        hits = self.search_engine.search(query, limit=20)
        if not hits:
            return AssistantResponse(
                f"Không tìm thấy tệp nào khớp với truy vấn **\"{msg}\"** trong các thư mục đã lập chỉ mục.",
                intent="search",
            )

        files = [
            {
                "id": h.file_id,
                "name": h.name,
                "path": h.path,
                "size_bytes": h.size_bytes,
                "category": h.category,
                "ai_topic": f"{h.topic} · {h.match_reason}" if h.topic else h.match_reason,
            }
            for h in hits
        ]

        # Nếu có Cloud AI (Gemini / Groq / OpenRouter / DeepSeek / OpenAI) đang hoạt động, tóm lược tự nhiên ngắn gọn
        status = self.ai_provider.probe_status()
        model_used = "offline-nlp-v2"
        if status.active_backend in ("gemini", "openai_compat"):
            file_list_txt = "\n".join(
                f"- {h.name} (chủ đề: {h.topic}, tóm tắt: {h.snippet[:100]})" for h in hits[:8]
            )
            ai_reply, m_used = self.ai_provider.generate_text(
                "Bạn là trợ lý GỌN AI. Tóm tắt ngắn gọn (2-3 câu tiếng Việt) các tệp thực tế tìm được bên dưới. Không bịa thêm tệp ngoài danh sách.",
                f"Câu hỏi người dùng: {msg}\nDanh sách tệp tìm được:\n{file_list_txt}",
                timeout=12.0,
            )
            if ai_reply:
                return AssistantResponse(ai_reply, files=files, intent="search", model_used=m_used)

        reply = f"Tìm thấy **{len(hits)} tệp** liên quan đến **\"{query}\"** (kết hợp FTS5 + ngữ nghĩa FAISS):"
        return AssistantResponse(reply, files=files, intent="search", model_used=model_used)
