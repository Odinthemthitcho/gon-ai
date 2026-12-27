"""Kiểm thử toàn diện Cloud AI đa nhà cung cấp (Gemini 2.5 + Vision, Groq, OpenRouter, DeepSeek, OpenAI) và mã hóa DPAPI."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image

from gon_ai.ai.provider import AIProviderManager, encode_image_for_cloud_vision
from gon_ai.config.settings import AIConfig, SettingsManager


def _mock_response(status_code: int, payload: dict) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = json.dumps(payload, ensure_ascii=False)
    return resp


def test_dpapi_encrypts_both_gemini_and_openai_compat_keys(tmp_path: Path):
    mgr = SettingsManager(tmp_path)

    gem_secret = "AIzaSy-TEST-GEMINI-KEY-987654321"
    oa_secret = "sk-or-v1-TEST-OPENROUTER-KEY-123456789"
    mgr.set_gemini_api_key(gem_secret)
    mgr.set_openai_compat_api_key(oa_secret)

    raw_json = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert gem_secret not in raw_json
    assert oa_secret not in raw_json
    assert mgr.get_gemini_api_key() == gem_secret
    assert mgr.get_openai_compat_api_key() == oa_secret

    # Nạp lại từ đĩa bằng instance mới vẫn giải mã khớp 100%
    mgr2 = SettingsManager(tmp_path)
    assert mgr2.get_gemini_api_key() == gem_secret
    assert mgr2.get_openai_compat_api_key() == oa_secret


def test_gemini_text_and_multimodal_vision_classification(tmp_path: Path):
    img_path = tmp_path / "z5928371234567_abcdef123456.png"
    Image.new("RGB", (1600, 1200), color=(30, 120, 210)).save(img_path)

    b64 = encode_image_for_cloud_vision(str(img_path), max_dim=512)
    assert b64 and len(b64) > 100

    cfg = AIConfig(
        provider="gemini",
        gemini_enabled=True,
        gemini_consent_given=True,
        gemini_model="gemini-2.5-flash",
        enable_cloud_vision=True,
    )
    prov = AIProviderManager(cfg, api_key_getter=lambda: "AIza-fake-test-key")
    st = prov.probe_status(force=True)
    assert st.active_backend == "gemini"
    assert st.vision_available is True

    fake_json = json.dumps(
        {
            "folder_parts": ["Tài chính", "Biên lai chuyển khoản"],
            "filename": "Bien lai chuyen khoan Vietcombank 2026.png",
            "topic": "Biên lai chuyển khoản",
            "confidence": 0.96,
            "reason": "Gemini Vision nhận diện biên lai chuyển khoản ngân hàng",
        },
        ensure_ascii=False,
    )
    fake_resp = _mock_response(
        200,
        {"candidates": [{"content": {"parts": [{"text": fake_json}]}}]},
    )

    with patch("gon_ai.ai.provider.httpx.post", return_value=fake_resp) as mock_post:
        res = prov.classify_single_file_llm(
            file_name=img_path.name,
            extension=".png",
            category="image",
            extracted_text="",
            metadata={},
            existing_folders=["Học tập/Toán rời rạc"],
            learned_rules=[],
            offline_hint_folder="Cá nhân\\Ảnh Zalo",
            offline_hint_name=img_path.name,
            file_path=str(img_path),
        )

    assert res is not None
    assert res["folder"] == "Tài chính/Biên lai chuyển khoản"
    assert res["filename"] == "Bien lai chuyen khoan Vietcombank 2026.png"
    assert res["model_used"] == "gemini:gemini-2.5-flash+vision"

    # Kiểm tra payload thực tế gửi tới Gemini API có đính kèm inline_data JPEG base64 và thinkingBudget=0 cho 2.5-flash
    sent_payload = mock_post.call_args.kwargs["json"]
    user_parts = sent_payload["contents"][0]["parts"]
    assert any("inline_data" in p and p["inline_data"]["mime_type"] == "image/jpeg" for p in user_parts)
    assert sent_payload["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}

    # Kiểm tra Gemini 3.8 Flash dùng thinkingLevel="low" và lọc bỏ phần thought=True khỏi kết quả
    cfg38 = AIConfig(
        provider="gemini",
        gemini_enabled=True,
        gemini_consent_given=True,
        gemini_model="gemini-3.8-flash",
    )
    prov38 = AIProviderManager(cfg38, api_key_getter=lambda: "AIza-fake-test-key")
    resp38 = _mock_response(
        200,
        {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "Internal reasoning...", "thought": True},
                            {"text": "OK"},
                        ]
                    }
                }
            ]
        },
    )
    with patch("gon_ai.ai.provider.httpx.post", return_value=resp38) as mock38:
        ok38, msg38 = prov38.test_live_connection()
    assert ok38 is True
    assert "gemini:gemini-3.8-flash" in msg38
    assert mock38.call_args.kwargs["json"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}

    # Kiểm tra Auto-Fallback: khi gemini-3.8-flash bị ReadTimeout -> tự nhảy sang gemini-2.5-flash thành công ngay!
    ok_fb_resp = _mock_response(200, {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]})
    with patch("gon_ai.ai.provider.httpx.post", side_effect=[TimeoutError("The read operation timed out"), ok_fb_resp]) as mock_fb:
        ok_fb, msg_fb = prov38.test_live_connection()
    assert ok_fb is True
    assert "gemini:gemini-2.5-flash" in msg_fb
    assert mock_fb.call_count == 2


def test_openai_compat_groq_openrouter_vision_and_live_test(tmp_path: Path):
    img_path = tmp_path / "Screenshot 2026-12-28.png"
    Image.new("RGB", (800, 600), color=(240, 240, 240)).save(img_path)

    cfg = AIConfig(
        provider="openai_compat",
        openai_compat_enabled=True,
        openai_compat_consent_given=True,
        openai_compat_preset="openrouter",
        openai_compat_base_url="https://openrouter.ai/api/v1",
        openai_compat_model="google/gemini-2.5-flash",
        enable_cloud_vision=True,
    )
    prov = AIProviderManager(cfg, openai_key_getter=lambda: "sk-or-test-key")
    st = prov.probe_status(force=True)
    assert st.active_backend == "openai_compat"
    assert st.vision_available is True

    # 1. Kiểm thử nút "Kiểm tra kết nối thực tế"
    ping_resp = _mock_response(200, {"choices": [{"message": {"content": "OK"}}]})
    with patch("gon_ai.ai.provider.httpx.post", return_value=ping_resp) as mock_ping:
        ok, msg = prov.test_live_connection()
    assert ok is True
    assert "openrouter:google/gemini-2.5-flash" in msg
    assert mock_ping.call_args.kwargs["headers"]["HTTP-Referer"] == "https://gon-ai.local"

    # 2. Kiểm thử tự động retry khi nhà cung cấp trả HTTP 400 với response_format json_object + gửi ảnh image_url
    bad_req = _mock_response(400, {"error": {"message": "response_format unsupported"}})
    ok_json = json.dumps(
        {
            "folder_parts": ["Học tập", "Xử lý ảnh"],
            "filename": "So do bo loc Canny Edge.png",
            "topic": "Xử lý ảnh",
            "confidence": 0.93,
            "reason": "Ảnh chụp sơ đồ thuật toán tách biên Canny",
        },
        ensure_ascii=False,
    )
    good_resp = _mock_response(200, {"choices": [{"message": {"content": ok_json}}]})

    with patch("gon_ai.ai.provider.httpx.post", side_effect=[bad_req, good_resp]) as mock_post:
        res = prov.classify_single_file_llm(
            file_name=img_path.name,
            extension=".png",
            category="image",
            extracted_text="",
            metadata={},
            existing_folders=[],
            learned_rules=[],
            offline_hint_folder="Cá nhân\\Ảnh chụp màn hình",
            offline_hint_name=img_path.name,
            file_path=str(img_path),
        )

    assert mock_post.call_count == 2
    assert res is not None
    assert res["folder"] == "Học tập/Xử lý ảnh"
    assert res["model_used"] == "openrouter:google/gemini-2.5-flash+vision"
    # Kiểm tra payload gửi chứa image_url base64
    sent_user_msg = mock_post.call_args.kwargs["json"]["messages"][1]["content"]
    assert isinstance(sent_user_msg, list)
    assert any(part.get("type") == "image_url" for part in sent_user_msg)


def test_smart_organize_uses_cloud_ai_and_falls_back_on_http_401(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    organizer = isolated_env["organizer"]
    ai_provider = isolated_env["ai_provider"]

    sample = ws / "TaiLieuBiAn99.txt"
    sample.write_text("Sơ đồ kiến trúc microservices dùng Kafka và Kubernetes cho hệ thống thanh toán.", encoding="utf-8")
    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)

    row = isolated_env["repo"].get_file_by_path(str(sample))
    assert row is not None

    # Bật cấu hình Groq giả lập và kiểm tra SmartOrganizeEngine nhận quyết định từ Cloud AI
    ai_provider.config.provider = "openai_compat"
    ai_provider.config.openai_compat_enabled = True
    ai_provider.config.openai_compat_consent_given = True
    ai_provider.config.openai_compat_preset = "groq"
    ai_provider.config.openai_compat_base_url = "https://api.groq.com/openai/v1"
    ai_provider.config.openai_compat_model = "llama-3.3-70b-versatile"
    ai_provider._openai_key_getter = lambda: "gsk_fake_key"
    ai_provider.probe_status(force=True)

    cloud_reply = _mock_response(
        200,
        {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "folder_parts": ["Lập trình", "Kiến trúc Microservices"],
                                "filename": "Kien truc Microservices Kafka Kubernetes.txt",
                                "topic": "Kiến trúc Microservices",
                                "confidence": 0.95,
                                "reason": "Tài liệu kiến trúc Kafka & Kubernetes",
                            },
                            ensure_ascii=False,
                        )
                    }
                }
            ]
        },
    )
    with patch("gon_ai.ai.provider.httpx.post", return_value=cloud_reply):
        dec = organizer.classify_incoming_file(row, str(ws), rename_generic=True, use_llm=True)
    assert dec.rel_folder == r"Lập trình\Kiến trúc Microservices"
    assert dec.model_used == "groq:llama-3.3-70b-versatile"

    # Khi API trả HTTP 401 (key sai/hết hạn) -> tự fallback mượt mà về offline-nlp-v2 không crash
    unauth = _mock_response(401, {"error": {"message": "Invalid API Key"}})
    with patch("gon_ai.ai.provider.httpx.post", return_value=unauth):
        dec_fb = organizer.classify_incoming_file(row, str(ws), rename_generic=True, use_llm=True)
    assert dec_fb.model_used == "offline-nlp-v2"
    assert dec_fb.rel_folder


def test_build_plan_uses_gemini_vision_and_custom_instruction(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    organizer = isolated_env["organizer"]
    ai_provider = isolated_env["ai_provider"]

    # Tạo 1 ảnh không có OCR + 1 tài liệu văn bản mới
    img = ws / "z5999111222333_receipt.png"
    Image.new("RGB", (640, 480), color=(245, 245, 250)).save(img)
    doc = ws / "Document (88).txt"
    doc.write_text("Ghi chú chiến lược sản phẩm Q4 và kế hoạch ra mắt tính năng AI.", encoding="utf-8")

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)

    ai_provider.config.provider = "gemini"
    ai_provider.config.gemini_enabled = True
    ai_provider.config.gemini_consent_given = True
    ai_provider.config.gemini_model = "gemini-2.5-flash"
    ai_provider.config.enable_cloud_vision = True
    ai_provider._api_key_getter = lambda: "AIza-fake-key-test"
    ai_provider.probe_status(force=True)

    img_row = isolated_env["repo"].get_file_by_path(str(img))
    doc_row = isolated_env["repo"].get_file_by_path(str(doc))
    assert img_row is not None and doc_row is not None

    progress_msgs: list[str] = []
    saw_vision_payload = False
    saw_custom_instruction = False

    def _fake_post(url, *, json=None, headers=None, timeout=None):
        nonlocal saw_vision_payload, saw_custom_instruction
        parts = json["contents"][0]["parts"]
        user_txt = "".join(p.get("text", "") for p in parts)
        if any("inline_data" in p for p in parts):
            saw_vision_payload = True
            ans = {
                "folder_parts": ["Tài chính", "Biên lai ngân hàng"],
                "filename": "Bien lai chuyen khoan Techcombank.png",
                "topic": "Biên lai ngân hàng",
                "confidence": 0.96,
                "reason": "Gemini Vision nhận diện ảnh biên lai",
            }
            return _mock_response(200, {"candidates": [{"content": {"parts": [{"text": __import__('json').dumps(ans, ensure_ascii=False)}]}}]})

        if "Tách riêng biên lai ngân hàng" in user_txt:
            saw_custom_instruction = True
        ans = {
            "plan": [
                {
                    "id": int(doc_row["id"]),
                    "folder_parts": ["Công việc", "Chiến lược sản phẩm"],
                    "filename": "Chien luoc san pham Q4.txt",
                    "topic": "Chiến lược sản phẩm",
                    "confidence": 0.94,
                    "reason": "Gemini đọc nội dung chiến lược Q4",
                }
            ]
        }
        return _mock_response(200, {"candidates": [{"content": {"parts": [{"text": __import__('json').dumps(ans, ensure_ascii=False)}]}}]})

    with patch("gon_ai.ai.provider.httpx.post", side_effect=_fake_post):
        plan = organizer.build_plan(
            root_id,
            rename_generic_files=True,
            use_llm=True,
            custom_instruction="Tách riêng biên lai ngân hàng",
            on_progress=progress_msgs.append,
        )

    assert saw_vision_payload is True
    assert saw_custom_instruction is True
    assert "Cloud AI" in plan.model_used
    assert "LLM Cục bộ" not in plan.model_used
    assert len(progress_msgs) >= 2

    by_id = {it.file_id: it for it in plan.items}
    assert by_id[int(img_row["id"])].target_rel_folder == r"Tài chính\Biên lai ngân hàng"
    assert by_id[int(doc_row["id"])].target_rel_folder == r"Công việc\Chiến lược sản phẩm"
    assert by_id[int(doc_row["id"])].new_name == "Chien luoc san pham Q4.txt"

    # Kiểm tra kết quả Gemini đã được lưu ngược vào bảng file_ai_analysis
    refreshed_doc = isolated_env["repo"].get_file_by_id(int(doc_row["id"]))
    assert refreshed_doc["ai_topic"] == "Chiến lược sản phẩm"


def test_ai_junk_auditor_respects_user_keep_instruction_and_safety(isolated_env):
    ws: Path = isolated_env["workspace"]
    root_id = isolated_env["root_id"]
    indexer = isolated_env["indexer"]
    dup_det = isolated_env["dup"]
    junk_det = isolated_env["junk"]
    ai_provider = isolated_env["ai_provider"]
    junk_det.ai_provider = ai_provider

    indexer.index_root(root_id, str(ws), run_ocr=False, use_llm=False)
    dup_det.scan_all()

    ai_provider.config.provider = "gemini"
    ai_provider.config.gemini_enabled = True
    ai_provider.config.gemini_consent_given = True
    ai_provider.config.gemini_model = "gemini-2.5-flash"
    ai_provider._api_key_getter = lambda: "AIza-fake-key-test"
    ai_provider.probe_status(force=True)

    saw_instruction = False

    def _fake_audit(url, *, json=None, headers=None, timeout=None):
        nonlocal saw_instruction
        user_txt = json["contents"][0]["parts"][0]["text"]
        if "Giữ lại bộ cài VSCode" in user_txt:
            saw_instruction = True
        import json as _j
        # Phân tích danh sách payload gửi vào để trả về verdict thực tế theo tên tệp
        marker = "Danh sách mục nghi rác cần thẩm định:\n"
        cands = _j.loads(user_txt.split(marker, 1)[1])
        items = []
        for c in cands:
            if "vscode" in c["name"].lower():
                items.append({
                    "idx": c["idx"],
                    "verdict": "keep",
                    "reason": "Giữ lại bộ cài VSCode theo đúng yêu cầu người dùng",
                    "action": "Giữ lại theo yêu cầu",
                    "confidence": 0.97,
                })
            elif c["tier"] == 2 and c["cat"] in ("old_log", "duplicate_archive"):
                items.append({
                    "idx": c["idx"],
                    "verdict": "clean",
                    "reason": "Tệp log/nén cũ dư thừa an toàn chuyển Thùng rác",
                    "action": "AI xác nhận → Thùng rác",
                    "confidence": 0.94,
                })
            else:
                items.append({
                    "idx": c["idx"],
                    "verdict": "clean" if c["tier"] == 1 else "review",
                    "reason": "Đã xác minh bằng chứng thực tế",
                    "action": "Chuyển Thùng rác" if c["tier"] == 1 else "Xem lại",
                    "confidence": 0.92,
                })
        body = {"summary": "AI đã thẩm định xong và giữ lại VSCode theo yêu cầu của bạn.", "items": items}
        return _mock_response(200, {"candidates": [{"content": {"parts": [{"text": _j.dumps(body, ensure_ascii=False)}]}}]})

    with patch("gon_ai.ai.provider.httpx.post", side_effect=_fake_audit):
        findings = junk_det.analyze(use_llm=True, custom_instruction="Giữ lại bộ cài VSCode")

    assert saw_instruction is True
    assert "Cloud AI" in junk_det.last_ai_model
    assert "VSCode" in junk_det.last_ai_summary

    by_name = {f.file_name.lower(): f for f in findings}
    vscode_matches = [f for n, f in by_name.items() if "vscode" in n]
    assert len(vscode_matches) >= 1
    for vf in vscode_matches:
        assert vf.tier == 3
        assert vf.reclaimable_bytes == 0
        assert "[AI giữ lại]" in vf.reason


