import ctypes
import threading
import unittest

from game_control.faker_input_backend import (
    FakerInputBackend,
    GUID,
    HIDD_ATTRIBUTES,
    HIDP_CAPS,
    RELEASED_KEYBOARD_REPORT,
    SP_DEVICE_INTERFACE_DATA,
    build_control_packet,
    build_keyboard_report,
)
from game_control.keys import parse_key_combination


class FakerInputReportTests(unittest.TestCase):
    def test_windows_hid_structures_match_expected_abi(self) -> None:
        self.assertEqual(ctypes.sizeof(GUID), 16)
        self.assertEqual(ctypes.sizeof(HIDD_ATTRIBUTES), 12)
        self.assertEqual(ctypes.sizeof(HIDP_CAPS), 64)
        self.assertEqual(ctypes.sizeof(SP_DEVICE_INTERFACE_DATA), 32 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28)

    def test_builds_letter_report(self) -> None:
        report = build_keyboard_report(parse_key_combination("A"))

        self.assertEqual(report, bytes((0x01, 0x00, 0x00, 0x04, 0, 0, 0, 0, 0)))

    def test_builds_combination_modifier_flags(self) -> None:
        report = build_keyboard_report(parse_key_combination("CTRL+SHIFT+A"))

        self.assertEqual(report[1], 0x03)
        self.assertEqual(report[3], 0x04)

    def test_builds_standalone_modifier_report(self) -> None:
        report = build_keyboard_report(parse_key_combination("CTRL"))

        self.assertEqual(report[1], 0x01)
        self.assertEqual(report[3:], bytes(6))

    def test_maps_navigation_and_numpad_keys(self) -> None:
        self.assertEqual(build_keyboard_report(parse_key_combination("LEFT"))[3], 0x50)
        self.assertEqual(build_keyboard_report(parse_key_combination("NUM0"))[3], 0x62)

    def test_rejects_function_keys_not_supported_by_driver_descriptor(self) -> None:
        with self.assertRaisesRegex(ValueError, "F13-F24"):
            build_keyboard_report(parse_key_combination("F13"))

    def test_wraps_keyboard_report_in_control_packet(self) -> None:
        keyboard_report = build_keyboard_report(parse_key_combination("A"))
        packet = build_control_packet(keyboard_report, 65)

        self.assertEqual(len(packet), 65)
        self.assertEqual(packet[:2], bytes((0x40, 9)))
        self.assertEqual(packet[2:11], keyboard_report)
        self.assertEqual(packet[11:], bytes(54))

    def test_released_report_retains_keyboard_report_id(self) -> None:
        self.assertEqual(RELEASED_KEYBOARD_REPORT, bytes((0x01, 0, 0, 0, 0, 0, 0, 0, 0)))

    def test_sender_always_submits_release_report(self) -> None:
        reports: list[bytes] = []
        backend = object.__new__(FakerInputBackend)
        backend._handle = 1
        backend._lock = threading.RLock()
        backend._write_report = reports.append

        backend.send_combination(100, parse_key_combination("CTRL+A"), hold_ms=0)

        self.assertEqual(reports[0], build_keyboard_report(parse_key_combination("CTRL+A")))
        self.assertEqual(reports[1], RELEASED_KEYBOARD_REPORT)

    def test_rejects_invalid_control_endpoint_size(self) -> None:
        with self.assertRaisesRegex(ValueError, "端点报告长度无效"):
            build_control_packet(bytes(9), 10)


if __name__ == "__main__":
    unittest.main()
