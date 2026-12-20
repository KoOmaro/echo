"""Local kill switch: Esc pressed twice within 1 s (physical keyboard only).

A low-level keyboard hook on its own thread. Injected key events (the agent's
own Esc presses through Windows-MCP) are ignored. The hook never swallows keys.
"""

from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from typing import Callable

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
WM_QUIT = 0x0012
VK_ESCAPE = 0x1B
LLKHF_INJECTED = 0x10

LRESULT = ctypes.c_ssize_t


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
_user32.SetWindowsHookExW.restype = wintypes.HHOOK
_user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
_user32.CallNextHookEx.restype = LRESULT
_user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
_user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
_user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_kernel32.GetModuleHandleW.restype = wintypes.HMODULE
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class EscTwice:
    """Calls `on_trigger()` (from the hook thread) when Esc is pressed twice within `window_s`."""

    def __init__(self, on_trigger: Callable[[], None], window_s: float = 1.0):
        self.on_trigger = on_trigger
        self.window_s = window_s
        self._last = 0.0
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._proc = HOOKPROC(self._hook)  # keep a reference: ctypes must not free it
        self.ok = False

    def _hook(self, n_code, w_param, l_param):
        if n_code == 0 and w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
            kb = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if kb.vkCode == VK_ESCAPE and not (kb.flags & LLKHF_INJECTED):
                now = time.monotonic()
                if now - self._last <= self.window_s:
                    self._last = 0.0
                    try:
                        self.on_trigger()
                    except Exception:
                        pass
                else:
                    self._last = now
        return _user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run(self, ready: threading.Event):
        self._thread_id = _kernel32.GetCurrentThreadId()
        hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, _kernel32.GetModuleHandleW(None), 0)
        self.ok = bool(hook)
        ready.set()
        if not hook:
            return
        msg = wintypes.MSG()
        try:
            while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            _user32.UnhookWindowsHookEx(hook)

    def start(self) -> bool:
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(ready,), name="esc-twice", daemon=True)
        self._thread.start()
        ready.wait(5)
        return self.ok

    def stop(self):
        if self._thread_id:
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
