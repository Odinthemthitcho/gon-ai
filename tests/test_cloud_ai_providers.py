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
