"""Test-only server for SPI command encoding and chip-select sequencing."""
from stlink_v3set import native
from stlink_v3set import service


class SimulatedSpiBridge(native.Bridge):
    def __init__(self, driver=None):
        self.configured = False
        self.selected = False
        self.last_count = 0

    def open(self):
        pass

    def close(self):
        self.configured = self.selected = False

    def clock(self, interface):
        if interface != 2:
            raise RuntimeError("Simulator supports SPI only")
        return 48000, 0

    def status(self, opcode, args=b"", size=2):
        if opcode == 0x20:
            if len(args) != 8 or args[1] not in (9, 11, 13, 15) or args[4] > 7:
                raise RuntimeError("Invalid SPI initialization")
            self.configured = True
        elif opcode == 0x23:
            if not self.configured or args not in (b"\x00", b"\x01"):
                raise RuntimeError("Invalid SPI chip select")
            if args == b"\x00" and self.selected:
                raise RuntimeError("SPI chip select was not released")
            self.selected = args == b"\x00"
        elif opcode == 0x01 and args == b"\x02":
            self.configured = self.selected = False
        else:
            raise RuntimeError("Unsupported simulated SPI command")
        return b"\x80\x00"

    def request(self, opcode, args=b"", read=0, write=None):
        if not self.configured or not self.selected:
            raise RuntimeError("SPI transfer without chip select")
        if opcode == 0x21:
            count = int.from_bytes(args[:2], "little")
            data = args[2:] + (write or b"")
            if len(data) != count:
                raise RuntimeError("Invalid SPI write encoding")
            if data == bytes.fromhex("DEADFA11"):
                raise RuntimeError("Injected SPI write failure")
            self.last_count = count
            return b""
        if opcode == 0x22:
            count = int.from_bytes(args, "little")
            if count != read:
                raise RuntimeError("Invalid SPI read encoding")
            self.last_count = count
            return bytes(i & 255 for i in range(count))
        raise RuntimeError("Unsupported simulated SPI request")

    def transfer_count(self):
        return self.last_count, 0


if __name__ == "__main__":
    service.Bridge = SimulatedSpiBridge
    from stlink_v3set import server
    server.main()
