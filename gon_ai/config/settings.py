"""Quản lý cấu hình ứng dụng GỌN AI (JSON có kiểm kiểu + DPAPI cho khóa bí mật)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from pathlib import Path
import sys
from typing import Any

from gon_ai.constants import get_default_data_dir
from gon_ai.security.dpapi import decrypt_secret, encrypt_secret, is_encrypted_secret


@dataclass
class NamingRuleConfig:
    """Quy tắc đặt tên file có thể tùy chỉnh bởi người dùng."""
    template: str = "{title}"
    include_date_prefix: bool = False
    date_format: str = "%Y-%m-%d"
    separator: str = " "
    preserve_meaningful_names: bool = True
    max_length: int = 110
    lowercase_extension: bool = True


@dataclass
class PerformanceConfig:
    """Giới hạn tài nguyên cho chế độ quét nền & xử lý dữ liệu lớn."""
    max_scan_workers: int = 4
    max_cpu_percent: int = 75
    max_ram_percent: int = 80
    power_saving_mode: bool = False
    pause_on_low_battery: bool = True
    low_battery_threshold: int = 20
    pause_when_system_busy: bool = True
    max_content_extract_mb: int = 25
    io_throttle_ms: int = 0


@dataclass
class AIConfig:
    """Cấu hình Cloud AI đa nhà cung cấp (Gemini 2.5 + Vision, Groq, OpenRouter, DeepSeek, OpenAI) & Offline NLP dự phòng."""
    provider: str = "auto"  # "auto", "gemini", "openai_compat", "offline"
    # Google Gemini API (Khuyên dùng — hỗ trợ Vision đa phương thức)
    gemini_enabled: bool = True
    gemini_consent_given: bool = False
    gemini_model: str = "gemini-2.5-flash"
    gemini_api_key_encrypted: str = ""
    # OpenAI-Compatible Cloud API (Groq / OpenRouter / DeepSeek / OpenAI / Custom)
    openai_compat_enabled: bool = False
    openai_compat_consent_given: bool = False
    openai_compat_preset: str = "groq"  # "groq", "openrouter", "deepseek", "openai", "custom"
    openai_compat_base_url: str = "https://api.groq.com/openai/v1"
    openai_compat_model: str = "llama-3.3-70b-versatile"
    openai_compat_api_key_encrypted: str = ""
    # Tùy chọn nâng cao
    enable_cloud_vision: bool = True
    enable_ocr: bool = True
    lazy_load_models: bool = True
    auto_classify_confidence: float = 0.80
    # Tương thích ngược cấu hình cũ (không dùng mặc định)
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_vision_model: str = "qwen2.5vl:3b"
    ollama_embed_model: str = "bge-m3"


@dataclass
class AutomationConfig:
    """Cấu hình tự động hóa và theo dõi thời gian thực."""
    default_mode: str = "semi_auto"  # "manual", "semi_auto" (mặc định), "auto"
    realtime_watch: bool = True
    settle_seconds: float = 2.5
    scheduled_junk_scan_hours: int = 24
    scheduled_dup_scan_hours: int = 72
    weekly_report_enabled: bool = True
    minimize_to_tray: bool = True
    start_with_windows: bool = False


@dataclass
class PetAutopilotConfig:
    """Cấu hình chế độ Thú cưng Tự chủ & Cổng Lọc Tức Thì (Bé Gọn)."""
    enabled: bool = True
    show_floating_pet: bool = True
    pet_name: str = "Bé Gọn"
    instant_gatekeeper_enabled: bool = True
    auto_arm_downloads_gate: bool = True
    auto_block_duplicate_on_arrival: bool = True
    auto_organize_files: bool = True
    auto_rename_generic: bool = True
    auto_clean_tier1_junk_to_bin: bool = True
    auto_dedup_exact_to_bin: bool = False
    gate_settle_seconds: float = 0.5
    patrol_interval_minutes: int = 10
    autopilot_confidence: float = 0.62
    pet_pos_x: int = -1
    pet_pos_y: int = -1


@dataclass
class AppSettings:
    """Toàn bộ cấu hình bền vững của GỌN AI."""
    theme_mode: str = "system"  # "system", "light", "dark"
    use_mica_effect: bool = True
    sidebar_collapsed: bool = False
    inspector_visible: bool = True
    demo_mode_enabled: bool = False
    excluded_paths: list[str] = field(default_factory=list)
    naming: NamingRuleConfig = field(default_factory=NamingRuleConfig)
    performance: PerformanceConfig = field(default_factory=PerformanceConfig)
    ai: AIConfig = field(default_factory=AIConfig)
    automation: AutomationConfig = field(default_factory=AutomationConfig)
    pet: PetAutopilotConfig = field(default_factory=PetAutopilotConfig)


class SettingsManager:
    """Tải, lưu, xác thực cấu hình và mã hóa khóa API qua Windows DPAPI."""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or get_default_data_dir()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.settings_path = self.data_dir / "settings.json"
        self.settings = self.load()

    def load(self) -> AppSettings:
        if not self.settings_path.exists():
            return AppSettings()
        try:
            raw: dict[str, Any] = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except Exception:
            return AppSettings()

        def _merge(cls, data: dict[str, Any] | None):
            if not isinstance(data, dict):
                return cls()
            valid = {f: data[f] for f in cls.__dataclass_fields__ if f in data}
            return cls(**valid)

        ai_cfg = _merge(AIConfig, raw.get("ai"))
        # Tự động nâng cấp model Gemini đời cũ đã bị Google ngừng hỗ trợ (2.0 / 1.5) sang 2.5 Flash
        if ai_cfg.gemini_model in ("", "gemini-2.0-flash", "gemini-2.0-flash-exp", "gemini-1.5-flash", "gemini-1.5-pro"):
            ai_cfg.gemini_model = "gemini-2.5-flash"
        # Bảo mật: nếu có khóa dạng văn bản thô bị chèn thủ công, lập tức xóa bỏ
        if ai_cfg.gemini_api_key_encrypted and not is_encrypted_secret(ai_cfg.gemini_api_key_encrypted):
            ai_cfg.gemini_api_key_encrypted = ""
        if ai_cfg.openai_compat_api_key_encrypted and not is_encrypted_secret(ai_cfg.openai_compat_api_key_encrypted):
            ai_cfg.openai_compat_api_key_encrypted = ""

        return AppSettings(
            theme_mode=raw.get("theme_mode", "system"),
            use_mica_effect=bool(raw.get("use_mica_effect", True)),
            sidebar_collapsed=bool(raw.get("sidebar_collapsed", False)),
            inspector_visible=bool(raw.get("inspector_visible", True)),
            demo_mode_enabled=bool(raw.get("demo_mode_enabled", False)),
            excluded_paths=list(raw.get("excluded_paths", [])),
            naming=_merge(NamingRuleConfig, raw.get("naming")),
            performance=_merge(PerformanceConfig, raw.get("performance")),
            ai=ai_cfg,
            automation=_merge(AutomationConfig, raw.get("automation")),
            pet=_merge(PetAutopilotConfig, raw.get("pet")),
        )

    def save(self) -> None:
        payload = asdict(self.settings)
        # Ghi an toàn kiểu atomic (file tạm -> replace)
        tmp_path = self.settings_path.with_suffix(".json.tmp")
        tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.settings_path)

    def set_gemini_api_key(self, plaintext_key: str) -> None:
        if not plaintext_key.strip():
            self.settings.ai.gemini_api_key_encrypted = ""
        else:
            self.settings.ai.gemini_api_key_encrypted = encrypt_secret(plaintext_key.strip())
        self.save()

    def get_gemini_api_key(self) -> str:
        return decrypt_secret(self.settings.ai.gemini_api_key_encrypted)

    def set_openai_compat_api_key(self, plaintext_key: str) -> None:
        if not plaintext_key.strip():
            self.settings.ai.openai_compat_api_key_encrypted = ""
        else:
            self.settings.ai.openai_compat_api_key_encrypted = encrypt_secret(plaintext_key.strip())
        self.save()

    def get_openai_compat_api_key(self) -> str:
        return decrypt_secret(self.settings.ai.openai_compat_api_key_encrypted)

    def set_start_with_windows(self, enabled: bool, executable_cmd: str | None = None) -> tuple[bool, str]:
        """Bật/tắt khởi động cùng Windows qua HKCU Run (không cần quyền Administrator)."""
        self.settings.automation.start_with_windows = enabled
        self.save()
        if sys.platform != "win32":
            return False, "Chỉ hỗ trợ trên Windows."
        try:
            import winreg

            key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    cmd = executable_cmd or f'"{sys.executable}" -m gon_ai --minimized'
                    winreg.SetValueEx(key, "GonAI", 0, winreg.REG_SZ, cmd)
                else:
                    try:
                        winreg.DeleteValue(key, "GonAI")
                    except FileNotFoundError:
                        pass
            return True, "Đã cập nhật khởi động cùng Windows."
        except Exception as exc:
            return False, f"Không thể cập nhật Registry người dùng: {exc}"
