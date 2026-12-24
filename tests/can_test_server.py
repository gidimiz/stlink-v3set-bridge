"""Test-only server. Simulates CAN commands without opening USB hardware."""
from collections import deque

from stlink_v3set import native
from stlink_v3set import service


class SimulatedCanBridge(native.Bridge):
    def __init__(self, driver=None):
        self.frames = deque()
        self.mode = None
        self.last_count = 0

    def open(self):
        pass

    def close(self):
        self.frames.clear()

    def clock(self, interface):
        if interface != 4:
            raise RuntimeError("Simulator supports CAN only")
        return 96000, 0

    def status(self, opcode, args=b"", size=2):
        if opcode == 0x40:
            self.mode = args[0]
            self.frames.clear()
        elif opcode == 0x44:
            return bytes([0x80, 0, 1, 0])
        elif opcode == 0x46:
            return bytes([0x80, 0]) + len(self.frames).to_bytes(2, "little") + bytes([1, 0, 0, 0])
        elif opcode == 0x01:
            self.mode = None
            self.frames.clear()
        elif opcode not in (0x43, 0x45):
            raise RuntimeError("Unsupported simulated command")
        return bytes([0x80, 0])

    def request(self, opcode, args=b"", read=0, write=None):
        if opcode == 0x41:
            identifier = int.from_bytes(args[:4], "little")
            flags, length = args[4:6]
            data = (args[6:] + (write or b""))[:length]
            if len(data) != length or self.mode not in (0, 1, 3):
                raise RuntimeError("Invalid simulated CAN write")
            if self.mode in (1, 3):
                self.frames.append(identifier.to_bytes(4, "little") + bytes([flags, length, 0, 0])
                                   + data.ljust(8, b"\0"))
            self.last_count = length
            return b""
        if opcode == 2:
            return bytes([0x80, 0]) + self.last_count.to_bytes(2, "little") + bytes(4)
        if opcode == 0x47 and self.frames:
            return self.frames.popleft()
        raise RuntimeError("Unsupported simulated request")


if __name__ == "__main__":
    service.Bridge = SimulatedCanBridge
    from stlink_v3set import server
    server.main()
