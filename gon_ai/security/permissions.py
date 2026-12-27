"""PermissionManager — Bảo vệ tuyệt đối thư mục hệ thống, Cloud Sync, dự án lập trình và Symlink/Junction."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
import stat
import sys

from gon_ai.constants import (
    CLOUD_SYNC_DIR_NAMES,
    DEV_PROJECT_MARKER_EXTS,
    DEV_PROJECT_MARKER_FILES,
    DEV_PROTECTED_DIR_NAMES,
    SYSTEM_PROTECTED_PREFIXES,
)


class ProtectionReason(str, Enum):
    ALLOWED = "allowed"
    OUTSIDE_MANAGED_ROOTS = "outside_managed_roots"
    SYSTEM_PATH = "system_path"
    USER_EXCLUDED = "user_excluded"
    CLOUD_SYNC = "cloud_sync"
    DEV_PROJECT_INTERNAL = "dev_project_internal"
    SYMLINK_OUTSIDE_SCOPE = "symlink_outside_scope"
    SYMLINK_OR_REPARSE = "symlink_or_reparse"


@dataclass(frozen=True)
class AccessDecision:
    allowed: bool
    reason: ProtectionReason
    message: str


def normalize_win_path(path: str | Path) -> str:
    """Chuẩn hóa đường dẫn tuyệt đối theo Windows (không tự ý đi qua symlink)."""
    return os.path.normcase(os.path.abspath(str(path)))


def is_reparse_point(path: str | Path) -> bool:
    """Phát hiện symbolic link hoặc Windows NTFS Junction / Mount Point."""
    try:
        if os.path.islink(path):
            return True
        if sys.platform == "win32":
            st = os.lstat(path)
            attrs = getattr(st, "st_file_attributes", 0)
            # FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
            return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except OSError:
        return False
    return False


def get_dir_identity(path: str | Path) -> tuple[int, int] | None:
    """Trả về (st_dev, st_ino) của thư mục để chống vòng lặp symlink/junction."""
    try:
        st = os.stat(path)
        return (st.st_dev, st.st_ino)
    except OSError:
        return None


class PermissionManager:
    """Kiểm soát quyền đọc/ghi/di chuyển/xóa của GỌN AI trên hệ thống tập tin."""

    def __init__(
        self,
        allowed_roots: list[str | Path] | None = None,
        excluded_paths: list[str | Path] | None = None,
    ) -> None:
        self._allowed_roots: list[str] = []
        self._excluded_paths: list[str] = []
        self._dev_root_cache: dict[str, bool] = {}
        self.set_allowed_roots(allowed_roots or [])
        self.set_excluded_paths(excluded_paths or [])

    def set_allowed_roots(self, roots: list[str | Path]) -> None:
        cleaned: list[str] = []
        for r in roots:
            norm = normalize_win_path(r)
            if not self.is_system_protected(norm):
                cleaned.append(norm)
        self._allowed_roots = sorted(set(cleaned))

    def set_excluded_paths(self, paths: list[str | Path]) -> None:
        self._excluded_paths = sorted({normalize_win_path(p) for p in paths if p})

    @property
    def allowed_roots(self) -> list[str]:
        return list(self._allowed_roots)

    @property
    def excluded_paths(self) -> list[str]:
        return list(self._excluded_paths)

    @staticmethod
    def _is_subpath(child_norm: str, parent_norm: str) -> bool:
        if child_norm == parent_norm:
            return True
        sep = os.sep
        p = parent_norm if parent_norm.endswith(sep) else parent_norm + sep
        return child_norm.startswith(p)

    def is_system_protected(self, path: str | Path) -> bool:
        """Chặn tuyệt đối thư mục hệ điều hành, Program Files, AppData hệ thống, Registry."""
        norm = normalize_win_path(path)
        # Không cho phép thêm thẳng toàn bộ ổ đĩa hệ thống (VD: C:\) làm root tự động sửa đổi
        if len(norm) <= 3 and norm.endswith(":\\"):
            # Chỉ ổ đĩa C:\ là ổ hệ điều hành mặc định bị chặn thêm trực tiếp làm root chỉnh sửa
            win_drive = normalize_win_path(os.environ.get("SystemDrive", "C:") + "\\")
            if norm == win_drive:
                return True

        for prefix in SYSTEM_PROTECTED_PREFIXES:
            if self._is_subpath(norm, normalize_win_path(prefix)):
                return True

        # Bảo vệ thư mục ứng dụng quan trọng trong AppData của Windows / hệ thống
        appdata_local = os.environ.get("LOCALAPPDATA", "")
        appdata_roaming = os.environ.get("APPDATA", "")
        for base in (appdata_local, appdata_roaming):
            if not base:
                continue
            for sub in ("Microsoft", "Packages", "Programs", "Windows", "GonAI"):
                protected = normalize_win_path(os.path.join(base, sub))
                if self._is_subpath(norm, protected):
                    return True

        # Bảo vệ đường dẫn Registry nếu có ai truyền vào
        upper = str(path).upper()
        if any(upper.startswith(hive) for hive in ("HKEY_", "HKLM\\", "HKCU\\", "HKCR\\", "HKU\\")):
            return True

        return False

    def is_cloud_sync_path(self, path: str | Path) -> bool:
        """Nhận diện thư mục đồng bộ đám mây (OneDrive, Google Drive, Dropbox, iCloud...)."""
        p = Path(path)
        parts_lower = [part.lower() for part in p.parts]
        for part in parts_lower:
            if part in CLOUD_SYNC_DIR_NAMES:
                return True
            if part.startswith("onedrive -") or part.startswith("google drive"):
                return True
        # Kiểm tra biến môi trường OneDrive của Windows
        for env_key in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
            val = os.environ.get(env_key)
            if val and self._is_subpath(normalize_win_path(path), normalize_win_path(val)):
                return True
        return False

    def _dir_is_dev_project_root(self, dir_path: str) -> bool:
        norm = normalize_win_path(dir_path)
        cached = self._dev_root_cache.get(norm)
        if cached is not None:
            return cached

        result = False
        try:
            with os.scandir(dir_path) as it:
                for entry in it:
                    name_low = entry.name.lower()
                    if entry.is_dir(follow_symlinks=False) and name_low in (".git", ".svn", ".hg"):
                        result = True
                        break
                    if entry.is_file(follow_symlinks=False):
                        if name_low in DEV_PROJECT_MARKER_FILES:
                            result = True
                            break
                        _, ext = os.path.splitext(name_low)
                        if ext in DEV_PROJECT_MARKER_EXTS:
                            result = True
                            break
        except OSError:
            result = False

        self._dev_root_cache[norm] = result
        return result

    def is_inside_dev_project(self, path: str | Path) -> tuple[bool, str | None]:
        """Kiểm tra file/thư mục có nằm trong dự án lập trình / Git / venv hay không."""
        p = Path(os.path.abspath(str(path)))
        # 1. Kiểm tra tên thư mục đặc trưng (.git, node_modules, venv, __pycache__...)
        for part in p.parts:
            if part.lower() in DEV_PROTECTED_DIR_NAMES:
                return True, part

        # 2. Đi ngược lên tới root quản lý để xem có nằm trong project repo hay không
        stop_roots = set(self._allowed_roots)
        curr = p if p.is_dir() else p.parent
        checked = 0
        while checked < 25:
            norm_curr = normalize_win_path(curr)
            if self._dir_is_dev_project_root(str(curr)):
                return True, str(curr)
            if norm_curr in stop_roots or curr.parent == curr:
                break
            curr = curr.parent
            checked += 1

        return False, None

    def clear_cache(self) -> None:
        self._dev_root_cache.clear()

    def is_within_allowed_roots(self, path: str | Path) -> bool:
        norm = normalize_win_path(path)
        return any(self._is_subpath(norm, root) for root in self._allowed_roots)

    def is_user_excluded(self, path: str | Path) -> bool:
        norm = normalize_win_path(path)
        return any(self._is_subpath(norm, exc) for exc in self._excluded_paths)

    def validate_root_addition(self, root_path: str | Path) -> AccessDecision:
        """Kiểm tra một thư mục có an toàn để thêm vào danh sách quản lý hay không."""
        if not root_path or not os.path.isdir(root_path):
            return AccessDecision(False, ProtectionReason.OUTSIDE_MANAGED_ROOTS, "Thư mục không tồn tại.")
        if self.is_system_protected(root_path):
            return AccessDecision(
                False,
                ProtectionReason.SYSTEM_PATH,
                "Không thể quản lý thư mục hệ thống Windows, Program Files hoặc thư mục ứng dụng hệ thống.",
            )
        if is_reparse_point(root_path):
            return AccessDecision(
                False,
                ProtectionReason.SYMLINK_OR_REPARSE,
                "Không hỗ trợ thêm trực tiếp symbolic link hoặc junction làm thư mục gốc.",
            )
        return AccessDecision(True, ProtectionReason.ALLOWED, "Hợp lệ.")

    def check_read_access(self, path: str | Path) -> AccessDecision:
        """Kiểm tra quyền quét/đọc (chặn vùng hệ thống và symlink trỏ ra ngoài phạm vi)."""
        if self.is_system_protected(path):
            return AccessDecision(False, ProtectionReason.SYSTEM_PATH, "Đường dẫn thuộc vùng bảo vệ hệ thống.")
        if self.is_user_excluded(path):
            return AccessDecision(False, ProtectionReason.USER_EXCLUDED, "Đường dẫn nằm trong danh sách loại trừ.")
        if self._allowed_roots and not self.is_within_allowed_roots(path):
            return AccessDecision(
                False,
                ProtectionReason.OUTSIDE_MANAGED_ROOTS,
                "Đường dẫn nằm ngoài các thư mục đã cấp phép.",
            )
        if is_reparse_point(path):
            try:
                real = os.path.realpath(path)
                if self.is_system_protected(real) or (
                    self._allowed_roots and not self.is_within_allowed_roots(real)
                ):
                    return AccessDecision(
                        False,
                        ProtectionReason.SYMLINK_OUTSIDE_SCOPE,
                        "Liên kết trỏ ra ngoài phạm vi thư mục được cho phép.",
                    )
            except OSError:
                return AccessDecision(
                    False,
                    ProtectionReason.SYMLINK_OUTSIDE_SCOPE,
                    "Không thể xác minh đích đến của liên kết.",
                )
        return AccessDecision(True, ProtectionReason.ALLOWED, "Được phép đọc.")

    def check_mutation_access(
        self,
        path: str | Path,
        *,
        allow_dev_project: bool = False,
        allow_cloud_sync: bool = False,
        require_within_roots: bool = True,
    ) -> AccessDecision:
        """Kiểm tra nghiêm ngặt trước khi di chuyển, đổi tên hoặc chuyển vào Thùng rác."""
        if self.is_system_protected(path):
            return AccessDecision(
                False,
                ProtectionReason.SYSTEM_PATH,
                "Chặn thao tác: tệp thuộc khu vực bảo vệ hệ thống Windows.",
            )
        if self.is_user_excluded(path):
            return AccessDecision(
                False,
                ProtectionReason.USER_EXCLUDED,
                "Chặn thao tác: đường dẫn nằm trong danh sách loại trừ.",
            )
        if require_within_roots and not self.is_within_allowed_roots(path):
            return AccessDecision(
                False,
                ProtectionReason.OUTSIDE_MANAGED_ROOTS,
                "Chặn thao tác: đường dẫn nằm ngoài các thư mục người dùng cho phép.",
            )
        if is_reparse_point(path):
            return AccessDecision(
                False,
                ProtectionReason.SYMLINK_OR_REPARSE,
                "Chặn thao tác: không tự ý thay đổi symbolic link hoặc junction.",
            )
        if not allow_cloud_sync and self.is_cloud_sync_path(path):
            return AccessDecision(
                False,
                ProtectionReason.CLOUD_SYNC,
                "Chặn thao tác tự động: thư mục thuộc vùng đồng bộ đám mây (OneDrive/Google Drive/Dropbox...).",
            )
        if not allow_dev_project:
            in_dev, marker = self.is_inside_dev_project(path)
            if in_dev:
                return AccessDecision(
                    False,
                    ProtectionReason.DEV_PROJECT_INTERNAL,
                    f"Chặn thao tác: dữ liệu thuộc cấu trúc bên trong dự án lập trình ({marker}).",
                )
        return AccessDecision(True, ProtectionReason.ALLOWED, "Được phép thao tác an toàn.")
