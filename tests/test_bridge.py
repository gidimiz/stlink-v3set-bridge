import ctypes
import json
import unittest

from stlink_v3set.native import Bridge, BridgeError, Request, DeviceInfo
from stlink_v3set.server import mcp_message, scpi_execute, validate
from stlink_v3set.service import Service, unhex


class FakeBridge:
    def __init__(self):
        self.events = []
        self.fail_read = False

    def spi_cs(self, high):
        self.events.append(("cs", high))

    def spi_write(self, data):
        self.events.append(("write", data))

    def spi_read(self, count):
        self.events.append(("read", count))
        if self.fail_read:
            raise RuntimeError("read failed")
        return bytes([0x55]) * count


class BridgeTests(unittest.TestCase):
    def test_transfer_status_busy_then_complete(self):
        bridge = Bridge.__new__(Bridge)
        replies = iter([bytes.fromhex("0D00000000000000"),
                        bytes.fromhex("8000020000000000")])
        bridge.request = lambda opcode, read=0: next(replies)
        self.assertEqual(bridge.transfer_count(), (2, 0))

    def test_transfer_timeout_reports_status(self):
        bridge = Bridge.__new__(Bridge)
        bridge.request = lambda opcode, read=0: bytes.fromhex("0A00000000000000")
        with self.assertRaisesRegex(BridgeError, "status 0x000A, count 0"):
            bridge.transfer_count()

    def test_can_initialization_failure_attempts_cleanup(self):
        bridge = Bridge.__new__(Bridge)
        bridge.clock = lambda _: (48000, 0)
        events = []

        def status(opcode, args=b"", size=2):
            events.append((opcode, args))
            if opcode == 0x40:
                raise BridgeError("CAN initialization failed")

        bridge.status = status
        with self.assertRaisesRegex(BridgeError, "CAN initialization failed"):
            bridge.can_init(500000, 3)
        self.assertEqual(events[0], (0x40, bytes([3, 46, 1, 0, 6, 0, 0])))
        self.assertEqual(events[1], (1, bytes([4])))

    def test_gpio_initialization_preserves_explicit_gpio0(self):
        bridge = Bridge.__new__(Bridge)
        bridge.gpio_configs = {}
        calls = []
        bridge.status = lambda opcode, args=b"", size=2: calls.append((opcode, args))
        with self.assertRaises(BridgeError):
            bridge.gpio_init(2, True)
        self.assertEqual(calls, [])
        bridge.gpio_init(0, True, pull=1)
        bridge.gpio_init(2, True)
        self.assertEqual(calls, [(0x60, bytes([1, 0x11, 0, 0, 0])),
                                 (0x60, bytes([5, 0x11, 0, 1, 0]))])
        bridge.gpio_init(0)
        bridge.gpio_init(3, True)
        self.assertEqual(calls[-1], (0x60, bytes([9, 0, 0, 0, 1])))

    def test_spi_mode_encoding(self):
        for mode, expected in enumerate((9, 11, 13, 15)):
            bridge = Bridge.__new__(Bridge)
            calls = []
            bridge.status = lambda opcode, args=b"", size=2: calls.append((opcode, args))
            bridge.spi_init(mode, 7)
            self.assertEqual(calls[0], (0x20, bytes([0, expected, 1, 0, 7, 0, 0, 0])))
            self.assertEqual(calls[1], (0x23, bytes([1])))

    def test_spi_initialization_failure_attempts_cleanup(self):
        bridge = Bridge.__new__(Bridge)
        calls = []

        def status(opcode, args=b"", size=2):
            calls.append((opcode, args))
            if opcode == 0x20:
                raise BridgeError("SPI initialization failed")
            raise BridgeError("cleanup failed")

        bridge.status = status
        with self.assertRaisesRegex(BridgeError, "SPI initialization failed"):
            bridge.spi_init()
        self.assertEqual(calls[-1], (0x01, bytes([2])))

    def test_packed_driver_layout(self):
        self.assertEqual(ctypes.sizeof(Request), 39 + ctypes.sizeof(ctypes.c_void_p))
        self.assertEqual(Request.buffer.offset, 18)
        self.assertEqual(ctypes.sizeof(DeviceInfo), 41)

    def test_hex_validation(self):
        self.assertEqual(unhex("A5 5A"), b"\xa5\x5a")
        with self.assertRaises(ValueError):
            unhex("xyz")

    def test_spi_transaction_releases_cs(self):
        service = Service()
        fake = FakeBridge()
        service.bridge = fake
        service.active.add(2)
        result = service.call("spi_transaction", {"data": "A55A", "read": 2})
        self.assertEqual(result["data"], "5555")
        self.assertEqual(fake.events, [("cs", False), ("write", b"\xa5\x5a"),
                                       ("read", 2), ("cs", True)])

    def test_spi_error_releases_cs(self):
        service = Service()
        fake = FakeBridge()
        fake.fail_read = True
        service.bridge = fake
        service.active.add(2)
        with self.assertRaises(RuntimeError):
            service.call("spi_read", {"count": 1})
        self.assertEqual(fake.events[-1], ("cs", True))

    def test_close_attempts_all_cleanup_after_failures(self):
        events = []

        class FailingSerial:
            def close(self):
                events.append("uart")
                raise OSError("serial close")

        class FailingBridge:
            def spi_cs(self, high):
                events.append(("cs", high))
                raise BridgeError("chip select")

            def status(self, opcode):
                events.append(("status", opcode))
                raise BridgeError("CAN stop")

            def gpio_init(self, pin):
                events.append(("gpio", pin))
                if pin == 0:
                    raise BridgeError("GPIO reset")

            def close_interface(self, interface):
                events.append(("interface", interface))
                if interface == 3:
                    raise BridgeError("interface close")

            def close(self):
                events.append("bridge")

        service = Service()
        service.uart = FailingSerial()
        service.bridge = FailingBridge()
        service.active.update((2, 3, 4, 6))
        service.gpio_outputs.update((0, 1))
        with self.assertRaisesRegex(BridgeError, "serial close.*chip select.*CAN stop.*GPIO reset"):
            service.close()
        self.assertEqual(events, ["uart", ("cs", True), ("interface", 2), ("interface", 3),
                                  ("status", 0x45), ("interface", 4), ("gpio", 0),
                                  ("gpio", 1), ("interface", 6), "bridge"])
        self.assertIsNone(service.bridge)
        self.assertIsNone(service.uart)
        self.assertFalse(service.active)
        self.assertEqual(service.close(), "OK")

    def test_can_failure_invalidates_shared_session(self):
        events = []

        class FailingBridge:
            def can_init(self, bitrate, mode):
                raise BridgeError("CAN initialization failed")

            def spi_cs(self, high):
                events.append(("cs", high))
                raise BridgeError("SPI no longer initialized")

            def close_interface(self, interface):
                events.append(("interface", interface))

            def close(self):
                events.append("bridge")

        service = Service()
        service.bridge = FailingBridge()
        service.active.add(2)
        with self.assertRaisesRegex(BridgeError, "CAN initialization failed.*SPI no longer initialized"):
            service.call("can_configure", {"bitrate": 500000, "mode": "silent"})
        self.assertEqual(events, [("cs", True), ("interface", 2), "bridge"])
        self.assertIsNone(service.bridge)
        self.assertFalse(service.active)

    def test_scpi_identity_and_invalid_command(self):
        query, value = scpi_execute("*IDN?", Service())
        self.assertTrue(query)
        self.assertIn("v3set-bridge", value)
        with self.assertRaises(ValueError):
            scpi_execute("GPIO:WRITE 9,1", Service())

    def test_mcp_handshake_and_tools(self):
        service = Service()
        request = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": "2025-06-18"}}
        response = mcp_message(request, service)
        self.assertEqual(response["result"]["protocolVersion"], "2025-06-18")
        response = mcp_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, service)
        self.assertIn("spi_configure", [x["name"] for x in response["result"]["tools"]])
        self.assertIsNone(mcp_message({"jsonrpc": "2.0", "method": "notifications/initialized"}, service))

    def test_mcp_rejects_invalid_arguments(self):
        with self.assertRaises(ValueError):
            validate("gpio_write", {"pin": 0, "value": True})
        response = mcp_message({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                                "params": {"name": "spi_read", "arguments": {"count": -1}}}, Service())
        self.assertTrue(response["result"]["isError"])


if __name__ == "__main__":
    unittest.main()
