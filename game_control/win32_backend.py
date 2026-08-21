from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from dataclasses import dataclass

from .keys import KeyCombination


WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
MAPVK_VK_TO_VSC = 0
GA_ROOT = 2
VK_MENU = 0x12
SW_RESTORE = 9
INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

_EXTENDED_KEYS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28,
    0x2D, 0x2E, 0x5B, 0x5C, 0x6F, 0x90,
}


def is_process_elevated() -> bool:
    """Return whether this process has an elevated administrator token."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", wintypes.WPARAM),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", wintypes.WPARAM),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class INPUTUNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("type", wintypes.DWORD), ("data", INPUTUNION)]


@dataclass(frozen=True, slots=True)
class WindowInfo:
    hwnd: int
    title: str
    class_name: str
    process_id: int

    @property
    def label(self) -> str:
        return f"{self.title}  [0x{self.hwnd:08X}]"


class Win32Backend:
    def __init__(self) -> None:
        if os.name != "nt":
            raise OSError("窗口定向按键功能仅支持 Windows")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure_signatures()

    def _configure_signatures(self) -> None:
        self.user32.IsWindow.argtypes = [wintypes.HWND]
        self.user32.IsWindow.restype = wintypes.BOOL
        self.user32.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user32.IsWindowVisible.restype = wintypes.BOOL
        self.user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        self.user32.GetWindowTextLengthW.restype = ctypes.c_int
        self.user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetWindowTextW.restype = ctypes.c_int
        self.user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user32.GetClassNameW.restype = ctypes.c_int
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
        self.user32.GetGUIThreadInfo.restype = wintypes.BOOL
        self.user32.IsChild.argtypes = [wintypes.HWND, wintypes.HWND]
        self.user32.IsChild.restype = wintypes.BOOL
        self.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.user32.PostMessageW.restype = wintypes.BOOL
        self.user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        self.user32.MapVirtualKeyW.restype = wintypes.UINT
        self.user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.user32.GetCursorPos.restype = wintypes.BOOL
        self.user32.WindowFromPoint.argtypes = [wintypes.POINT]
        self.user32.WindowFromPoint.restype = wintypes.HWND
        self.user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user32.GetAncestor.restype = wintypes.HWND
        self.user32.GetForegroundWindow.argtypes = []
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        self.user32.SetForegroundWindow.restype = wintypes.BOOL
        self.user32.BringWindowToTop.argtypes = [wintypes.HWND]
        self.user32.BringWindowToTop.restype = wintypes.BOOL
        self.user32.SetActiveWindow.argtypes = [wintypes.HWND]
        self.user32.SetActiveWindow.restype = wintypes.HWND
        self.user32.SetFocus.argtypes = [wintypes.HWND]
        self.user32.SetFocus.restype = wintypes.HWND
        self.user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
        self.user32.AttachThreadInput.restype = wintypes.BOOL
        self.user32.IsIconic.argtypes = [wintypes.HWND]
        self.user32.IsIconic.restype = wintypes.BOOL
        self.user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        self.user32.ShowWindow.restype = wintypes.BOOL
        self.user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self.user32.SendInput.restype = wintypes.UINT
        self.kernel32.GetCurrentThreadId.argtypes = []
        self.kernel32.GetCurrentThreadId.restype = wintypes.DWORD

    def is_window(self, hwnd: int) -> bool:
        return bool(hwnd and self.user32.IsWindow(hwnd))

    def get_window_info(self, hwnd: int) -> WindowInfo:
        if not self.is_window(hwnd):
            raise ValueError("目标窗口已关闭或句柄无效")
        title_length = self.user32.GetWindowTextLengthW(hwnd)
        title_buffer = ctypes.create_unicode_buffer(title_length + 1)
        self.user32.GetWindowTextW(hwnd, title_buffer, len(title_buffer))
        class_buffer = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, class_buffer, len(class_buffer))
        process_id = wintypes.DWORD()
        self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        return WindowInfo(hwnd, title_buffer.value or "（无标题窗口）", class_buffer.value, process_id.value)

    def list_windows(self) -> list[WindowInfo]:
        windows: list[WindowInfo] = []
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        @callback_type
        def collect(hwnd: int, _lparam: int) -> bool:
            if self.user32.IsWindowVisible(hwnd) and self.user32.GetWindowTextLengthW(hwnd) > 0:
                try:
                    windows.append(self.get_window_info(hwnd))
                except ValueError:
                    pass
            return True

        self.user32.EnumWindows(collect, 0)
        return sorted(windows, key=lambda item: item.title.casefold())

    def window_under_cursor(self) -> WindowInfo:
        point = wintypes.POINT()
        if not self.user32.GetCursorPos(ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        hwnd = self.user32.WindowFromPoint(point)
        root = self.user32.GetAncestor(hwnd, GA_ROOT) if hwnd else 0
        return self.get_window_info(root or hwnd)

    def post_combination(self, hwnd: int, combination: KeyCombination, hold_ms: int = 30) -> None:
        if not self.is_window(hwnd):
            raise ValueError("目标窗口已关闭或句柄无效")

        recipient = self._resolve_input_recipient(hwnd)
        uses_alt = VK_MENU in combination.modifiers
        pressed: list[int] = []
        try:
            for vk in combination.modifiers:
                self._post_key(recipient, vk, True, uses_alt and vk == VK_MENU)
                pressed.append(vk)
            self._post_key(recipient, combination.key, True, uses_alt)
            pressed.append(combination.key)
            time.sleep(max(hold_ms, 0) / 1000)
        finally:
            for vk in reversed(pressed):
                self._post_key(recipient, vk, False, uses_alt and (vk == VK_MENU or vk == combination.key))

    def send_input_combination(self, hwnd: int, combination: KeyCombination, hold_ms: int = 30) -> None:
        """Send standard foreground input without disguising or hiding injection."""
        if not self.is_window_foreground(hwnd):
            raise RuntimeError("目标窗口不在前台，请先手动切换到目标窗口后重试")
        keys = [*combination.modifiers, combination.key]
        pressed: list[int] = []
        try:
            for vk in keys:
                self._send_input_key(vk, is_down=True)
                pressed.append(vk)
            time.sleep(max(hold_ms, 0) / 1000)
        finally:
            for vk in reversed(pressed):
                self._send_input_key(vk, is_down=False)

    def focus_window(self, hwnd: int) -> int:
        """Compatibility helper that activates a target, then injects keyboard focus."""
        self.bring_to_front(hwnd)
        return self.inject_focus(hwnd)

    def bring_to_front(self, hwnd: int) -> None:
        """Restore and activate a target window without assigning keyboard focus."""
        self._ensure_foreground(hwnd)

    def activate(self, hwnd: int) -> None:
        """Alias for bring_to_front for callers that describe the operation as activation."""
        self.bring_to_front(hwnd)

    def is_window_foreground(self, hwnd: int) -> bool:
        """Read-only check that the target top-level window is currently foreground."""
        return self.is_window(hwnd) and self._foreground_root() == hwnd

    def inject_focus(self, hwnd: int) -> int:
        """Assign focus only after the target is already foreground; never foreground it here."""
        if not self.is_window(hwnd):
            raise ValueError("目标窗口已关闭或句柄无效")
        if not self.is_window_foreground(hwnd):
            raise RuntimeError("目标窗口不在前台，无法设置键盘焦点")
        recipient = self._resolve_input_recipient(hwnd)
        current_thread = self.kernel32.GetCurrentThreadId()
        target_thread = self.user32.GetWindowThreadProcessId(hwnd, None)
        attached = False
        try:
            if target_thread and target_thread != current_thread:
                attached = bool(self.user32.AttachThreadInput(current_thread, target_thread, True))
            self.user32.SetFocus(recipient)
        finally:
            if attached:
                self.user32.AttachThreadInput(current_thread, target_thread, False)

        deadline = time.monotonic() + 0.3
        focused = self._focused_descendant(hwnd)
        while not focused and time.monotonic() < deadline:
            time.sleep(0.02)
            focused = self._focused_descendant(hwnd)
        if not focused:
            raise RuntimeError("目标窗口已在前台，但无法设置键盘焦点")
        return focused

    def _ensure_foreground(self, hwnd: int) -> None:
        if not self.is_window(hwnd):
            raise ValueError("目标窗口已关闭或句柄无效")
        if self.user32.IsIconic(hwnd):
            self.user32.ShowWindow(hwnd, SW_RESTORE)
        if self._foreground_root() != hwnd:
            self.user32.SetForegroundWindow(hwnd)
        if self._foreground_root() != hwnd:
            self._activate_with_attached_queues(hwnd)
        if self._foreground_root() != hwnd:
            deadline = time.monotonic() + 0.75
            while self._foreground_root() != hwnd and time.monotonic() < deadline:
                time.sleep(0.025)
        if self._foreground_root() != hwnd:
            raise RuntimeError("无法激活目标窗口，请手动切换到目标窗口后重试")

    def _activate_with_attached_queues(self, hwnd: int) -> None:
        current_thread = self.kernel32.GetCurrentThreadId()
        foreground = self.user32.GetForegroundWindow()
        foreground_thread = self.user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        target_thread = self.user32.GetWindowThreadProcessId(hwnd, None)
        attached: list[int] = []
        try:
            for thread_id in {foreground_thread, target_thread}:
                if thread_id and thread_id != current_thread:
                    if self.user32.AttachThreadInput(current_thread, thread_id, True):
                        attached.append(thread_id)
            self.user32.BringWindowToTop(hwnd)
            self.user32.SetActiveWindow(hwnd)
            self.user32.SetForegroundWindow(hwnd)
        finally:
            for thread_id in reversed(attached):
                self.user32.AttachThreadInput(current_thread, thread_id, False)

    def _foreground_root(self) -> int:
        foreground = self.user32.GetForegroundWindow()
        if not foreground:
            return 0
        return int(self.user32.GetAncestor(foreground, GA_ROOT) or foreground)

    def _send_input_key(self, vk: int, is_down: bool) -> None:
        scan_code = self.user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
        if not scan_code:
            raise ValueError(f"无法解析虚拟键扫描码：0x{vk:02X}")
        flags = KEYEVENTF_SCANCODE
        if vk in _EXTENDED_KEYS:
            flags |= KEYEVENTF_EXTENDEDKEY
        if not is_down:
            flags |= KEYEVENTF_KEYUP
        input_event = INPUT(
            type=INPUT_KEYBOARD,
            data=INPUTUNION(ki=KEYBDINPUT(0, scan_code, flags, 0, 0)),
        )
        sent = self.user32.SendInput(1, ctypes.byref(input_event), ctypes.sizeof(INPUT))
        if sent != 1:
            error = ctypes.get_last_error()
            if error:
                raise ctypes.WinError(error)
            raise OSError("Windows 未接受键盘输入")

    def _resolve_input_recipient(self, hwnd: int) -> int:
        return self._focused_descendant(hwnd) or hwnd

    def _focused_descendant(self, hwnd: int) -> int:
        thread_id = self.user32.GetWindowThreadProcessId(hwnd, None)
        info = GUITHREADINFO(cbSize=ctypes.sizeof(GUITHREADINFO))
        if self.user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)):
            focused = int(info.hwndFocus or 0)
            if focused and (focused == hwnd or self.user32.IsChild(hwnd, focused)):
                return focused
        return 0

    def _post_key(self, hwnd: int, vk: int, is_down: bool, system_key: bool) -> None:
        scan_code = self.user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
        lparam = 1 | (scan_code << 16)
        if vk in _EXTENDED_KEYS:
            lparam |= 1 << 24
        if not is_down:
            lparam |= (1 << 30) | (1 << 31)
        message = (WM_SYSKEYDOWN if is_down else WM_SYSKEYUP) if system_key else (WM_KEYDOWN if is_down else WM_KEYUP)
        if not self.user32.PostMessageW(hwnd, message, vk, lparam):
            raise ctypes.WinError(ctypes.get_last_error())
