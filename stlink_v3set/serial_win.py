"""Small Windows serial transport using the system API, without extra packages."""
import ctypes as C
from ctypes import wintypes as W
import re


class DCB(C.Structure):
    _fields_ = [
        ("length", W.DWORD), ("baud", W.DWORD), ("flags", W.DWORD),
        ("reserved", W.WORD), ("xon_limit", W.WORD), ("xoff_limit", W.WORD),
        ("bits", W.BYTE), ("parity", W.BYTE), ("stop", W.BYTE),
        ("xon", C.c_char), ("xoff", C.c_char), ("error", C.c_char),
        ("eof", C.c_char), ("event", C.c_char), ("reserved1", W.WORD),
    ]


class Timeouts(C.Structure):
    _fields_ = [(name, W.DWORD) for name in
                ("interval", "read_multiplier", "read_constant", "write_multiplier", "write_constant")]


class Serial:
    def __init__(self, port, baud=115200):
        if not re.fullmatch(r"COM[1-9][0-9]*", port.upper()):
            raise ValueError("Expected a COM port name")
        self.api = C.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateFileW": ([W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE], W.HANDLE),
            "GetCommState": ([W.HANDLE, C.POINTER(DCB)], W.BOOL),
            "SetCommState": ([W.HANDLE, C.POINTER(DCB)], W.BOOL),
            "GetCommTimeouts": ([W.HANDLE, C.POINTER(Timeouts)], W.BOOL),
            "SetCommTimeouts": ([W.HANDLE, C.POINTER(Timeouts)], W.BOOL),
            "ReadFile": ([W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p], W.BOOL),
            "WriteFile": ([W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p], W.BOOL),
            "CloseHandle": ([W.HANDLE], W.BOOL),
        }
        for name, (args, result) in signatures.items():
            fn = getattr(self.api, name)
            fn.argtypes, fn.restype = args, result
        self.handle = self.api.CreateFileW("\\\\.\\" + port.upper(), 0xC0000000, 0, None, 3, 0, None)
        if self.handle == C.c_void_p(-1).value:
            raise C.WinError(C.get_last_error())
        self.original_state = None
        self.original_timeouts = None
        try:
            state = DCB()
            state.length = C.sizeof(state)
            self._check(self.api.GetCommState(self.handle, C.byref(state)))
            self.original_state = DCB.from_buffer_copy(state)
            self.original_timeouts = Timeouts()
            self._check(self.api.GetCommTimeouts(self.handle, C.byref(self.original_timeouts)))
            state.baud, state.bits, state.parity, state.stop = baud, 8, 0, 0
            # Binary mode, no hardware or software flow control.
            state.flags = 1
            self._check(self.api.SetCommState(self.handle, C.byref(state)))
            limits = Timeouts(0xffffffff, 0, 100, 0, 2000)
            self._check(self.api.SetCommTimeouts(self.handle, C.byref(limits)))
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _check(ok):
        if not ok:
            raise C.WinError(C.get_last_error())

    def write(self, data):
        data = bytes(data)
        buf, count = C.create_string_buffer(data), W.DWORD()
        self._check(self.api.WriteFile(self.handle, buf, len(data), C.byref(count), None))
        if count.value != len(data):
            raise RuntimeError("Serial write timed out")
        return count.value

    def read(self, size):
        if not 1 <= size <= 65535:
            raise ValueError("Serial read size must be 1..65535")
        buf, count = C.create_string_buffer(size), W.DWORD()
        self._check(self.api.ReadFile(self.handle, buf, size, C.byref(count), None))
        return buf.raw[:count.value]

    def close(self):
        if self.handle is not None:
            if self.original_state is not None:
                self.api.SetCommState(self.handle, C.byref(self.original_state))
            if self.original_timeouts is not None:
                self.api.SetCommTimeouts(self.handle, C.byref(self.original_timeouts))
            self.api.CloseHandle(self.handle)
            self.handle = None
