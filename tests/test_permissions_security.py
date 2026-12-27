"""Kiểm thử bảo mật, phân quyền, DPAPI, file đang mở, mất quyền, ổ đĩa đầy, thư mục cloud & vòng lặp symlink."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from gon_ai.config.settings import SettingsManager
from gon_ai.security.dpapi import decrypt_secret, encrypt_secret, is_encrypted_secret
from gon_ai.security.file_guard import (
    FileLockedError,
    RecycleBinError,
    is_file_locked,
    resolve_non_conflicting_path,
    sanitize_windows_filename,
    send_to_recycle_bin_safe,
)
from gon_ai.security.permissions import PermissionManager, ProtectionReason
from gon_ai.transactions.manager import PlannedOperation


def test_dpapi_encrypt_decrypt_and_no_plaintext_storage(tmp_path: Path):
    secret = "AIzaSy-TEST-KEY-GON-AI-123456"
    enc = encrypt_secret(secret)
    assert is_encrypted_secret(enc)
    assert secret not in enc
    assert decrypt_secret(enc) == secret

    mgr = SettingsManager(data_dir=tmp_path)
    mgr.set_gemini_api_key(secret)
    raw_json = (tmp_path / "settings.json").read_text(encoding="utf-8")
    assert secret not in raw_json
    assert "DPAPIv1:" in raw_json
    assert mgr.get_gemini_api_key() == secret


def test_system_cloud_and_dev_project_protections(tmp_path: Path):
    ws = tmp_path / "UserData"
    ws.mkdir()
    perms = PermissionManager(allowed_roots=[str(ws)])

    # 1. Chặn tuyệt đối thư mục hệ thống Windows & Program Files & Registry
    assert perms.is_system_protected(r"C:\Windows\System32\cmd.exe")
    assert perms.is_system_protected(r"C:\Program Files\Common Files")
    assert perms.is_system_protected(r"C:\ProgramData\Microsoft")
    assert perms.is_system_protected(r"HKLM\Software\Microsoft")
    assert not perms.validate_root_addition(r"C:\Windows").allowed

    # 2. Chặn tự động thao tác trên thư mục đồng bộ đám mây (OneDrive / Google Drive / Dropbox)
    onedrive_file = ws / "OneDrive" / "report.docx"
    onedrive_file.parent.mkdir(parents=True)
    onedrive_file.write_text("cloud sync", encoding="utf-8")
    dec_cloud = perms.check_mutation_access(onedrive_file)
    assert not dec_cloud.allowed
    assert dec_cloud.reason == ProtectionReason.CLOUD_SYNC

    gdrive_file = ws / "Google Drive" / "sheet.xlsx"
    gdrive_file.parent.mkdir(parents=True)
    gdrive_file.write_text("cloud", encoding="utf-8")
    assert perms.check_mutation_access(gdrive_file).reason == ProtectionReason.CLOUD_SYNC

    # 3. Chặn thay đổi bên trong dự án lập trình / Git
    repo_dir = ws / "MyApp"
    (repo_dir / ".git").mkdir(parents=True)
    src_file = repo_dir / "main.py"
    src_file.write_text("print('hello')", encoding="utf-8")
    dec_dev = perms.check_mutation_access(src_file)
    assert not dec_dev.allowed
    assert dec_dev.reason == ProtectionReason.DEV_PROJECT_INTERNAL


def test_locked_file_detected_and_refused(isolated_env):
    ws: Path = isolated_env["workspace"]
    txn_mgr = isolated_env["txn_mgr"]
    target = ws / "dang_mo_test.txt"
    target.write_text("noi dung dang duoc su dung", encoding="utf-8")

    # Giữ khóa độc quyền qua Win32 CreateFileW (64-bit HANDLE) để mô phỏng Word/Excel đang mở file
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.CreateFileW(str(target), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)
    assert handle != wintypes.HANDLE(-1).value
    try:
        assert is_file_locked(target) is True
        res = txn_mgr.execute_batch(
            "move",
            "Thử di chuyển tệp đang mở",
            [PlannedOperation(action="move", old_path=str(target), new_path=str(ws / "moved.txt"))],
        )
        assert res.failed == 1
        assert res.succeeded == 0
        assert target.exists()
    finally:
        k32.CloseHandle(handle)

    assert is_file_locked(target) is False


def test_recycle_bin_failure_never_permanently_deletes(tmp_path: Path):
    f = tmp_path / "important_keep.txt"
    f.write_text("khong duoc xoa vinh vien", encoding="utf-8")

    with patch("gon_ai.security.file_guard.send2trash", side_effect=OSError("Recycle Bin disabled")):
        with pytest.raises(RecycleBinError):
            send_to_recycle_bin_safe(f)

    # Tệp PHẢI còn nguyên vẹn trên đĩa!
    assert f.exists()
    assert f.read_text(encoding="utf-8") == "khong duoc xoa vinh vien"


def test_name_collision_and_windows_filename_sanitization(tmp_path: Path):
    existing = tmp_path / "Báo cáo đồ án.docx"
    existing.write_text("ban goc", encoding="utf-8")

    next_p = resolve_non_conflicting_path(existing)
    assert next_p.name == "Báo cáo đồ án (1).docx"
    assert existing.read_text(encoding="utf-8") == "ban goc"

    cleaned = sanitize_windows_filename('Báo cáo: "Mạch*Colpitts?" <13,56>/MHz|')
    for bad in '<>:"/\\|?*':
        assert bad not in cleaned
    assert "Báo cáo" in cleaned
    assert sanitize_windows_filename("CON") == "CON_file"


def test_disk_full_guard_blocks_copy(isolated_env):
    ws: Path = isolated_env["workspace"]
    txn_mgr = isolated_env["txn_mgr"]
    src = ws / "sample_copy.txt"
    src.write_bytes(b"A" * 4096)

    with patch("gon_ai.transactions.manager.has_sufficient_disk_space", return_value=False):
        res = txn_mgr.execute_batch(
            "copy",
            "Kiểm thử ổ đĩa đầy",
            [PlannedOperation(action="copy", old_path=str(src), new_path=str(ws / "sample_copy_2.txt"))],
        )
    assert res.failed == 1
    assert not (ws / "sample_copy_2.txt").exists()


def test_junction_loop_and_permission_denied_handled_safely(isolated_env):
    ws: Path = isolated_env["workspace"]
    scanner = isolated_env["scanner"]
    root_id = isolated_env["root_id"]

    # Tạo NTFS directory junction trỏ ngược lại chính workspace để tạo vòng lặp vô tận nếu không bảo vệ
    sub = ws / "SubLoop"
    sub.mkdir(exist_ok=True)
    loop_junction = sub / "BackToRoot"
    created_junction = False
    if sys.platform == "win32":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(loop_junction), str(ws)],
            capture_output=True,
            text=True,
            check=False,
        )
        created_junction = proc.returncode == 0

    try:
        # Scanner PHẢI kết thúc nhanh chóng, không bị vòng lặp vô tận và bỏ qua junction
        summary = scanner.scan_root(root_id, str(ws))
        assert not summary.cancelled
        assert summary.total_scanned > 0
        if created_junction:
            assert summary.skipped_symlinks >= 1
    finally:
        if loop_junction.exists():
            try:
                os.rmdir(loop_junction)
            except OSError:
                pass

    # Mô phỏng mất quyền đọc (PermissionError) trên một thư mục con
    orig_scandir = os.scandir

    def _flaky_scandir(path="."):
        if str(path).endswith("SubLoop"):
            raise PermissionError("Access is denied")
        return orig_scandir(path)

    with patch("gon_ai.core.scanner.os.scandir", side_effect=_flaky_scandir):
        s2 = scanner.scan_root(root_id, str(ws))
        assert s2.access_errors >= 1
        assert s2.total_scanned > 0
