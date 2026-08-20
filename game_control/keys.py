from __future__ import annotations

from dataclasses import dataclass


_NAMED_KEYS = {
    "BACKSPACE": 0x08,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "SHIFT": 0x10,
    "CTRL": 0x11,
    "CONTROL": 0x11,
    "ALT": 0x12,
    "PAUSE": 0x13,
    "CAPSLOCK": 0x14,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "SPACE": 0x20,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "WIN": 0x5B,
    "LWIN": 0x5B,
    "RWIN": 0x5C,
    "NUM0": 0x60,
    "NUM1": 0x61,
    "NUM2": 0x62,
    "NUM3": 0x63,
    "NUM4": 0x64,
    "NUM5": 0x65,
    "NUM6": 0x66,
    "NUM7": 0x67,
    "NUM8": 0x68,
    "NUM9": 0x69,
    "MULTIPLY": 0x6A,
    "ADD": 0x6B,
    "SUBTRACT": 0x6D,
    "DECIMAL": 0x6E,
    "DIVIDE": 0x6F,
    "NUMLOCK": 0x90,
    "SCROLLLOCK": 0x91,
    ";": 0xBA,
    "=": 0xBB,
    "PLUS": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}
_NAMED_KEYS.update({f"F{number}": 0x6F + number for number in range(1, 25)})

_ALIASES = {
    "空格": "SPACE",
    "回车": "ENTER",
    "退格": "BACKSPACE",
    "删除": "DELETE",
    "上": "UP",
    "下": "DOWN",
    "左": "LEFT",
    "右": "RIGHT",
}

_MODIFIER_ORDER = {0x11: 0, 0x10: 1, 0x12: 2, 0x5B: 3, 0x5C: 3}

_CAPTURE_MODIFIERS = {
    "Control_L": "CTRL",
    "Control_R": "CTRL",
    "Shift_L": "SHIFT",
    "Shift_R": "SHIFT",
    "Alt_L": "ALT",
    "Alt_R": "ALT",
    "Win_L": "WIN",
    "Win_R": "WIN",
    "Super_L": "WIN",
    "Super_R": "WIN",
}

_CAPTURE_KEY_NAMES = {
    "BackSpace": "BACKSPACE",
    "Tab": "TAB",
    "Return": "ENTER",
    "KP_Enter": "ENTER",
    "Pause": "PAUSE",
    "Caps_Lock": "CAPSLOCK",
    "Escape": "ESC",
    "space": "SPACE",
    "Prior": "PAGEUP",
    "Next": "PAGEDOWN",
    "End": "END",
    "Home": "HOME",
    "Left": "LEFT",
    "Up": "UP",
    "Right": "RIGHT",
    "Down": "DOWN",
    "Insert": "INSERT",
    "Delete": "DELETE",
    "Num_Lock": "NUMLOCK",
    "Scroll_Lock": "SCROLLLOCK",
    "semicolon": ";",
    "equal": "=",
    "comma": ",",
    "minus": "-",
    "period": ".",
    "slash": "/",
    "grave": "`",
    "bracketleft": "[",
    "backslash": "\\",
    "bracketright": "]",
    "apostrophe": "'",
    "KP_Multiply": "MULTIPLY",
    "KP_Add": "ADD",
    "KP_Subtract": "SUBTRACT",
    "KP_Decimal": "DECIMAL",
    "KP_Divide": "DIVIDE",
}
_CAPTURE_KEY_NAMES.update({f"KP_{number}": f"NUM{number}" for number in range(10)})

# Tk reports the character produced by Shift. Convert it back to the physical
# number/punctuation key and retain Shift in the captured combination.
_SHIFTED_CAPTURE_KEYS = {
    "exclam": "1",
    "at": "2",
    "numbersign": "3",
    "dollar": "4",
    "percent": "5",
    "asciicircum": "6",
    "ampersand": "7",
    "asterisk": "8",
    "parenleft": "9",
    "parenright": "0",
    "underscore": "-",
    "plus": "=",
    "braceleft": "[",
    "bar": "\\",
    "braceright": "]",
    "colon": ";",
    "quotedbl": "'",
    "less": ",",
    "greater": ".",
    "question": "/",
    "asciitilde": "`",
}


@dataclass(frozen=True, slots=True)
class KeyCombination:
    display: str
    modifiers: tuple[int, ...]
    key: int


def capture_modifier_name(keysym: str) -> str | None:
    return _CAPTURE_MODIFIERS.get(keysym)


def capture_key_expression(keysym: str, state: int, held_modifiers: set[str] | None = None) -> str:
    if capture_modifier_name(keysym):
        raise ValueError("请继续按下组合键中的普通键")

    key_name = _CAPTURE_KEY_NAMES.get(keysym) or _SHIFTED_CAPTURE_KEYS.get(keysym)
    if key_name is None and keysym.startswith("F") and keysym[1:].isdigit():
        number = int(keysym[1:])
        if 1 <= number <= 24:
            key_name = keysym
    if key_name is None and len(keysym) == 1 and keysym.isascii() and keysym.isalnum():
        key_name = keysym.upper()
    if key_name is None:
        raise ValueError(f"暂不支持采集该键：{keysym}")

    modifiers = set(held_modifiers or ())
    if state & 0x0004:
        modifiers.add("CTRL")
    if state & 0x0001:
        modifiers.add("SHIFT")
    if state & (0x0008 | 0x20000):
        modifiers.add("ALT")
    if state & 0x0040:
        modifiers.add("WIN")
    ordered = [name for name in ("CTRL", "SHIFT", "ALT", "WIN") if name in modifiers]
    return "+".join([*ordered, key_name])


def key_name_to_vk(name: str) -> int:
    normalized = _ALIASES.get(name.strip(), name.strip().upper())
    if len(normalized) == 1 and ("A" <= normalized <= "Z" or "0" <= normalized <= "9"):
        return ord(normalized)
    try:
        return _NAMED_KEYS[normalized]
    except KeyError as exc:
        raise ValueError(f"不支持的键位：{name}") from exc


def parse_key_combination(expression: str) -> KeyCombination:
    parts = [part.strip() for part in expression.split("+") if part.strip()]
    if not parts:
        raise ValueError("键位不能为空")

    values = [key_name_to_vk(part) for part in parts]
    if len(set(values)) != len(values):
        raise ValueError("组合键中不能包含重复键位")

    modifier_values = set(_MODIFIER_ORDER)
    modifiers = [value for value in values if value in modifier_values]
    normal_keys = [value for value in values if value not in modifier_values]
    if len(values) == 1 and len(modifiers) == 1:
        display = parts[0].upper()
        return KeyCombination(display, (), modifiers[0])
    if len(normal_keys) != 1:
        raise ValueError("组合键必须包含且只包含一个普通键")

    modifiers.sort(key=_MODIFIER_ORDER.__getitem__)
    display_parts = [part.strip().upper() for part in parts]
    return KeyCombination("+".join(display_parts), tuple(modifiers), normal_keys[0])
