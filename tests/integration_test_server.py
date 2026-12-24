"""Test-only multi-interface bridge and serial port. Never opens hardware."""
from collections import deque
import time

from stlink_v3set import service
from tests.spi_test_server import SimulatedSpiBridge


class SimulatedBridge(SimulatedSpiBridge):
    def __init__(self, driver=None):
        super().__init__(driver)
        self.active = set()
        self.gpio_configs = {}
        self.pins = {}
        self.frames = deque()

    def clock(self, interface):
        if interface == 2:
            return super().clock(interface)
        return {3: (192000, 0), 4: (48000, 0)}[interface]

    def status(self, opcode, args=b"", size=2):
        if opcode == 0x20:
            result = super().status(opcode, args, size)
            self.active.add(2)
            return result
        if opcode == 0x45:
            self.frames.clear()
            return b"\x80\x00"
        if opcode == 0x01:
            interface = args[0]
            self.active.discard(interface)
            if interface != 2:
                return b"\x80\x00"
        return super().status(opcode, args, size)

    def close(self):
        if self.active:
            raise RuntimeError("Interfaces still active at simulated close")
        super().close()

    def i2c_init(self, timing):
        self.active.add(3)

    def i2c_write(self, address, data):
        if 3 not in self.active or address != 0x3C:
            raise RuntimeError("Invalid simulated I2C write")
        if data == bytes.fromhex("DEADFA11"):
            raise RuntimeError("Injected I2C failure")

    def i2c_read(self, address, count):
        if 3 not in self.active or address != 0x3C:
            raise RuntimeError("Invalid simulated I2C read")
        return bytes([0xC3]) * count

    def gpio_init(self, pin, output=False, pull=0, open_drain=False):
        self.active.add(6)
        self.pins[pin] = (output, self.pins.get(pin, (False, 0))[1])

    def gpio_write(self, pin, value):
        if not self.pins.get(pin, (False, 0))[0]:
            raise RuntimeError("Simulated GPIO is not an output")
        self.pins[pin] = (True, value)

    def gpio_read(self, pin):
        if pin == 1 and self.pins.get(0, (False, 0))[0]:
            return self.pins[0][1]  # Simulated GPIO0-to-GPIO1 jumper.
        return self.pins.get(pin, (False, 0))[1]

    def gpio_read_mask(self, mask):
        return sum(self.gpio_read(pin) << pin for pin in range(4) if mask & (1 << pin))

    def gpio_reader(self, mask):
        def read():
            time.sleep(0.0001)
            return self.gpio_read_mask(mask)
        return read

    def can_init(self, bitrate, mode):
        self.active.add(4)
        self.can_mode = mode
        self.frames.clear()

    def can_write(self, identifier, data, extended=False):
        if 4 not in self.active or self.can_mode not in (1, 3):
            raise RuntimeError("Simulated CAN is not in loopback")
        self.frames.append({"id": identifier, "data": data.hex().upper(),
                            "extended": extended, "remote": False, "overrun": 0})

    def can_read(self):
        return self.frames.popleft() if self.frames else None


class SimulatedSerial:
    def __init__(self, port, baud=115200):
        if port != "SIMULATED":
            raise ValueError("Only the simulated port is available")
        self.data = bytearray()

    def write(self, data):
        self.data.extend(data)
        return len(data)

    def read(self, count):
        data = bytes(self.data[:count])
        del self.data[:count]
        return data

    def close(self):
        self.data.clear()


if __name__ == "__main__":
    service.Bridge = SimulatedBridge
    service.Serial = SimulatedSerial
    from stlink_v3set import server
    server.main()
