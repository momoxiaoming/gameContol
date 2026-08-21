from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from .keys import KeyCombination


MAPVK_VK_TO_VSC_EX = 4
INTERCEPTION_KEY_UP = 0x0001
INTERCEPTION_KEY_E0 = 0x0002
INTERCEPTION_KEY_E1 = 0x0004
INTERCEPTION_KEYBOARD_FIRST = 1
INTERCEPTION_KEYBOARD_LAST = 10
_HARDWARE_ID_BUFFER_SIZE = 1024
_NAVIGATION_E0_VKS = {
    0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
}


class InterceptionError(RuntimeError):
    """Raised when the optional Interception keyboard backend cannot be used."""


class InterceptionKeyStroke(ctypes.Structure):
    """ABI-compatible with InterceptionKeyStroke from interception.h."""

    _fields_ = [
        ("code", ctypes.c_ushort),
        ("state", ctypes.c_ushort),
        ("information", ctypes.c_uint),
    ]


if ctypes.sizeof(InterceptionKeyStroke) != 8:
    raise RuntimeError("InterceptionKeyStroke ABI 长度异常，必须为 8 字节")


@dataclass(frozen=True, slots=True)
class InterceptionKeyboard:
    device_id: int
    hardware_id: str

    @property
    def label(self) -> str:
        return f"设备 {self.device_id} · {self.hardware_id}"

    def to_dict(self) -> dict[str, int | str]:
        return {"device_id": self.device_id, "hardware_id": self.hardware_id}

    @classmethod
    def from_dict(cls, value: object) -> "InterceptionKeyboard | None":
        if not isinstance(value, dict):
            return None
        try:
            device_id = int(value["device_id"])
            hardware_id = str(value["hardware_id"]).strip()
        except (KeyError, TypeError, ValueError):
            return None
        if not hardware_id or not INTERCEPTION_KEYBOARD_FIRST <= device_id <= INTERCEPTION_KEYBOARD_LAST:
            return None
        return cls(device_id=device_id, hardware_id=hardware_id)


class InterceptionBackend:
    """Minimal, send-only wrapper for an externally installed Interception DLL."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise OSError("Interception 键盘模式仅支持 Windows")
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        self.user32.MapVirtualKeyW.restype = wintypes.UINT
        self._dll: ctypes.CDLL | None = None
        self._create_context: object | None = None
        self._get_hardware_id: object | None = None
        self._send: object | None = None
        self._destroy_context: object | None = None
        self._context: int | None = None
        self._selected: InterceptionKeyboard | None = None
        self._pressed: list[InterceptionKeyStroke] = []
        self._lock = threading.RLock()

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._context is not None

    @property
    def selected_keyboard(self) -> InterceptionKeyboard | None:
        with self._lock:
            return self._selected

    def connect(self) -> None:
        with self._lock:
            if self._context is not None:
                return
            self._load_dll_locked()
            assert self._create_context is not None
            context = self._create_context()
            if not context:
                raise InterceptionError("无法创建 Interception 上下文，请确认驱动已正确安装并以管理员身份运行")
            self._context = int(context)

    def list_keyboards(self) -> list[InterceptionKeyboard]:
        with self._lock:
            context = self._require_context_locked()
            assert self._get_hardware_id is not None
            keyboards: list[InterceptionKeyboard] = []
            for device_id in range(INTERCEPTION_KEYBOARD_FIRST, INTERCEPTION_KEYBOARD_LAST + 1):
                buffer = ctypes.create_unicode_buffer(_HARDWARE_ID_BUFFER_SIZE)
                buffer_size = ctypes.sizeof(buffer)
                length = self._get_hardware_id(context, device_id, buffer, buffer_size)
                if length >= buffer_size:
                    raise InterceptionError(
                        f"Interception 键盘设备 {device_id} 的硬件 ID 超出 {buffer_size} 字节缓冲区，无法安全读取"
                    )
                if 0 < length < buffer_size and buffer.value:
                    keyboards.append(InterceptionKeyboard(device_id, buffer.value))
            return keyboards

    def select_keyboard(self, saved: InterceptionKeyboard) -> InterceptionKeyboard:
        """Re-match a saved keyboard without silently selecting another device."""
        with self._lock:
            keyboards = self.list_keyboards()
            exact = next(
                (
                    keyboard
                    for keyboard in keyboards
                    if keyboard.device_id == saved.device_id and keyboard.hardware_id == saved.hardware_id
                ),
                None,
            )
            if exact is not None:
                self._selected = exact
                return exact

            hardware_matches = [keyboard for keyboard in keyboards if keyboard.hardware_id == saved.hardware_id]
            if len(hardware_matches) == 1:
                self._selected = hardware_matches[0]
                return hardware_matches[0]
            if len(hardware_matches) > 1:
                raise InterceptionError(
                    f"保存的 Interception 键盘硬件 ID 匹配到多个设备，无法安全选择：{saved.hardware_id}"
                )
            raise InterceptionError(
                f"未找到已保存的 Interception 键盘（设备 {saved.device_id} · {saved.hardware_id}），请检测后重新选择"
            )

    def validate_combination(self, combination: KeyCombination) -> None:
        for vk in (*combination.modifiers, combination.key):
            self._stroke_for_vk(vk, is_down=True)

    def send_combination(self, hwnd: int, combination: KeyCombination, hold_ms: int = 30) -> None:
        """Send one combination; hwnd is focused by the UI before the runner starts."""
        del hwnd
        with self._lock:
            context = self._require_context_locked()
            keyboard = self._selected
            if keyboard is None:
                raise InterceptionError("尚未选择 Interception 物理键盘")

            pressed: list[InterceptionKeyStroke] = []
            failure: Exception | None = None
            try:
                for vk in (*combination.modifiers, combination.key):
                    stroke = self._stroke_for_vk(vk, is_down=True)
                    self._send_stroke_locked(context, keyboard.device_id, stroke)
                    pressed.append(stroke)
                    self._pressed.append(stroke)
                time.sleep(max(hold_ms, 0) / 1000)
            except Exception as exc:
                failure = exc
                raise
            finally:
                release_error = self._release_strokes_locked(context, keyboard.device_id, pressed)
                if release_error is not None and failure is None:
                    raise release_error

    def disconnect(self) -> None:
        with self._lock:
            context = self._context
            if context is None:
                return
            keyboard = self._selected
            try:
                if keyboard is not None:
                    self._release_strokes_locked(context, keyboard.device_id, list(self._pressed))
            finally:
                self._pressed.clear()
                self._context = None
                self._selected = None
                if self._destroy_context is not None:
                    self._destroy_context(context)

    def _load_dll_locked(self) -> None:
        if self._dll is not None:
            return
        dll_path = self._find_dll_path()
        try:
            dll = ctypes.CDLL(str(dll_path), use_last_error=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 193:
                architecture = "x64" if ctypes.sizeof(ctypes.c_void_p) == 8 else "x86"
                raise InterceptionError(
                    f"无法加载 interception.dll（Windows 错误 193）：DLL 架构不匹配。当前 Python/EXE 为 {architecture}，"
                    f"请提供 {architecture} interception.dll。"
                ) from exc
            raise InterceptionError(f"无法加载 interception.dll：{exc}") from exc

        try:
            create_context = dll.interception_create_context
            get_hardware_id = dll.interception_get_hardware_id
            send = dll.interception_send
            destroy_context = dll.interception_destroy_context
        except AttributeError as exc:
            raise InterceptionError("interception.dll 缺少所需导出函数，请使用官方兼容版本") from exc

        create_context.argtypes = []
        create_context.restype = ctypes.c_void_p
        get_hardware_id.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.LPWSTR, ctypes.c_uint]
        get_hardware_id.restype = ctypes.c_uint
        send.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.POINTER(InterceptionKeyStroke), ctypes.c_uint]
        send.restype = ctypes.c_int
        destroy_context.argtypes = [ctypes.c_void_p]
        destroy_context.restype = None

        self._dll = dll
        self._create_context = create_context
        self._get_hardware_id = get_hardware_id
        self._send = send
        self._destroy_context = destroy_context

    @staticmethod
    def _find_dll_path() -> Path:
        candidates: list[Path] = []
        explicit = os.environ.get("GAMECONTROL_INTERCEPTION_DLL", "").strip()
        if explicit:
            explicit_path = Path(explicit).expanduser()
            if not explicit_path.is_absolute():
                raise InterceptionError(
                    "环境变量 GAMECONTROL_INTERCEPTION_DLL 必须是 interception.dll 的绝对路径"
                )
            candidates.append(explicit_path)
        if getattr(sys, "frozen", False):
            candidates.append(Path(sys.executable).resolve().parent / "interception.dll")
        else:
            candidates.append(Path(__file__).resolve().parent.parent / "interception.dll")
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app_data:
            candidates.append(
                Path(local_app_data) / "GameControl" / "drivers" / "Interception" / "v1.0.1" / "x64" / "interception.dll"
            )

        for candidate in candidates:
            try:
                resolved = candidate.resolve(strict=True)
            except OSError:
                continue
            if resolved.is_file():
                return resolved
        locations = "；".join(str(path) for path in candidates)
        raise InterceptionError(
            "未找到 interception.dll。请通过环境变量 GAMECONTROL_INTERCEPTION_DLL 显式指定 DLL，"
            f"或将其放在程序同目录。已检查：{locations}"
        )

    def _require_context_locked(self) -> int:
        if self._context is None:
            raise InterceptionError("Interception 驱动未连接")
        return self._context

    def _stroke_for_vk(self, vk: int, is_down: bool) -> InterceptionKeyStroke:
        scan = int(self.user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC_EX))
        if not scan:
            raise ValueError(f"无法将虚拟键转换为 Interception 扫描码：0x{vk:02X}")
        prefix = (scan >> 8) & 0xFF
        if prefix == 0xE0:
            state = INTERCEPTION_KEY_E0
        elif prefix == 0xE1:
            state = INTERCEPTION_KEY_E1
        elif prefix == 0:
            state = INTERCEPTION_KEY_E0 if vk in _NAVIGATION_E0_VKS else 0
        else:
            raise ValueError(f"无法识别虚拟键 0x{vk:02X} 的扩展扫描码：0x{scan:04X}")
        if not is_down:
            state |= INTERCEPTION_KEY_UP
        return InterceptionKeyStroke(code=scan & 0xFF, state=state, information=0)

    def _send_stroke_locked(self, context: int, device_id: int, stroke: InterceptionKeyStroke) -> None:
        assert self._send is not None
        sent = self._send(context, device_id, ctypes.byref(stroke), 1)
        if sent != 1:
            raise InterceptionError(f"Interception 发送按键失败（设备 {device_id}，返回值 {sent}）")

    def _release_strokes_locked(
        self,
        context: int,
        device_id: int,
        strokes: list[InterceptionKeyStroke],
    ) -> Exception | None:
        first_error: Exception | None = None
        for stroke in reversed(strokes):
            try:
                released = InterceptionKeyStroke(
                    code=stroke.code,
                    state=stroke.state | INTERCEPTION_KEY_UP,
                    information=stroke.information,
                )
                self._send_stroke_locked(context, device_id, released)
            except Exception as exc:
                if first_error is None:
                    first_error = exc
            else:
                try:
                    self._pressed.remove(stroke)
                except ValueError:
                    pass
        return first_error
