import unittest

from game_control.keys import capture_key_expression, capture_modifier_name, parse_key_combination


class KeyParsingTests(unittest.TestCase):
    def test_parses_single_letter(self) -> None:
        result = parse_key_combination("a")

        self.assertEqual(result.display, "A")
        self.assertEqual(result.key, ord("A"))
        self.assertEqual(result.modifiers, ())

    def test_parses_and_orders_modifiers(self) -> None:
        result = parse_key_combination("alt + shift + ctrl + f5")

        self.assertEqual(result.key, 0x74)
        self.assertEqual(result.modifiers, (0x11, 0x10, 0x12))

    def test_supports_chinese_alias(self) -> None:
        result = parse_key_combination("ctrl+空格")

        self.assertEqual(result.key, 0x20)
        self.assertEqual(result.modifiers, (0x11,))

    def test_parses_modifier_as_a_standalone_key(self) -> None:
        result = parse_key_combination("CTRL")

        self.assertEqual(result.display, "CTRL")
        self.assertEqual(result.modifiers, ())
        self.assertEqual(result.key, 0x11)

    def test_rejects_multiple_normal_keys(self) -> None:
        with self.assertRaisesRegex(ValueError, "只包含一个普通键"):
            parse_key_combination("A+B")

    def test_rejects_unknown_key(self) -> None:
        with self.assertRaisesRegex(ValueError, "不支持的键位"):
            parse_key_combination("NOT_A_KEY")

    def test_captures_plain_and_function_keys(self) -> None:
        self.assertEqual(capture_key_expression("a", 0), "A")
        self.assertEqual(capture_key_expression("F12", 0), "F12")
        self.assertEqual(capture_key_expression("Left", 0), "LEFT")

    def test_captures_combination_from_state_and_pressed_modifiers(self) -> None:
        self.assertEqual(capture_key_expression("a", 0x0005), "CTRL+SHIFT+A")
        self.assertEqual(capture_key_expression("space", 0, {"CTRL"}), "CTRL+SPACE")

    def test_captures_shifted_symbol_as_physical_key(self) -> None:
        self.assertEqual(capture_key_expression("exclam", 0x0001), "SHIFT+1")
        self.assertEqual(capture_key_expression("plus", 0x0001), "SHIFT+=")

    def test_identifies_modifier_keypress(self) -> None:
        self.assertEqual(capture_modifier_name("Control_L"), "CTRL")
        self.assertIsNone(capture_modifier_name("a"))


if __name__ == "__main__":
    unittest.main()
