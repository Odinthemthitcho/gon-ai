"""Hằng số hệ thống, phân loại định dạng và danh sách đường dẫn bảo vệ của GỌN AI."""

from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "GỌN AI"
APP_SLUG = "GonAI"
APP_VERSION = "1.0.0"
APP_ORG = "GonAI Studio"

def get_default_data_dir() -> Path:
    """Thư mục lưu dữ liệu ứng dụng theo chuẩn Windows (%LOCALAPPDATA%\\GonAI)."""
    override = os.environ.get("GON_AI_DATA_DIR")
    if override:
        p = Path(override)
        p.mkdir(parents=True, exist_ok=True)
        return p
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        p = Path(local_app_data) / APP_SLUG
    else:
        p = Path.home() / ".gon_ai"
    p.mkdir(parents=True, exist_ok=True)
    return p


# Phân loại phần mở rộng chi tiết
EXTENSION_CATEGORIES: dict[str, str] = {
    # Tài liệu
    ".pdf": "document", ".doc": "document", ".docx": "document", ".rtf": "document",
    ".odt": "document", ".txt": "document", ".md": "document", ".markdown": "document",
    ".xls": "document", ".xlsx": "document", ".csv": "document", ".tsv": "document",
    ".ods": "document", ".ppt": "document", ".pptx": "document", ".odp": "document",
    ".epub": "document", ".tex": "document", ".bib": "document",
    # Hình ảnh
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".gif": "image", ".bmp": "image", ".tif": "image", ".tiff": "image",
    ".svg": "image", ".ico": "image", ".heic": "image", ".heif": "image",
    ".psd": "image", ".ai": "image", ".raw": "image", ".cr2": "image", ".nef": "image",
    # Video
    ".mp4": "video", ".mkv": "video", ".avi": "video", ".mov": "video",
    ".wmv": "video", ".flv": "video", ".webm": "video", ".m4v": "video",
    ".mpeg": "video", ".mpg": "video", ".3gp": "video",
    # Âm thanh
    ".mp3": "audio", ".wav": "audio", ".flac": "audio", ".aac": "audio",
    ".ogg": "audio", ".opus": "audio", ".m4a": "audio", ".wma": "audio", ".mid": "audio",
    # Mã nguồn & cấu hình lập trình
    ".py": "code", ".pyw": "code", ".js": "code", ".mjs": "code", ".cjs": "code",
    ".ts": "code", ".tsx": "code", ".jsx": "code", ".java": "code", ".kt": "code",
    ".cs": "code", ".cpp": "code", ".cc": "code", ".cxx": "code", ".c": "code",
    ".h": "code", ".hpp": "code", ".go": "code", ".rs": "code", ".dart": "code",
    ".swift": "code", ".php": "code", ".rb": "code", ".sql": "code", ".sh": "code",
    ".ps1": "code", ".bat": "code", ".cmd": "code", ".html": "code", ".htm": "code",
    ".css": "code", ".scss": "code", ".less": "code", ".vue": "code", ".svelte": "code",
    ".json": "code", ".yaml": "code", ".yml": "code", ".toml": "code", ".xml": "code",
    ".ini": "code", ".ipynb": "code", ".r": "code", ".m": "code", ".vhd": "code", ".v": "code",
    # Kỹ thuật, CAD, Điện tử & LTspice
    ".asc": "engineering", ".asy": "engineering", ".plt": "engineering", ".raw": "engineering",
    ".sub": "engineering", ".lib": "engineering", ".cir": "engineering", ".net": "engineering",
    ".dwg": "engineering", ".dxf": "engineering", ".step": "engineering", ".stp": "engineering",
    ".iges": "engineering", ".igs": "engineering", ".stl": "engineering", ".obj": "engineering",
    ".3mf": "engineering", ".sldprt": "engineering", ".sldasm": "engineering", ".f3d": "engineering",
    ".kicad_pcb": "engineering", ".kicad_sch": "engineering", ".kicad_pro": "engineering",
    ".sch": "engineering", ".pcb": "engineering", ".schdoc": "engineering", ".pcbdoc": "engineering",
    ".gbr": "engineering", ".pdsprj": "engineering", ".ms14": "engineering",
    # File nén
    ".zip": "archive", ".rar": "archive", ".7z": "archive", ".tar": "archive",
    ".gz": "archive", ".bz2": "archive", ".xz": "archive", ".iso": "archive", ".cab": "archive",
    # Bộ cài đặt
    ".exe": "installer", ".msi": "installer", ".msix": "installer", ".appx": "installer",
    ".dmg": "installer", ".pkg": "installer", ".deb": "installer", ".apk": "installer",
    ".inf": "installer", ".sys": "installer",
}

CATEGORY_LABELS_VI: dict[str, str] = {
    "document": "Tài liệu",
    "image": "Hình ảnh",
    "video": "Video",
    "audio": "Âm thanh",
    "code": "Mã nguồn",
    "engineering": "Kỹ thuật & CAD",
    "archive": "Tệp nén",
    "installer": "Cài đặt & Ứng dụng",
    "other": "Khác",
}

COLOR_TAGS: list[tuple[str, str, str]] = [
    ("none", "Không gắn thẻ", "#94A3B8"),
    ("teal", "Ngọc Gọn", "#0F766E"),
    ("blue", "Xanh dương", "#2563EB"),
    ("emerald", "Xanh lá", "#15803D"),
    ("amber", "Hổ phách", "#D97706"),
    ("rose", "Đỏ hồng", "#E11D48"),
    ("violet", "Tím trầm", "#7C3AED"),
]

# Các thư mục hệ thống Windows TUYỆT ĐỐI CẤM can thiệp
SYSTEM_PROTECTED_PREFIXES: tuple[str, ...] = (
    "c:\\windows",
    "c:\\program files",
    "c:\\program files (x86)",
    "c:\\programdata",
    "c:\\$recycle.bin",
    "c:\\system volume information",
    "c:\\recovery",
    "c:\\perflogs",
    "c:\\boot",
    "c:\\intel",
    "c:\\msocache",
)

# Tên thư mục luôn coi là thư mục hệ thống / phát triển cần bảo vệ cấu trúc bên trong
DEV_PROJECT_MARKER_FILES: frozenset[str] = frozenset({
    "package.json", "pyproject.toml", "setup.py", "requirements.txt", "poetry.lock",
    "cargo.toml", "go.mod", "pom.xml", "build.gradle", "build.gradle.kts",
    "pubspec.yaml", "cmakelists.txt", "makefile", "composer.json", "gemfile",
    "docker-compose.yml", "dockerfile", "tsconfig.json", "vite.config.ts",
    "next.config.js", "next.config.mjs", "angular.json", "mix.exs",
})

DEV_PROJECT_MARKER_EXTS: frozenset[str] = frozenset({
    ".sln", ".csproj", ".vbproj", ".fsproj", ".vcxproj", ".xcodeproj", ".kicad_pro",
})

DEV_PROTECTED_DIR_NAMES: frozenset[str] = frozenset({
    ".git", ".svn", ".hg", ".bzr", "node_modules", ".venv", "venv", "env",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".idea", ".vscode", ".vs", "bin", "obj", "target", ".gradle", ".dart_tool",
    ".next", ".nuxt", "site-packages", "dist-packages",
})

CLOUD_SYNC_DIR_NAMES: frozenset[str] = frozenset({
    "onedrive", "onedrive - personal", "google drive", "my drive",
    "dropbox", "iclouddrive", "icloud drive", "box", "box sync",
    "nextcloud", "owncloud", "mega", "pcloud", "syncthing",
})

WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})

# Phần mở rộng tải xuống dang dở
PARTIAL_DOWNLOAD_EXTS: frozenset[str] = frozenset({
    ".crdownload", ".part", ".partial", ".download", ".!ut", ".!qb", ".opdownload", ".aria2",
})

TEMP_EXTS: frozenset[str] = frozenset({
    ".tmp", ".temp", ".bak", ".old", ".orig", ".swp", ".swo", ".dmp", ".chk",
})

LOG_EXTS: frozenset[str] = frozenset({
    ".log", ".etl", ".trace",
})


def classify_extension(ext: str) -> str:
    """Trả về loại file chuẩn hóa từ phần mở rộng."""
    if not ext:
        return "other"
    e = ext.lower()
    if not e.startswith("."):
        e = "." + e
    return EXTENSION_CATEGORIES.get(e, "other")


def format_size(num_bytes: int | float | None) -> str:
    """Định dạng dung lượng theo chuẩn dễ đọc tiếng Việt (B, KB, MB, GB, TB)."""
    if num_bytes is None or num_bytes < 0:
        return "0 B"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB", "PB"):
        if val < 1024.0 or unit == "PB":
            if unit == "B":
                return f"{int(val)} B"
            return f"{val:,.2f} {unit}".replace(",", ".")
        val /= 1024.0
    return f"{int(num_bytes)} B"
