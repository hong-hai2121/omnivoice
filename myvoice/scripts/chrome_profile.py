# -*- coding: utf-8 -*-
"""chrome_profile.py — danh sách profile Chrome trên máy + mở một link bằng đúng profile.

Dùng cho nút 🔄 Đổi tài khoản Gemini CLI (07/12/2026): link đăng nhập Google phải mở
trong profile Chrome đang đăng nhập tài khoản MUỐN DÙNG; để agy tự mở (rundll32 → trình
duyệt mặc định) thì luôn rơi vào profile dùng gần nhất. Tên + email đọc từ
"Local State" của Chrome (profile.info_cache); chrome.exe tìm qua App Paths trong registry.
"""
import json
import os
import subprocess

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def local_state_path():
    return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data", "Local State")


def chrome_exe():
    """Đường dẫn chrome.exe, hoặc None nếu máy không có Chrome."""
    if os.name == "nt":
        try:
            import winreg
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as k:
                        p = winreg.QueryValue(k, None)
                        if p and os.path.isfile(p):
                            return p
                except OSError:
                    pass
        except ImportError:
            pass
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe")):
        if os.path.isfile(p):
            return p
    return None


def danh_sach(path=None):
    """[{dir, ten, email, gan_nhat}] — profile Chrome, profile dùng gần nhất xếp đầu, còn lại
    theo tên. Không đọc được → []."""
    path = path or local_state_path()
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    prof = d.get("profile") or {}
    gan_nhat = str(prof.get("last_used") or "")
    out = []
    for thu_muc, v in (prof.get("info_cache") or {}).items():
        if not isinstance(v, dict):
            continue
        out.append({"dir": thu_muc, "ten": str(v.get("name") or thu_muc),
                    "email": str(v.get("user_name") or ""), "gan_nhat": thu_muc == gan_nhat})
    out.sort(key=lambda p: (not p["gan_nhat"], p["ten"].lower(), p["dir"]))
    return out


def mo(url, profile_dir=None, exe=None):
    """Mở url bằng Chrome, đúng profile (thư mục như "Profile 83"; trống = Chrome tự chọn).
    Trả dòng lệnh đã chạy; không có Chrome → OSError."""
    exe = exe or chrome_exe()
    if not exe:
        raise OSError("Không tìm thấy chrome.exe trên máy")
    argv = [exe]
    if profile_dir:
        argv.append(f"--profile-directory={profile_dir}")
    argv.append(url)
    subprocess.Popen(argv, creationflags=_NO_WINDOW, close_fds=True)
    return subprocess.list2cmdline(argv)
