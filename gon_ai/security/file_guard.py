"""FileGuard — Kiểm tra khóa tệp, kiểm tra thay đổi trước thao tác, Recycle Bin an toàn và chuẩn hóa tên Windows."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import re
import sys

from send2trash import send2trash

from gon_ai.constants import WINDOWS_RESERVED_NAMES

_ILLEGAL_WIN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MULTISPACE = re.compile(r"\s+")


class FileSafetyError(RuntimeError):
    """Lỗi vi phạm nguyên tắc bảo vệ dữ liệu."""


class FileLockedError(FileSafetyError):
    """Tệp đang được ứng dụng khác mở hoặc khóa."""


class FileChangedError(FileSafetyError):
    """Tệp đã thay đổi kể từ lúc phân tích."""


class RecycleBinError(FileSafetyError):
    """Không thể chuyển tệp vào Recycle Bin của Windows (tuyệt đối không fallback sang xóa vĩnh viễn)."""


def is_file_locked(path: str | Path) -> bool:
    """Kiểm tra xem tệp có đang bị tiến trình khác giữ khóa đọc/ghi trên Windows hay không."""
    p = str(path)
    if not os.path.exists(p) or os.path.isdir(p):
        return False

    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.LPVOID,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        kernel32.CreateFileW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        GENERIC_READ = 0x80000000
        GENERIC_WRITE = 0x40000000
        OPEN_EXISTING = 3
        FILE_ATTRIBUTE_NORMAL = 0x80
        INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

        # dwShareMode = 0 yêu cầu quyền độc quyền để xác nhận không ai đang mở file
        handle = kernel32.CreateFileW(
            p,
            GENERIC_READ | GENERIC_WRITE,
            0,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL,
            None,
        )
        if handle == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            # 32 = ERROR_SHARING_VIOLATION, 33 = ERROR_LOCK_VIOLATION
            if err in (32, 33):
                return True
            # 5 = ERROR_ACCESS_DENIED (có thể file read-only hoặc bị từ chối quyền)
            if err == 5:
                h_ro = kernel32.CreateFileW(
                    p,
                    GENERIC_READ,
                    0,
                    None,
                    OPEN_EXISTING,
                    FILE_ATTRIBUTE_NORMAL,
                    None,
                )
                if h_ro == INVALID_HANDLE_VALUE:
                    return True
                kernel32.CloseHandle(h_ro)
                return False
            return False
        kernel32.CloseHandle(handle)
        return False

    try:
        with open(p, "r+b"):
            return False
    except OSError:
        return True


def compute_sha256_streaming(path: str | Path, chunk_size: int = 262144) -> str:
    """Tính SHA-256 theo từng khối (256KB) để không tải toàn bộ file lớn vào RAM."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def verify_file_unchanged(
    path: str | Path,
    expected_size: int | None,
    expected_mtime_ns: int | None,
    expected_sha256: str | None = None,
) -> None:
    """Xác minh file không bị chỉnh sửa kể từ lúc phân tích trước khi di chuyển/xóa."""
    p = Path(path)
    if not p.exists():
        raise FileChangedError(f"Tệp không còn tồn tại: {p}")
    st = p.stat()
    if expected_size is not None and st.st_size != expected_size:
        raise FileChangedError(
            f"Dung lượng tệp đã thay đổi kể từ lúc phân tích ({expected_size} -> {st.st_size} bytes): {p.name}"
        )
    if expected_mtime_ns is not None and abs(st.st_mtime_ns - expected_mtime_ns) > 1_000_000:
        raise FileChangedError(f"Thời gian sửa đổi tệp đã thay đổi kể từ lúc phân tích: {p.name}")
    if expected_sha256:
        actual = compute_sha256_streaming(p)
        if actual != expected_sha256:
            raise FileChangedError(f"Nội dung SHA-256 của tệp đã thay đổi: {p.name}")


def send_to_recycle_bin_safe(path: str | Path) -> None:
    """Chuyển tệp/thư mục vào Recycle Bin của Windows.

    Yêu cầu bắt buộc:
    - Nếu không thể chuyển vào Recycle Bin, PHẢI dừng và báo lỗi RecycleBinError.
    - TUYỆT ĐỐI KHÔNG fallback sang os.remove / shutil.rmtree (xóa vĩnh viễn).
    """
    p = os.path.abspath(str(path))
    if not os.path.exists(p):
        raise FileChangedError(f"Đường dẫn không tồn tại: {p}")
    if os.path.isfile(p) and is_file_locked(p):
        raise FileLockedError(f"Tệp đang được ứng dụng khác sử dụng, không thể di chuyển vào Thùng rác: {p}")

    # Kiểm tra trước đường dẫn UNC / mạng vì Recycle Bin Windows không hỗ trợ UNC share
    if p.startswith("\\\\"):
        raise RecycleBinError(
            "Không thể chuyển tệp trên ổ đĩa mạng (UNC) vào Recycle Bin. Đã dừng để bảo vệ dữ liệu."
        )

    try:
        send2trash(p)
    except Exception as exc:
        raise RecycleBinError(
            f"Không thể chuyển vào Recycle Bin của Windows ({exc}). Đã dừng thao tác, KHÔNG xóa vĩnh viễn."
        ) from exc

    if os.path.exists(p):
        raise RecycleBinError(
            f"Thao tác Recycle Bin không hoàn tất cho '{p}'. Đã dừng để bảo vệ dữ liệu."
        )


def sanitize_windows_filename(name: str, max_length: int = 110, fallback: str = "Tai lieu") -> str:
    """Làm sạch tên file hợp lệ với Windows, giữ nguyên tiếng Việt Unicode."""
    cleaned = _ILLEGAL_WIN_CHARS.sub(" ", name)
    cleaned = _MULTISPACE.sub(" ", cleaned).strip(" .")
    if not cleaned:
        cleaned = fallback
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip(" .")
    upper = cleaned.upper()
    if upper in WINDOWS_RESERVED_NAMES:
        cleaned = f"{cleaned}_file"
    return cleaned


def resolve_non_conflicting_path(target: str | Path) -> Path:
    """Trả về đường dẫn không trùng lặp (thêm ' (1)', ' (2)'...) để KHÔNG BAO GIỜ ghi đè dữ liệu."""
    p = Path(target)
    if not p.exists():
        return p
    stem = p.stem
    suffix = p.suffix
    parent = p.parent
    counter = 1
    while True:
        candidate = parent / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def has_sufficient_disk_space(target_dir: str | Path, required_bytes: int, safety_margin_mb: int = 50) -> bool:
    """Kiểm tra ổ đĩa đích còn đủ dung lượng trống trước khi sao chép / di chuyển khác ổ."""
    try:
        free_bytes = get_drive_free_space(target_dir)
        return free_bytes >= (required_bytes + safety_margin_mb * 1024 * 1024)
    except OSError:
        return True


def get_drive_free_space(path: str | Path) -> int:
    """Lấy dung lượng trống thực tế của ổ đĩa chứa đường dẫn."""
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    if sys.platform == "win32":
        free_avail = ctypes.c_ulonglong(0)
        total = ctypes.c_ulonglong(0)
        total_free = ctypes.c_ulonglong(0)
        ok = ctypes.windll.kernel32.GetDiskFreeSpaceExW(
            ctypes.c_wchar_p(str(p)),
            ctypes.byref(free_avail),
            ctypes.byref(total),
            ctypes.byref(total_free),
        )
        if ok:
            return int(free_avail.value)
    import shutil
    return shutil.disk_usage(str(p)).free
