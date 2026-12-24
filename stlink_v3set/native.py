"""Windows ST-Link bridge transport. Uses the installed ST USB driver DLL."""
import ctypes as C
import ctypes.util
import os
import threading
import time


class BridgeError(RuntimeError):
    pass


class Request(C.Structure):
    _pack_ = 1
    _fields_ = [
        ("length", C.c_uint8), ("command", C.c_uint8 * 16),
        ("direction", C.c_uint8), ("buffer", C.c_void_p),
        ("size", C.c_uint32), ("sense_length", C.c_uint8),
        ("sense", C.c_uint8 * 16),
    ]


class DeviceInfo(C.Structure):
    _pack_ = 1
    _fields_ = [
        ("cookie", C.c_uint32), ("identity", C.c_char * 32),
        ("vid", C.c_uint16), ("pid", C.c_uint16), ("used", C.c_uint8),
    ]


class GpioReader:
    """Reuse the USB request and buffer for a fixed GPIO mask."""
    def __init__(self, bridge, mask):
        if not 1 <= mask <= 15 or not bridge.handle.value:
            raise ValueError("An open bridge and GPIO mask 1..15 are required")
        self.bridge, self.mask = bridge, mask
        self.buffer = (C.c_uint8 * 8)()
        self.request = Request()
        self.request.length = 16
        self.request.command[0:3] = (0xFC, 0x62, mask)
        self.request.direction = 1
        self.request.buffer = C.cast(self.buffer, C.c_void_p)
        self.request.size = 8
        self.request.sense_length = 14
        self.pointer = C.byref(self.request)

    def __call__(self):
        with self.bridge.io_lock:
            check(self.bridge.lib.STLink_SendCommand(self.bridge.handle, self.pointer, 5000),
                  "USB command")
            data = self.buffer
            if data[0] != 0x80 or data[1] != 0 or data[2] & self.mask:
                raise BridgeError("GPIO read rejected")
            return data[3] & self.mask


def load_driver(path=None):
    name = path or os.environ.get("STLINK_USB_DRIVER") or ctypes.util.find_library("STLinkUSBDriver")
    if not name:
        name = "STLinkUSBDriver.dll"
    if os.name != "nt":
        raise BridgeError("This transport currently supports Windows only")
    try:
        # Keep the search-directory handle alive for dependent DLLs.
        directory = os.add_dll_directory(os.path.dirname(os.path.abspath(name))) if os.path.isfile(name) else None
        lib = C.CDLL(name)
        lib._directory = directory
    except OSError as exc:
        raise BridgeError("Set STLINK_USB_DRIVER to the installed STLinkUSBDriver.dll") from exc
    signatures = {
        "STLink_Reenumerate": [C.c_int, C.c_uint8],
        "STLink_GetNbDevices": [C.c_int],
        "STLink_GetDeviceInfo2": [C.c_int, C.c_uint8, C.POINTER(DeviceInfo), C.c_uint32],
        "STLink_OpenDevice": [C.c_int, C.c_uint8, C.c_uint8, C.POINTER(C.c_void_p)],
        "STLink_CloseDevice": [C.c_void_p],
        "STLink_SendCommand": [C.c_void_p, C.POINTER(Request), C.c_uint32],
    }
    for symbol, args in signatures.items():
        fn = getattr(lib, symbol)
        fn.argtypes, fn.restype = args, C.c_uint32
    return lib


def check(status, operation):
    if status != 1:
        raise BridgeError(f"{operation}: driver status 0x{status:08X}")


class Bridge:
    INTERFACE = 3

    def __init__(self, driver=None):
        self.lib = load_driver(driver)
        self.handle = C.c_void_p()
        self.gpio_configs = {}
        self.io_lock = threading.RLock()

    def devices(self):
        check(self.lib.STLink_Reenumerate(self.INTERFACE, 1), "enumerate")
        count = self.lib.STLink_GetNbDevices(self.INTERFACE)
        result = []
        for index in range(count):
            info = DeviceInfo()
            check(self.lib.STLink_GetDeviceInfo2(self.INTERFACE, index, C.byref(info), C.sizeof(info)), "device info")
            result.append({"index": index, "identity": info.identity.decode("ascii", "replace"),
                           "vid": info.vid, "pid": info.pid, "used": bool(info.used)})
        return result

    def open(self, index=None):
        if self.handle.value:
            return
        devices = self.devices()
        if index is None:
            if len(devices) != 1:
                raise BridgeError("Select a device index when exactly one bridge is not present")
            index = devices[0]["index"]
        if index not in [d["index"] for d in devices]:
            raise BridgeError("Device index not found")
        check(self.lib.STLink_OpenDevice(self.INTERFACE, index, 1, C.byref(self.handle)), "open")

    def close(self):
        if self.handle.value:
            handle, self.handle = self.handle, C.c_void_p()
            check(self.lib.STLink_CloseDevice(handle), "close")

    def request(self, opcode, args=b"", read=0, write=None):
        with self.io_lock:
            return self._request(opcode, args, read, write)

    def _request(self, opcode, args=b"", read=0, write=None):
        if not self.handle.value:
            raise BridgeError("Bridge is not open")
        if len(args) > 14 or read < 0 or (read and write is not None):
            raise ValueError("Invalid request")
        req = Request()
        req.length = 16
        req.command[0], req.command[1] = 0xFC, opcode
        for i, byte in enumerate(args, 2):
            req.command[i] = byte
        req.direction = 0 if write is not None else 1
        req.sense_length = 14
        size = len(write) if write is not None else read
        buf = (C.c_uint8 * size).from_buffer_copy(write) if write else (C.c_uint8 * size)()
        req.buffer = C.cast(buf, C.c_void_p) if size else None
        req.size = size
        check(self.lib.STLink_SendCommand(self.handle, C.byref(req), 5000), "USB command")
        return bytes(buf) if read else b""

    def status(self, opcode, args=b"", size=2):
        data = self.request(opcode, args, read=size)
        status = int.from_bytes(data[:2], "little")
        if status != 0x80:
            raise BridgeError(f"Bridge command 0x{opcode:02X}: status 0x{status:04X}")
        return data

    def clock(self, interface):
        data = self.status(3, bytes([interface]), 12)
        return int.from_bytes(data[4:8], "little"), int.from_bytes(data[8:12], "little")

    def close_interface(self, interface):
        self.status(1, bytes([interface]))
        if interface == 6:
            self.gpio_configs.clear()

    def transfer_count(self):
        deadline = time.monotonic() + 5
        while True:
            data = self.request(2, read=8)
            status = int.from_bytes(data[:2], "little")
            count = int.from_bytes(data[2:4], "little")
            error = int.from_bytes(data[4:8], "little")
            if status == 0x80:
                return count, error
            if status != 0x0D or time.monotonic() >= deadline:
                raise BridgeError(f"Bridge transfer status 0x{status:04X}, "
                                  f"count {count}, error 0x{error:08X}")
            time.sleep(0.01)

    def spi_init(self, mode=0, prescaler=7):
        if mode not in range(4) or prescaler not in range(8):
            raise ValueError("SPI mode must be 0..3 and prescaler 0..7")
        # Master, two lines, 8 bits, MSB first, software NSS.
        try:
            self.status(0x20, bytes([0, 9 | ((mode & 1) << 1) | ((mode & 2) << 1),
                                     1, 0, prescaler, 0, 0, 0]))
            self.spi_cs(True)
        except RuntimeError:
            try:
                self.close_interface(2)
            except RuntimeError:
                pass
            raise

    def spi_cs(self, high):
        self.status(0x23, bytes([int(bool(high))]))

    def spi_write(self, data):
        data = bytes(data)
        if not 1 <= len(data) <= 65535:
            raise ValueError("SPI write length must be 1..65535")
        n = len(data).to_bytes(2, "little")
        if len(data) > 8:
            self.request(0x21, n + data[:8], write=data[8:])
        else:
            self.request(0x21, n + data)
        count, error = self.transfer_count()
        if error or count != len(data):
            raise BridgeError(f"SPI write: {count} bytes, error 0x{error:08X}")

    def spi_read(self, count):
        if not 1 <= count <= 65535:
            raise ValueError("SPI read length must be 1..65535")
        data = self.request(0x22, count.to_bytes(2, "little"), read=count)
        actual, error = self.transfer_count()
        if error or actual != count:
            raise BridgeError(f"SPI read: {actual} bytes, error 0x{error:08X}")
        return data

    def gpio_init(self, pin, output=False, pull=0, open_drain=False):
        if pin not in range(4) or pull not in range(3):
            raise ValueError("GPIO pin must be 0..3 and pull 0..2")
        config = int(bool(output)) | (pull << 4) | (int(bool(open_drain)) << 6)
        # On the tested V3SET, initializing GPIO 1..3 with a mask lacking
        # GPIO 0 returned success without reliably enabling the outputs.
        # Include GPIO 0 with its explicitly configured state.
        if pin and 0 not in self.gpio_configs:
            raise BridgeError("Configure GPIO 0 first so its state can be preserved")
        mask = (1 << pin) | (1 if pin else 0)
        configs = [0] * 4
        if pin:
            configs[0] = self.gpio_configs[0]
        configs[pin] = config
        self.status(0x60, bytes([mask] + configs))
        self.gpio_configs[pin] = config

    def gpio_write(self, pin, value):
        if pin not in range(4) or value not in (0, 1):
            raise ValueError("Invalid GPIO pin or value")
        data = self.status(0x61, bytes([1 << pin, value << pin]), 8)
        if data[2] & (1 << pin):
            raise BridgeError("GPIO write rejected")

    def gpio_read(self, pin):
        if pin not in range(4):
            raise ValueError("GPIO pin must be 0..3")
        return (self.gpio_read_mask(1 << pin) >> pin) & 1

    def gpio_read_mask(self, mask):
        if not 1 <= mask <= 15:
            raise ValueError("GPIO mask must be 1..15")
        data = self.status(0x62, bytes([mask]), 8)
        if data[2] & mask:
            raise BridgeError("GPIO read rejected")
        return data[3] & mask

    def gpio_reader(self, mask):
        return GpioReader(self, mask)

    def i2c_init(self, timing):
        if not 0 <= timing <= 0xffffffff:
            raise ValueError("Invalid I2C timing register")
        # Seven-bit addressing, analog filter enabled, digital filter disabled.
        self.status(0x30, timing.to_bytes(4, "little") + bytes([0, 0, 0, 0x80]))

    def i2c_write(self, address, data):
        data = bytes(data)
        if not 0x08 <= address <= 0x77 or not 1 <= len(data) <= 65535:
            raise ValueError("Invalid I2C address or length")
        args = len(data).to_bytes(2, "little") + address.to_bytes(2, "little") + bytes([0, 0])
        if len(data) > 4:
            self.request(0x31, args + data[:4], write=data[4:])
        else:
            self.request(0x31, args + data)
        count, error = self.transfer_count()
        if error or count != len(data):
            raise BridgeError(f"I2C write: {count} bytes, error 0x{error:08X}")

    def i2c_read(self, address, count):
        if not 0x08 <= address <= 0x77 or not 1 <= count <= 65535:
            raise ValueError("Invalid I2C address or length")
        args = count.to_bytes(2, "little") + address.to_bytes(2, "little") + bytes([0])
        data = self.request(0x32, args, read=count)
        actual, error = self.transfer_count()
        if error or actual != count:
            raise BridgeError(f"I2C read: {actual} bytes, error 0x{error:08X}")
        return data

    def can_init(self, bitrate=500000, mode=2):
        if mode not in range(4) or bitrate <= 0:
            raise ValueError("CAN mode must be 0..3 and bitrate positive")
        clock, _ = self.clock(4)
        divisor, remainder = divmod(clock * 1000, bitrate * 16)
        if remainder or not 1 <= divisor <= 1024:
            raise ValueError("Bitrate cannot be represented with the current 16-TQ timing")
        # 1 sync + 6 propagation + 7 phase 1 + 2 phase 2 = 16 TQ.
        # Accept all identifiers into FIFO 0 using a 32-bit mask.
        try:
            self.status(0x40, bytes([mode, (6 - 1) << 3 | (7 - 1),
                                     (2 - 1), 0, divisor & 255, divisor >> 8, 0]))
            self.status(0x43, bytes([6]) + bytes(9))
            reply = self.status(0x44, bytes([1]), 4)
            if reply[2] != 1:
                raise BridgeError("Unsupported CAN message format")
        except RuntimeError:
            # A rejected initialization can leave partial state in the probe.
            # Preserve the original error if cleanup also fails.
            try:
                self.close_interface(4)
            except RuntimeError:
                pass
            raise

    def can_write(self, identifier, data, extended=False):
        data = bytes(data)
        if not 0 <= identifier <= (0x1fffffff if extended else 0x7ff) or len(data) > 8:
            raise ValueError("Invalid classic CAN frame")
        args = identifier.to_bytes(4, "little") + bytes([int(bool(extended)), len(data)])
        if len(data) > 4:
            self.request(0x41, args + data[:4], write=data[4:])
        else:
            self.request(0x41, args + data)
        _, error = self.transfer_count()
        if error:
            raise BridgeError(f"CAN write: error 0x{error:08X}")

    def can_read(self):
        info = self.status(0x46, size=8)
        if info[4] != 1:
            raise BridgeError("Unsupported CAN message format")
        if not int.from_bytes(info[2:4], "little"):
            return None
        frame = self.request(0x47, bytes([1, 0]), read=16)
        flags, length = frame[4], frame[5]
        if length > 8:
            raise BridgeError("Invalid classic CAN frame length")
        return {"id": int.from_bytes(frame[:4], "little"),
                "extended": bool(flags & 1), "remote": bool(flags & 2),
                "overrun": (flags >> 3) & 3,
                "data": "" if flags & 2 else frame[8:8 + length].hex().upper()}
