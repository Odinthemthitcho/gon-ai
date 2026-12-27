"""Mã hóa bí mật (API Key) an toàn bằng Windows DPAPI (CryptProtectData).

Tuyệt đối không lưu API key hoặc mật khẩu dưới dạng văn bản thô trên đĩa.
Dữ liệu mã hóa gắn chặt với tài khoản Windows hiện tại (CRYPTPROTECT_UI_FORBIDDEN).
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import sys

DPAPI_PREFIX = "DPAPIv1:"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def encrypt_secret(plaintext: str) -> str:
    """Mã hóa chuỗi bí mật bằng Windows DPAPI và trả về chuỗi có tiền tố DPAPIv1:."""
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    if sys.platform != "win32":
        raise RuntimeError("DPAPI chỉ hỗ trợ trên hệ điều hành Windows.")

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _DATA_BLOB()

    # 0x01 = CRYPTPROTECT_UI_FORBIDDEN
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "GonAI Secret",
        None,
        None,
        None,
        0x01,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.GetLastError()
        raise OSError(f"Windows DPAPI CryptProtectData thất bại (error={err})")

    try:
        encrypted_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return DPAPI_PREFIX + base64.b64encode(encrypted_bytes).decode("ascii")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def decrypt_secret(protected: str) -> str:
    """Giải mã chuỗi bí mật đã được bảo vệ bởi Windows DPAPI."""
    if not protected:
        return ""
    if not protected.startswith(DPAPI_PREFIX):
        # Không chấp nhận mật khẩu văn bản thô từ file cấu hình
        return ""
    if sys.platform != "win32":
        raise RuntimeError("DPAPI chỉ hỗ trợ trên hệ điều hành Windows.")

    encoded = protected[len(DPAPI_PREFIX):]
    try:
        encrypted_bytes = base64.b64decode(encoded)
    except Exception:
        return ""

    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32

    in_buf = ctypes.create_string_buffer(encrypted_bytes, len(encrypted_bytes))
    in_blob = _DATA_BLOB(len(encrypted_bytes), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _DATA_BLOB()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        0x01,
        ctypes.byref(out_blob),
    )
    if not ok:
        return ""

    try:
        decrypted_bytes = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return decrypted_bytes.decode("utf-8", errors="ignore")
    finally:
        kernel32.LocalFree(out_blob.pbData)


def is_encrypted_secret(value: str) -> bool:
    """Kiểm tra chuỗi đã được mã hóa chuẩn DPAPI chưa."""
    return bool(value) and value.startswith(DPAPI_PREFIX)
