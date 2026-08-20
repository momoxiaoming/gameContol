import ctypes
import unittest

from game_control.win32_backend import INPUT, KEYBDINPUT


class Win32StructureTests(unittest.TestCase):
    def test_input_structure_matches_windows_abi(self) -> None:
        expected_size = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28

        self.assertEqual(ctypes.sizeof(INPUT), expected_size)

    def test_keyboard_input_contains_pointer_sized_extra_info(self) -> None:
        expected_size = 24 if ctypes.sizeof(ctypes.c_void_p) == 8 else 16

        self.assertEqual(ctypes.sizeof(KEYBDINPUT), expected_size)


if __name__ == "__main__":
    unittest.main()
