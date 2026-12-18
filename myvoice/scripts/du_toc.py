# -*- coding: utf-8 -*-
"""du_toc.py — cho việc của hàng đợi chạy ĐỦ TỐC ĐỘ (17/12/2026).

Windows 11 tự xếp tiến trình chạy ngầm (không cửa sổ, người dùng đang ở ứng dụng khác) vào chế độ
tiết kiệm điện EcoQoS: hạ xung CPU, đẩy sang nhân yếu — lúc có lúc không. Đo xen kẽ 4 vòng trên máy này:
MOSS viết 9,4 ký hiệu/giây khi bị hạ, 19,7 khi không, chữ ra giống hệt. Trưa 17/12 tập 261, 263 nhận diện
đúng mức 9–10 đó, chậm gấp đôi các tập chạy đêm trước.

Cài đặt này KHÔNG truyền cho tiến trình con, mà việc nặng toàn nằm ở cháu (moss_words, ffmpeg…) →
theo_doi() đi theo cả cây tiến trình của bước đang chạy, thấy tiến trình mới thì bật đủ tốc.
Không đổi mức ưu tiên: ứng dụng bạn đang dùng vẫn được Windows ưu tiên như cũ.
"""
from __future__ import annotations

import ctypes
import sys
import threading

NHIP = 2.0                          # giây giữa hai lần dò tiến trình mới
_POWER_THROTTLING = 4               # PROCESS_INFORMATION_CLASS.ProcessPowerThrottling
_EXECUTION_SPEED = 0x1
_SET_INFORMATION = 0x0200


class _TrangThai(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]


def bat_du_toc(pid: int) -> bool:
    """Tắt việc hạ tốc của Windows cho một tiến trình. Không làm được (máy cũ, hết quyền) → False."""
    if sys.platform != "win32":
        return False
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = ctypes.c_void_p
        h = k32.OpenProcess(_SET_INFORMATION, False, int(pid))
        if not h:
            return False
        try:
            tt = _TrangThai(1, _EXECUTION_SPEED, 0)      # tự quyết tốc độ, và chọn KHÔNG hạ
            return bool(k32.SetProcessInformation(ctypes.c_void_p(h), _POWER_THROTTLING,
                                                  ctypes.byref(tt), ctypes.sizeof(tt)))
        finally:
            k32.CloseHandle(ctypes.c_void_p(h))
    except (OSError, AttributeError, ValueError):
        return False


def theo_doi(pid: int, nhip: float = NHIP) -> threading.Event:
    """Bật đủ tốc cho tiến trình `pid` và mọi con cháu, kể cả sinh ra về sau. Trả về Event: set() khi
    bước xong. Luồng cũng tự dừng khi tiến trình gốc không còn."""
    dung = threading.Event()

    def chay():
        xong = set()
        bat_du_toc(pid)
        try:
            import psutil
            goc = psutil.Process(pid)
        except Exception:                                # noqa: BLE001 — thiếu psutil / đã thoát
            return
        while True:
            try:
                for p in [goc, *goc.children(recursive=True)]:
                    khoa = (p.pid, p.create_time())
                    if khoa not in xong:
                        xong.add(khoa)
                        bat_du_toc(p.pid)
            except psutil.NoSuchProcess:
                if not goc.is_running():
                    return
            except Exception:                            # noqa: BLE001 — chỉ là tối ưu, không cản việc
                pass
            if dung.wait(nhip):
                return

    if sys.platform == "win32":
        threading.Thread(target=chay, daemon=True, name="du-toc").start()
    return dung
