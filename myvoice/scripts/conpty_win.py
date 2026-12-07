# -*- coding: utf-8 -*-
"""conpty_win.py — chạy một lệnh dưới pseudo-console Windows (ConPTY) bằng ctypes (07/12/2026).

Vì sao cần: `agy` (Antigravity CLI) chỉ đọc mã đăng nhập dán vào khi stdin là TERMINAL
thật — nối stdin bằng pipe thường thì nó bỏ qua (đã thử: gõ mã vào pipe không có phản
ứng, gõ dưới ConPTY thì báo "Malformed auth code" ngay). Không cài pywinpty để khỏi thêm
gói; Windows 10 1809+ có sẵn CreatePseudoConsole trong kernel32.

Đo 07/12/2026: agy IN ra std handle (kế thừa của cha — không phải màn hình pty) nhưng ĐỌC
mã qua CONIN$ (console). Nên tiến trình con được cấp: (1) pseudo-console để có CONIN$/CONOUT$,
(2) pipe riêng làm stdin/stdout/stderr (STARTF_USESTDHANDLES) để cha bắt được chữ nó in dù cha
chạy pythonw không có console. text() gộp cả hai nguồn; write() gõ vào cả pty lẫn pipe stdin
(lệnh đọc đường nào cũng nhận — stub Python đọc stdin pipe, agy đọc CONIN$).

Dùng:
    p = ConPty(["agy.exe", "-p", "hi"], cwd=..., env=...)
    p.text()      # mọi thứ lệnh đã in (đã lọc mã màu ANSI)
    p.write("abc\\r")   # gõ vào như bàn phím (Enter = "\\r")
    p.poll()      # None đang chạy | mã thoát
    p.kill(); p.close()
Chỉ Windows; nơi khác import được nhưng ConPty() ném OSError.
"""
import ctypes
import os
import re
import subprocess
import threading

if os.name == "nt":
    import ctypes.wintypes as wt

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _HPCON = ctypes.c_void_p

    class _COORD(ctypes.Structure):
        _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

    class _STARTUPINFOW(ctypes.Structure):
        _fields_ = [("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR),
                    ("lpTitle", wt.LPWSTR), ("dwX", wt.DWORD), ("dwY", wt.DWORD),
                    ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD), ("dwXCountChars", wt.DWORD),
                    ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD), ("dwFlags", wt.DWORD),
                    ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD), ("lpReserved2", ctypes.c_void_p),
                    ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE)]

    class _STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class _PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE),
                    ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]

    class _SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [("nLength", wt.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", wt.BOOL)]

    _k32.CreatePipe.argtypes = [ctypes.POINTER(wt.HANDLE), ctypes.POINTER(wt.HANDLE), ctypes.c_void_p, wt.DWORD]
    _k32.SetHandleInformation.argtypes = [wt.HANDLE, wt.DWORD, wt.DWORD]
    _k32.CreatePseudoConsole.argtypes = [_COORD, wt.HANDLE, wt.HANDLE, wt.DWORD, ctypes.POINTER(_HPCON)]
    _k32.CreatePseudoConsole.restype = ctypes.c_long
    _k32.ClosePseudoConsole.argtypes = [_HPCON]
    _k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wt.DWORD, wt.DWORD,
                                                       ctypes.POINTER(ctypes.c_size_t)]
    _k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wt.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                               ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
    _k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    _k32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD,
                                    ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(_STARTUPINFOEXW),
                                    ctypes.POINTER(_PROCESS_INFORMATION)]
    _k32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
    _k32.WriteFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
    _k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    _k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
    _k32.CloseHandle.argtypes = [wt.HANDLE]

_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_STARTF_USESTDHANDLES = 0x00000100
_HANDLE_FLAG_INHERIT = 0x00000001
_STILL_ACTIVE = 259
# Mã màu / di chuột / đổi tiêu đề ANSI → bỏ để text() còn chữ thường.
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[=>()][A-Za-z0-9]?")


class ConPty:
    """Tiến trình con chạy dưới pseudo-console; output gom vào bộ đệm (luồng đọc riêng)."""

    def __init__(self, argv, cwd=None, env=None, cols=400, rows=50):
        if os.name != "nt":
            raise OSError("ConPty chỉ có trên Windows")
        self._lock = threading.Lock()
        self._buf = bytearray()
        self._closed = False
        in_r, in_w, out_r, out_w = wt.HANDLE(), wt.HANDLE(), wt.HANDLE(), wt.HANDLE()
        if not _k32.CreatePipe(ctypes.byref(in_r), ctypes.byref(in_w), None, 0):
            raise OSError(ctypes.get_last_error(), "CreatePipe (stdin) lỗi")
        if not _k32.CreatePipe(ctypes.byref(out_r), ctypes.byref(out_w), None, 0):
            raise OSError(ctypes.get_last_error(), "CreatePipe (stdout) lỗi")
        self._hpc = _HPCON()
        hr = _k32.CreatePseudoConsole(_COORD(cols, rows), in_r, out_w, 0, ctypes.byref(self._hpc))
        if hr != 0:
            raise OSError(hr, f"CreatePseudoConsole lỗi HRESULT {hr & 0xFFFFFFFF:#x}")
        _k32.CloseHandle(in_r)
        _k32.CloseHandle(out_w)
        self._stdin_w, self._stdout_r = in_w, out_r
        # Pipe std riêng cho con (đầu con kế thừa được, đầu cha không): bắt chữ nó in ra std handle.
        sa = _SECURITY_ATTRIBUTES(ctypes.sizeof(_SECURITY_ATTRIBUTES), None, True)
        sin_r, sin_w, sout_r, sout_w = wt.HANDLE(), wt.HANDLE(), wt.HANDLE(), wt.HANDLE()
        if not _k32.CreatePipe(ctypes.byref(sin_r), ctypes.byref(sin_w), ctypes.byref(sa), 0):
            raise OSError(ctypes.get_last_error(), "CreatePipe (std in) lỗi")
        if not _k32.CreatePipe(ctypes.byref(sout_r), ctypes.byref(sout_w), ctypes.byref(sa), 0):
            raise OSError(ctypes.get_last_error(), "CreatePipe (std out) lỗi")
        _k32.SetHandleInformation(sin_w, _HANDLE_FLAG_INHERIT, 0)
        _k32.SetHandleInformation(sout_r, _HANDLE_FLAG_INHERIT, 0)
        self._std_in_w, self._std_out_r = sin_w, sout_r
        size = ctypes.c_size_t()
        _k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        self._attr = ctypes.create_string_buffer(size.value)
        if not _k32.InitializeProcThreadAttributeList(self._attr, 1, 0, ctypes.byref(size)):
            raise OSError(ctypes.get_last_error(), "InitializeProcThreadAttributeList lỗi")
        if not _k32.UpdateProcThreadAttribute(self._attr, 0, _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
                                              self._hpc, ctypes.sizeof(_HPCON), None, None):
            raise OSError(ctypes.get_last_error(), "UpdateProcThreadAttribute lỗi")
        si = _STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
        si.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput = sin_r
        si.StartupInfo.hStdOutput = sout_w
        si.StartupInfo.hStdError = sout_w
        si.lpAttributeList = ctypes.addressof(self._attr)
        self._pi = _PROCESS_INFORMATION()
        envblk = None
        if env is not None:
            envblk = ctypes.create_unicode_buffer("".join(f"{k}={v}\0" for k, v in env.items()) + "\0")
        cmdline = ctypes.create_unicode_buffer(subprocess.list2cmdline(list(argv)))
        ok = _k32.CreateProcessW(None, cmdline, None, None, True,
                                 _EXTENDED_STARTUPINFO_PRESENT | _CREATE_UNICODE_ENVIRONMENT,
                                 envblk, cwd, ctypes.byref(si), ctypes.byref(self._pi))
        _k32.CloseHandle(sin_r)                      # đầu của con: cha đóng để EOF/đóng pipe đúng
        _k32.CloseHandle(sout_w)
        if not ok:
            err = ctypes.get_last_error()
            self.close()
            raise OSError(err, f"CreateProcessW lỗi {err}: {cmdline.value[:120]}")
        self.pid = self._pi.dwProcessId
        threading.Thread(target=self._doc, args=(self._stdout_r,), daemon=True, name="conpty-doc-pty").start()
        threading.Thread(target=self._doc, args=(self._std_out_r,), daemon=True, name="conpty-doc-std").start()

    def _doc(self, handle):
        chunk = ctypes.create_string_buffer(8192)
        n = wt.DWORD()
        while _k32.ReadFile(handle, chunk, 8192, ctypes.byref(n), None) and n.value:
            with self._lock:
                self._buf += chunk.raw[:n.value]

    def raw(self) -> bytes:
        with self._lock:
            return bytes(self._buf)

    def text(self) -> str:
        """Mọi thứ đã in, bỏ mã ANSI và \\r (ConPTY in \\r\\n)."""
        return _ANSI.sub("", self.raw().decode("utf-8", "replace")).replace("\r", "")

    def write(self, s: str) -> None:
        """Gõ vào như bàn phím (pty → CONIN$) và ghi vào pipe stdin; Enter là "\\r" (pipe nhận "\\n")."""
        data = s.encode("utf-8")
        n = wt.DWORD()
        if not _k32.WriteFile(self._stdin_w, data, len(data), ctypes.byref(n), None):
            raise OSError(ctypes.get_last_error(), "WriteFile (pty) lỗi")
        data2 = s.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        _k32.WriteFile(self._std_in_w, data2, len(data2), ctypes.byref(n), None)

    def poll(self):
        code = wt.DWORD()
        if not _k32.GetExitCodeProcess(self._pi.hProcess, ctypes.byref(code)):
            return -1
        return None if code.value == _STILL_ACTIVE else code.value

    def kill(self) -> None:
        if self.poll() is None:
            _k32.TerminateProcess(self._pi.hProcess, 1)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if getattr(self, "_hpc", None) and self._hpc.value:
            _k32.ClosePseudoConsole(self._hpc)
        for h in (getattr(self, "_stdin_w", None), getattr(self, "_stdout_r", None),
                  getattr(self, "_std_in_w", None), getattr(self, "_std_out_r", None)):
            if h and h.value:
                _k32.CloseHandle(h)
        pi = getattr(self, "_pi", None)
        if pi is not None:
            for h in (pi.hProcess, pi.hThread):
                if h:
                    _k32.CloseHandle(h)
        if getattr(self, "_attr", None) is not None:
            _k32.DeleteProcThreadAttributeList(self._attr)
