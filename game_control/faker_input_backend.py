from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import wintypes

from .keys import KeyCombination


FAKERINPUT_VENDOR_ID = 0xFE0F
FAKERINPUT_PRODUCT_ID = 0x00FF
FAKERINPUT_CONTROL_REPORT_ID = 0x40
FAKERINPUT_KEYBOARD_REPORT_ID = 0x01
RELEASED_KEYBOARD_REPORT = bytes((FAKERINPUT_KEYBOARD_REPORT_ID, 0, 0, 0, 0, 0, 0, 0, 0))

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
DIGCF_PRESENT = 0x00000002
DIGCF_DEVICEINTERFACE = 0x00000010
ERROR_NO_MORE_ITEMS = 259


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wintypes.DWORD),
        ("Reserved", ctypes.c_size_t),
    ]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Size", wintypes.ULONG),
        ("VendorID", wintypes.USHORT),
        ("ProductID", wintypes.USHORT),
        ("VersionNumber", wintypes.USHORT),
    ]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


_MODIFIER_BITS = {
    0x11: 0x01,  # VK_CONTROL -> left control
    0x10: 0x02,  # VK_SHIFT -> left shift
    0x12: 0x04,  # VK_MENU -> left alt
    0x5B: 0x08,  # VK_LWIN -> left GUI
    0x5C: 0x80,  # VK_RWIN -> right GUI
}

_VK_TO_HID_USAGE = {
    0x08: 0x2A,  # Backspace
    0x09: 0x2B,  # Tab
    0x0D: 0x28,  # Enter
    0x13: 0x48,  # Pause
    0x14: 0x39,  # Caps Lock
    0x1B: 0x29,  # Escape
    0x20: 0x2C,  # Space
    0x21: 0x4B,  # Page Up
    0x22: 0x4E,  # Page Down
    0x23: 0x4D,  # End
    0x24: 0x4A,  # Home
    0x25: 0x50,  # Left
    0x26: 0x52,  # Up
    0x27: 0x4F,  # Right
    0x28: 0x51,  # Down
    0x2D: 0x49,  # Insert
    0x2E: 0x4C,  # Delete
    0x60: 0x62,  # Numpad 0
    0x61: 0x59,
    0x62: 0x5A,
    0x63: 0x5B,
    0x64: 0x5C,
    0x65: 0x5D,
    0x66: 0x5E,
    0x67: 0x5F,
    0x68: 0x60,
    0x69: 0x61,  # Numpad 9
    0x6A: 0x55,  # Numpad multiply
    0x6B: 0x57,  # Numpad add
    0x6D: 0x56,  # Numpad subtract
    0x6E: 0x63,  # Numpad decimal
    0x6F: 0x54,  # Numpad divide
    0x90: 0x53,  # Num Lock
    0x91: 0x47,  # Scroll Lock
    0xBA: 0x33,  # ;
    0xBB: 0x2E,  # =
    0xBC: 0x36,  # ,
    0xBD: 0x2D,  # -
    0xBE: 0x37,  # .
    0xBF: 0x38,  # /
    0xC0: 0x35,  # `
    0xDB: 0x2F,  # [
    0xDC: 0x31,  # backslash
    0xDD: 0x30,  # ]
    0xDE: 0x34,  # '
}
_VK_TO_HID_USAGE.update({vk: 0x04 + (vk - ord("A")) for vk in range(ord("A"), ord("Z") + 1)})
_VK_TO_HID_USAGE.update({vk: 0x1E + (vk - ord("1")) for vk in range(ord("1"), ord("9") + 1)})
_VK_TO_HID_USAGE[ord("0")] = 0x27
_VK_TO_HID_USAGE.update({0x70 + index: 0x3A + index for index in range(12)})


class FakerInputError(RuntimeError):
    pass


def build_keyboard_report(combination: KeyCombination) -> bytes:
    modifier_flags = 0
    for vk in combination.modifiers:
        try:
            modifier_flags |= _MODIFIER_BITS[vk]
        except KeyError as exc:
            raise ValueError(f"FakerInput 不支持该修饰键：0x{vk:02X}") from exc

    key_usage = 0
    if combination.key in _MODIFIER_BITS:
        modifier_flags |= _MODIFIER_BITS[combination.key]
    else:
        try:
            key_usage = _VK_TO_HID_USAGE[combination.key]
        except KeyError as exc:
            if 0x7C <= combination.key <= 0x87:
                raise ValueError("当前 FakerInput 驱动不支持 F13-F24，请改用其他键位") from exc
            raise ValueError(f"FakerInput 不支持该键位：0x{combination.key:02X}") from exc

    return bytes((FAKERINPUT_KEYBOARD_REPORT_ID, modifier_flags, 0, key_usage, 0, 0, 0, 0, 0))


def build_control_packet(keyboard_report: bytes, output_report_length: int) -> bytes:
    if len(keyboard_report) != 9:
        raise ValueError("FakerInput 键盘报告长度必须为 9 字节")
    minimum_length = 2 + len(keyboard_report)
    if output_report_length < minimum_length:
        raise ValueError("FakerInput 控制端点报告长度无效")
    packet = bytes((FAKERINPUT_CONTROL_REPORT_ID, len(keyboard_report))) + keyboard_report
    return packet.ljust(output_report_length, b"\0")


class FakerInputBackend:
    """Send keyboard HID reports through an installed FakerInput driver."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise OSError("FakerInput 虚拟 HID 仅支持 Windows")
        self.hid = ctypes.WinDLL("hid", use_last_error=True)
        self.setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._configure_signatures()
        self._handle: int | None = None
        self._output_report_length = 0
        self._lock = threading.RLock()

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._handle is not None

    def connect(self) -> None:
        with self._lock:
            if self._handle is not None:
                return
            handle, output_length = self._open_control_device()
            self._handle = handle
            self._output_report_length = output_length

    def disconnect(self) -> None:
        with self._lock:
            handle = self._handle
            if handle is None:
                return
            try:
                self._write_report(RELEASED_KEYBOARD_REPORT)
            except FakerInputError:
                pass
            finally:
                self._handle = None
                self._output_report_length = 0
                self.kernel32.CloseHandle(handle)

    def validate_combination(self, combination: KeyCombination) -> None:
        build_keyboard_report(combination)

    def send_combination(self, hwnd: int, combination: KeyCombination, hold_ms: int = 30) -> None:
        del hwnd  # HID reports are system-wide; the UI focuses the selected target before execution.
        pressed_report = build_keyboard_report(combination)
        with self._lock:
            if self._handle is None:
                raise FakerInputError("FakerInput 驱动连接已断开")
            try:
                self._write_report(pressed_report)
                time.sleep(max(hold_ms, 0) / 1000)
            except Exception:
                try:
                    self._write_report(RELEASED_KEYBOARD_REPORT)
                except FakerInputError:
                    pass
                raise
            else:
                self._write_report(RELEASED_KEYBOARD_REPORT)

    def _configure_signatures(self) -> None:
        self.hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
        self.hid.HidD_GetHidGuid.restype = None
        self.hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
        self.hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
        self.hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
        self.hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
        self.hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
        self.hid.HidD_FreePreparsedData.restype = wintypes.BOOLEAN
        self.hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
        self.hid.HidP_GetCaps.restype = wintypes.LONG

        self.setupapi.SetupDiGetClassDevsW.argtypes = [
            ctypes.POINTER(GUID),
            wintypes.LPCWSTR,
            wintypes.HWND,
            wintypes.DWORD,
        ]
        self.setupapi.SetupDiGetClassDevsW.restype = wintypes.HANDLE
        self.setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
            wintypes.HANDLE,
            ctypes.c_void_p,
            ctypes.POINTER(GUID),
            wintypes.DWORD,
            ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
        ]
        self.setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
        self.setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        self.setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wintypes.BOOL
        self.setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wintypes.HANDLE]
        self.setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

        self.kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HANDLE,
        ]
        self.kernel32.CreateFileW.restype = wintypes.HANDLE
        self.kernel32.WriteFile.argtypes = [
            wintypes.HANDLE,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            ctypes.c_void_p,
        ]
        self.kernel32.WriteFile.restype = wintypes.BOOL
        self.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel32.CloseHandle.restype = wintypes.BOOL

    def _open_control_device(self) -> tuple[int, int]:
        hid_guid = GUID()
        self.hid.HidD_GetHidGuid(ctypes.byref(hid_guid))
        device_info = self.setupapi.SetupDiGetClassDevsW(
            ctypes.byref(hid_guid),
            None,
            None,
            DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
        )
        invalid_handle = ctypes.c_void_p(-1).value
        if device_info == invalid_handle:
            raise FakerInputError("无法枚举 Windows HID 设备")

        try:
            index = 0
            while True:
                interface_data = SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(SP_DEVICE_INTERFACE_DATA))
                if not self.setupapi.SetupDiEnumDeviceInterfaces(
                    device_info,
                    None,
                    ctypes.byref(hid_guid),
                    index,
                    ctypes.byref(interface_data),
                ):
                    if ctypes.get_last_error() == ERROR_NO_MORE_ITEMS:
                        break
                    index += 1
                    continue
                index += 1
                path = self._get_interface_path(device_info, interface_data)
                if not path:
                    continue
                handle = self.kernel32.CreateFileW(
                    path,
                    GENERIC_READ | GENERIC_WRITE,
                    FILE_SHARE_READ | FILE_SHARE_WRITE,
                    None,
                    OPEN_EXISTING,
                    0,
                    None,
                )
                if handle == invalid_handle:
                    continue
                output_length = self._matching_control_report_length(handle)
                if output_length:
                    return int(handle), output_length
                self.kernel32.CloseHandle(handle)
        finally:
            self.setupapi.SetupDiDestroyDeviceInfoList(device_info)

        raise FakerInputError(
            "未检测到 FakerInput 虚拟键盘驱动。请先从官方项目安装驱动，"
            "然后重新启动本程序：https://github.com/Ryochan7/FakerInput/releases"
        )

    def _get_interface_path(
        self,
        device_info: int,
        interface_data: SP_DEVICE_INTERFACE_DATA,
    ) -> str | None:
        required_size = wintypes.DWORD()
        self.setupapi.SetupDiGetDeviceInterfaceDetailW(
            device_info,
            ctypes.byref(interface_data),
            None,
            0,
            ctypes.byref(required_size),
            None,
        )
        if required_size.value == 0:
            return None
        detail_buffer = ctypes.create_string_buffer(required_size.value)
        detail_cb_size = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
        ctypes.cast(detail_buffer, ctypes.POINTER(wintypes.DWORD))[0] = detail_cb_size
        if not self.setupapi.SetupDiGetDeviceInterfaceDetailW(
            device_info,
            ctypes.byref(interface_data),
            detail_buffer,
            required_size,
            None,
            None,
        ):
            return None
        return ctypes.wstring_at(ctypes.addressof(detail_buffer) + ctypes.sizeof(wintypes.DWORD))

    def _matching_control_report_length(self, handle: int) -> int:
        attributes = HIDD_ATTRIBUTES(Size=ctypes.sizeof(HIDD_ATTRIBUTES))
        if not self.hid.HidD_GetAttributes(handle, ctypes.byref(attributes)):
            return 0
        if attributes.VendorID != FAKERINPUT_VENDOR_ID or attributes.ProductID != FAKERINPUT_PRODUCT_ID:
            return 0

        preparsed_data = ctypes.c_void_p()
        if not self.hid.HidD_GetPreparsedData(handle, ctypes.byref(preparsed_data)):
            return 0
        try:
            caps = HIDP_CAPS()
            status = self.hid.HidP_GetCaps(preparsed_data, ctypes.byref(caps))
            if status < 0 or caps.UsagePage != 0xFF00 or caps.Usage != 0x01:
                return 0
            return int(caps.OutputReportByteLength)
        finally:
            self.hid.HidD_FreePreparsedData(preparsed_data)

    def _write_report(self, keyboard_report: bytes) -> None:
        handle = self._handle
        if handle is None:
            raise FakerInputError("FakerInput 驱动未连接")
        packet = build_control_packet(keyboard_report, self._output_report_length)
        buffer = ctypes.create_string_buffer(packet, len(packet))
        written = wintypes.DWORD()
        if not self.kernel32.WriteFile(handle, buffer, len(packet), ctypes.byref(written), None):
            error = ctypes.get_last_error()
            raise FakerInputError(f"FakerInput 写入失败（Windows 错误 {error}）")
        if written.value != len(packet):
            raise FakerInputError(f"FakerInput 写入不完整：{written.value}/{len(packet)} 字节")
