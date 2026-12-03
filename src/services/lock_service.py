"""
Windows OS-level focus-lock engine for LockIn.

Ports the reference Win32 prototype's behaviors (Mini Project/main.c: a
topmost fullscreen window, Shell_TrayWnd taskbar hide/restore, and an
ESC-triggered exit gate) into pywin32 + ctypes for the PySide6 app. It also
adds a low-level keyboard hook to suppress the most common escape shortcuts
(Windows key, Alt+Tab, Alt+F4) while a session is locked.

Reliability contract: every restriction engage_lock() activates has a
matching, idempotent entry in release_lock(). release_lock() is registered
with atexit so it also runs on a normal Python-level crash, and
recover_from_crash() must be called once at application startup (before any
session can start) to restore the taskbar if a previous run crashed hard
enough to skip the atexit handler (e.g. killed via Task Manager).

Ctrl+Alt+Del / the Windows secure attention sequence CANNOT be intercepted
from user mode. It is never attempted or claimed to be blocked here.
"""

import atexit
import ctypes
import ctypes.wintypes as wintypes
import os
import sqlite3
import time

import win32con
import win32gui

from src.services.storage_service import DB_PATH as STATE_DB_PATH

# --- WH_KEYBOARD_LL hook constants ---
WH_KEYBOARD_LL = 13
HC_ACTION = 0
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_TAB = 0x09
VK_ESCAPE = 0x1B
VK_F4 = 0x73
VK_MENU = 0x12  # Alt
VK_SHIFT_KEYS = (0x10, 0xA0, 0xA1)  # Shift, LShift, RShift
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105

# Developer escape hatch: tap Shift this many times within the window to unlock.
BACKDOOR_PRESSES = 4
BACKDOOR_WINDOW_SECONDS = 2.0

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

_LowLevelKeyboardProc = ctypes.WINFUNCTYPE(
    ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
    ]


def _get_state_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(STATE_DB_PATH))
    conn.execute(
        "CREATE TABLE IF NOT EXISTS lock_state ("
        "id INTEGER PRIMARY KEY CHECK (id = 1), "
        "active INTEGER NOT NULL, "
        "pid INTEGER)"
    )
    return conn


class WindowsLockService:
    """
    Singleton managing OS-level restrictions for an active LockIn focus session.
    """

    _instance = None

    def __init__(self):
        self._active = False
        self._hook_id = None
        self._hook_proc = None
        self._unlock_callback = None
        self._shift_down = False
        self._shift_presses = []
        atexit.register(self.release_lock)

    @classmethod
    def instance(cls) -> "WindowsLockService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @property
    def is_active(self) -> bool:
        return self._active

    def set_unlock_callback(self, callback):
        """Register a no-arg callable invoked when the Shift backdoor fires."""
        self._unlock_callback = callback

    def engage_lock(self):
        """Activate all OS-level session restrictions. Idempotent."""
        if self._active:
            return
        self._write_state(True)
        self._hide_taskbar()
        self._install_keyboard_hook()
        self._shift_down = False
        self._shift_presses = []
        self._active = True

    def release_lock(self):
        """
        Roll back every restriction engage_lock() activated. Idempotent and
        safe to call even if the lock was never engaged (e.g. from atexit
        on a session-less shutdown).
        """
        self._uninstall_keyboard_hook()
        self._show_taskbar()
        self._write_state(False)
        self._active = False

    # ------------------------------------------------------------------
    # Taskbar (ports showTaskbar/hideTaskbar from the C prototype)
    # ------------------------------------------------------------------
    @staticmethod
    def _hide_taskbar():
        hwnd = win32gui.FindWindow("Shell_TrayWnd", None)
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_HIDE)

    @staticmethod
    def _show_taskbar():
        hwnd = win32gui.FindWindow("Shell_TrayWnd", None)
        if hwnd:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)

    # ------------------------------------------------------------------
    # Low-level keyboard hook
    # ------------------------------------------------------------------
    def _install_keyboard_hook(self):
        if self._hook_id:
            return
        self._hook_proc = _LowLevelKeyboardProc(self._keyboard_handler)
        self._hook_id = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._hook_proc, kernel32.GetModuleHandleW(None), 0
        )

    def _uninstall_keyboard_hook(self):
        if self._hook_id:
            user32.UnhookWindowsHookEx(self._hook_id)
            self._hook_id = None
        self._hook_proc = None

    def _keyboard_handler(self, n_code, w_param, l_param):
        if n_code == HC_ACTION and self._active:
            kb = ctypes.cast(l_param, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
            vk = kb.vkCode

            if vk in VK_SHIFT_KEYS:
                if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    if not self._shift_down:  # ignore key auto-repeat
                        self._shift_down = True
                        self._register_shift_press()
                elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                    self._shift_down = False

            alt_down = bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)

            if vk in (VK_LWIN, VK_RWIN):
                return 1  # suppress the Windows key (Start menu / key combos)
            if alt_down and vk in (VK_TAB, VK_F4, VK_ESCAPE):
                return 1  # suppress Alt+Tab, Alt+F4, Alt+Esc

            # Ctrl+Shift+Esc (Task Manager) and Ctrl+Alt+Del are deliberately
            # left unblocked: the latter cannot be intercepted from user mode,
            # and the former is kept as a genuine safety valve.

        return user32.CallNextHookEx(self._hook_id, n_code, w_param, l_param)

    def _register_shift_press(self):
        now = time.monotonic()
        self._shift_presses = [t for t in self._shift_presses if now - t <= BACKDOOR_WINDOW_SECONDS]
        self._shift_presses.append(now)
        if len(self._shift_presses) >= BACKDOOR_PRESSES:
            self._shift_presses = []
            if self._unlock_callback is not None:
                try:
                    self._unlock_callback()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Crash-recovery persisted state
    # ------------------------------------------------------------------
    @staticmethod
    def _write_state(active: bool):
        try:
            conn = _get_state_conn()
            with conn:
                conn.execute(
                    "INSERT INTO lock_state (id, active, pid) VALUES (1, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET active = excluded.active, pid = excluded.pid",
                    (1 if active else 0, os.getpid()),
                )
            conn.close()
        except Exception:
            pass

    @staticmethod
    def recover_from_crash():
        """
        Must be called once at application startup, before any session can
        start. If the previous run crashed while a session was locked (e.g.
        killed via Task Manager, so its atexit handler never ran), this
        restores the taskbar so the user is never left without one.
        """
        try:
            conn = _get_state_conn()
            row = conn.execute("SELECT active FROM lock_state WHERE id = 1").fetchone()
            conn.close()
        except Exception:
            row = None

        if row and row[0]:
            WindowsLockService._show_taskbar()
            WindowsLockService._write_state(False)
