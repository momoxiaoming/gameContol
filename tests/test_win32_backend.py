import ctypes
import unittest
from unittest.mock import Mock

from game_control.keys import parse_key_combination
from game_control.win32_backend import INPUT, KEYBDINPUT, Win32Backend


class Win32StructureTests(unittest.TestCase):
    def test_input_structure_matches_windows_abi(self) -> None:
        expected_size = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28

        self.assertEqual(ctypes.sizeof(INPUT), expected_size)

    def test_keyboard_input_contains_pointer_sized_extra_info(self) -> None:
        expected_size = 24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 16

        self.assertEqual(ctypes.sizeof(KEYBDINPUT), expected_size)

    def test_send_input_does_not_implicitly_foreground_target(self) -> None:
        backend = object.__new__(Win32Backend)
        backend.user32 = Mock()
        backend.user32.IsWindow.return_value = True
        backend.user32.GetForegroundWindow.return_value = 200
        backend.user32.GetAncestor.side_effect = lambda hwnd, _flag: hwnd

        with self.assertRaisesRegex(RuntimeError, "不在前台"):
            backend.send_input_combination(100, parse_key_combination("A"))

        backend.user32.SetForegroundWindow.assert_not_called()
        backend.user32.BringWindowToTop.assert_not_called()
        backend.user32.SetFocus.assert_not_called()

    def test_inject_focus_requires_existing_foreground_window(self) -> None:
        backend = object.__new__(Win32Backend)
        backend.user32 = Mock()
        backend.user32.IsWindow.return_value = True
        backend.user32.GetForegroundWindow.return_value = 200
        backend.user32.GetAncestor.side_effect = lambda hwnd, _flag: hwnd

        with self.assertRaisesRegex(RuntimeError, "不在前台"):
            backend.inject_focus(100)

        backend.user32.SetForegroundWindow.assert_not_called()
        backend.user32.SetFocus.assert_not_called()

    def test_inject_focus_never_foregrounds_an_already_foreground_target(self) -> None:
        backend = object.__new__(Win32Backend)
        backend.user32 = Mock()
        backend.kernel32 = Mock()
        backend.user32.IsWindow.return_value = True
        backend.user32.GetForegroundWindow.return_value = 100
        backend.user32.GetAncestor.side_effect = lambda hwnd, _flag: hwnd
        backend.user32.GetWindowThreadProcessId.return_value = 20
        backend.kernel32.GetCurrentThreadId.return_value = 10
        backend._resolve_input_recipient = Mock(return_value=101)
        backend._focused_descendant = Mock(return_value=101)

        self.assertEqual(backend.inject_focus(100), 101)

        backend.user32.SetFocus.assert_called_once_with(101)
        backend.user32.SetForegroundWindow.assert_not_called()


if __name__ == "__main__":
    unittest.main()
