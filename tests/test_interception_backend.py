import ctypes
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from game_control import interception_backend as module
from game_control.interception_backend import (
    INTERCEPTION_KEY_E0,
    INTERCEPTION_KEY_E1,
    INTERCEPTION_KEY_UP,
    InterceptionBackend,
    InterceptionError,
    InterceptionKeyStroke,
    InterceptionKeyboard,
)
from game_control.keys import parse_key_combination


class FakeUser32:
    def __init__(self, scans: dict[int, int]) -> None:
        self.scans = scans
        self.calls: list[tuple[int, int]] = []

    def MapVirtualKeyW(self, virtual_key: int, map_type: int) -> int:
        self.calls.append((virtual_key, map_type))
        return self.scans.get(virtual_key, 0)


def stroke_value(pointer: object) -> InterceptionKeyStroke:
    return ctypes.cast(pointer, ctypes.POINTER(InterceptionKeyStroke)).contents


def make_backend(
    scans: dict[int, int] | None = None,
    send: object | None = None,
) -> InterceptionBackend:
    backend = object.__new__(InterceptionBackend)
    backend.user32 = FakeUser32(scans or {})
    backend._dll = object()
    backend._create_context = None
    backend._get_hardware_id = None
    backend._send = send
    backend._destroy_context = None
    backend._context = 123
    backend._selected = InterceptionKeyboard(1, "keyboard-a")
    backend._pressed = []
    backend._lock = threading.RLock()
    return backend


class InterceptionStructureTests(unittest.TestCase):
    def test_keystroke_has_interception_abi_size(self) -> None:
        self.assertEqual(ctypes.sizeof(InterceptionKeyStroke), 8)

    def test_keyboard_from_dict_accepts_valid_value(self) -> None:
        keyboard = InterceptionKeyboard.from_dict({"device_id": "2", "hardware_id": " HID\\A "})

        self.assertEqual(keyboard, InterceptionKeyboard(2, "HID\\A"))

    def test_keyboard_from_dict_rejects_invalid_values(self) -> None:
        invalid_values = (
            None,
            [],
            {},
            {"device_id": 0, "hardware_id": "hid"},
            {"device_id": 11, "hardware_id": "hid"},
            {"device_id": "bad", "hardware_id": "hid"},
            {"device_id": 1, "hardware_id": "  "},
        )

        for value in invalid_values:
            with self.subTest(value=value):
                self.assertIsNone(InterceptionKeyboard.from_dict(value))


class InterceptionScanCodeTests(unittest.TestCase):
    def test_maps_a_scan_code_and_key_up(self) -> None:
        backend = make_backend({0x41: 0x1E})

        down = backend._stroke_for_vk(0x41, is_down=True)
        up = backend._stroke_for_vk(0x41, is_down=False)

        self.assertEqual((down.code, down.state), (0x1E, 0))
        self.assertEqual((up.code, up.state), (0x1E, INTERCEPTION_KEY_UP))

    def test_maps_low_byte_extended_navigation_scan_codes_as_e0(self) -> None:
        for virtual_key, scan_code in ((0x25, 0x4B), (0x2E, 0x53)):
            with self.subTest(virtual_key=virtual_key):
                backend = make_backend({virtual_key: scan_code})

                down = backend._stroke_for_vk(virtual_key, is_down=True)
                up = backend._stroke_for_vk(virtual_key, is_down=False)

                self.assertEqual(down.code, scan_code)
                self.assertEqual(down.state, INTERCEPTION_KEY_E0)
                self.assertEqual(up.code, scan_code)
                self.assertEqual(up.state, INTERCEPTION_KEY_E0 | INTERCEPTION_KEY_UP)

    def test_maps_pause_e1_scan_code(self) -> None:
        backend = make_backend({0x13: 0xE11D})

        down = backend._stroke_for_vk(0x13, is_down=True)
        up = backend._stroke_for_vk(0x13, is_down=False)

        self.assertEqual(down.code, 0x1D)
        self.assertEqual(down.state, INTERCEPTION_KEY_E1)
        self.assertEqual(up.code, 0x1D)
        self.assertEqual(up.state, INTERCEPTION_KEY_E1 | INTERCEPTION_KEY_UP)

    def test_rejects_zero_map_virtual_key_result(self) -> None:
        backend = make_backend({0x41: 0})

        with self.assertRaisesRegex(ValueError, "无法将虚拟键转换"):
            backend._stroke_for_vk(0x41, is_down=True)


class InterceptionSendTests(unittest.TestCase):
    def test_combination_sends_down_in_order_and_releases_in_reverse_order(self) -> None:
        scans = {0x11: 0x1D, 0x10: 0x2A, 0x41: 0x1E}
        calls: list[tuple[int, int]] = []

        def send(_context: int, _device: int, pointer: object, _count: int) -> int:
            stroke = stroke_value(pointer)
            calls.append((stroke.code, stroke.state))
            return 1

        backend = make_backend(scans, send)
        backend.send_combination(456, parse_key_combination("CTRL+SHIFT+A"), hold_ms=0)

        self.assertEqual(
            calls,
            [
                (0x1D, 0),
                (0x2A, 0),
                (0x1E, 0),
                (0x1E, INTERCEPTION_KEY_UP),
                (0x2A, INTERCEPTION_KEY_UP),
                (0x1D, INTERCEPTION_KEY_UP),
            ],
        )
        self.assertEqual(backend._pressed, [])

    def test_failed_down_releases_previously_pressed_keys_and_reraises_original_error(self) -> None:
        scans = {0x11: 0x1D, 0x10: 0x2A, 0x41: 0x1E}
        calls: list[tuple[int, int]] = []
        attempts = 0

        def send(_context: int, _device: int, pointer: object, _count: int) -> int:
            nonlocal attempts
            attempts += 1
            stroke = stroke_value(pointer)
            calls.append((stroke.code, stroke.state))
            return 0 if attempts == 2 else 1

        backend = make_backend(scans, send)

        with self.assertRaisesRegex(InterceptionError, "发送按键失败"):
            backend.send_combination(456, parse_key_combination("CTRL+SHIFT+A"), hold_ms=0)

        self.assertEqual(calls, [(0x1D, 0), (0x2A, 0), (0x1D, INTERCEPTION_KEY_UP)])
        self.assertEqual(backend._pressed, [])

    def test_release_failure_keeps_pressed_stroke_for_disconnect_retry(self) -> None:
        calls: list[tuple[int, int]] = []
        attempts = 0

        def send(_context: int, _device: int, pointer: object, _count: int) -> int:
            nonlocal attempts
            attempts += 1
            stroke = stroke_value(pointer)
            calls.append((stroke.code, stroke.state))
            return 0 if attempts == 1 else 1

        backend = make_backend(send=send)
        pressed = InterceptionKeyStroke(code=0x1D, state=0, information=0)
        backend._pressed.append(pressed)

        first_error = backend._release_strokes_locked(123, 1, [pressed])

        self.assertIsInstance(first_error, InterceptionError)
        self.assertEqual(backend._pressed, [pressed])

        destroyed: list[int] = []
        backend._destroy_context = destroyed.append
        backend.disconnect()

        self.assertEqual(calls, [(0x1D, INTERCEPTION_KEY_UP), (0x1D, INTERCEPTION_KEY_UP)])
        self.assertEqual(backend._pressed, [])
        self.assertEqual(destroyed, [123])

    def test_disconnect_destroys_context_and_is_idempotent(self) -> None:
        destroyed: list[int] = []
        backend = make_backend(send=lambda *_args: 1)
        backend._destroy_context = destroyed.append

        backend.disconnect()
        backend.disconnect()

        self.assertEqual(destroyed, [123])
        self.assertFalse(backend.connected)
        self.assertIsNone(backend.selected_keyboard)


class InterceptionDeviceTests(unittest.TestCase):
    def test_hardware_enumeration_passes_byte_buffer_size(self) -> None:
        sizes: list[int] = []
        backend = make_backend()

        def get_hardware_id(_context: int, device_id: int, buffer: object, size: int) -> int:
            sizes.append(size)
            if device_id == 1:
                buffer.value = "HID\\keyboard-a"
                return len(buffer.value)
            return 0

        backend._get_hardware_id = get_hardware_id
        keyboards = backend.list_keyboards()

        self.assertEqual(keyboards, [InterceptionKeyboard(1, "HID\\keyboard-a")])
        self.assertEqual(sizes, [ctypes.sizeof(ctypes.create_unicode_buffer(module._HARDWARE_ID_BUFFER_SIZE))] * 10)

    def test_select_keyboard_prefers_exact_device_and_hardware_match(self) -> None:
        backend = make_backend()
        saved = InterceptionKeyboard(2, "keyboard-a")
        available = [InterceptionKeyboard(1, "keyboard-a"), InterceptionKeyboard(2, "keyboard-a")]

        with patch.object(InterceptionBackend, "list_keyboards", return_value=available):
            selected = backend.select_keyboard(saved)

        self.assertEqual(selected, InterceptionKeyboard(2, "keyboard-a"))

    def test_select_keyboard_uses_unique_hardware_match(self) -> None:
        backend = make_backend()
        saved = InterceptionKeyboard(2, "keyboard-a")
        available = [InterceptionKeyboard(4, "keyboard-a")]

        with patch.object(InterceptionBackend, "list_keyboards", return_value=available):
            selected = backend.select_keyboard(saved)

        self.assertEqual(selected, available[0])

    def test_select_keyboard_rejects_duplicate_hardware_match(self) -> None:
        backend = make_backend()
        saved = InterceptionKeyboard(2, "keyboard-a")
        available = [InterceptionKeyboard(3, "keyboard-a"), InterceptionKeyboard(4, "keyboard-a")]

        with patch.object(InterceptionBackend, "list_keyboards", return_value=available):
            with self.assertRaisesRegex(InterceptionError, "多个设备"):
                backend.select_keyboard(saved)

    def test_select_keyboard_reports_missing_match(self) -> None:
        backend = make_backend()
        saved = InterceptionKeyboard(2, "keyboard-a")

        with patch.object(InterceptionBackend, "list_keyboards", return_value=[]):
            with self.assertRaisesRegex(InterceptionError, "未找到已保存"):
                backend.select_keyboard(saved)


class InterceptionDllPathTests(unittest.TestCase):
    def test_find_dll_path_accepts_absolute_environment_path(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dll_path = Path(directory) / "interception.dll"
            dll_path.write_bytes(b"")
            with patch.dict(os.environ, {"GAMECONTROL_INTERCEPTION_DLL": str(dll_path)}):
                self.assertEqual(InterceptionBackend._find_dll_path(), dll_path.resolve())

    def test_find_dll_path_accepts_interception_dll_in_source_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source_root = Path(directory)
            (source_root / "game_control").mkdir()
            dll_path = source_root / "interception.dll"
            dll_path.write_bytes(b"")
            fake_file = source_root / "game_control" / "interception_backend.py"
            with patch.dict(os.environ, {"GAMECONTROL_INTERCEPTION_DLL": ""}), patch.object(
                module, "__file__", str(fake_file)
            ):
                self.assertEqual(InterceptionBackend._find_dll_path(), dll_path.resolve())

    def test_find_dll_path_rejects_relative_environment_path(self) -> None:
        with patch.dict(os.environ, {"GAMECONTROL_INTERCEPTION_DLL": "relative/interception.dll"}):
            with self.assertRaisesRegex(InterceptionError, "必须是 interception.dll 的绝对路径"):
                InterceptionBackend._find_dll_path()

    def test_find_dll_path_accepts_auto_installed_local_app_data_dll(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            dll_path = (
                Path(directory)
                / "GameControl"
                / "drivers"
                / "Interception"
                / "v1.0.1"
                / "x64"
                / "interception.dll"
            )
            dll_path.parent.mkdir(parents=True)
            dll_path.write_bytes(b"")
            with patch.dict(
                os.environ,
                {"GAMECONTROL_INTERCEPTION_DLL": "", "LOCALAPPDATA": directory},
            ):
                self.assertEqual(InterceptionBackend._find_dll_path(), dll_path.resolve())


if __name__ == "__main__":
    unittest.main()
