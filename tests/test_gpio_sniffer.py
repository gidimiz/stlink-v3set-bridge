import time
import unittest

from stlink_v3set.gpio_sniffer import decode
from stlink_v3set.server import scpi_execute, validate
from stlink_v3set.service import Service


def spi_samples(mode):
    samples = []
    cpol = mode >> 1

    def add(clock, out=0, inp=0, cs=0):
        samples.append((len(samples) * 10000, clock | out << 1 | inp << 2 | cs << 3))

    add(cpol, cs=1)
    add(cpol)
    for bit in range(7, -1, -1):
        mosi, miso = (0xA5 >> bit) & 1, (0x3C >> bit) & 1
        add(cpol, mosi, miso)
        add(1 - cpol, mosi, miso)
        add(cpol, mosi, miso)
    add(cpol, cs=1)
    return samples


class SnifferTests(unittest.TestCase):
    def test_spi_modes_and_optional_miso(self):
        for mode in range(4):
            result = decode("spi", spi_samples(mode), mode=mode)
            self.assertEqual(result["events"][0]["words"], [{"mosi": "A5", "miso": "3C"}])
            result = decode("spi", spi_samples(mode), mode=mode, capture_miso=False)
            self.assertIsNone(result["events"][0]["words"][0]["miso"])

    def test_i2c_address_and_ack(self):
        levels = [3, 1, 0]
        for bit in range(7, -1, -1):
            sda = ((0x78 >> bit) & 1) << 1
            levels.extend([sda, sda | 1, sda])
        levels.extend([0, 1, 0, 1, 3])
        samples = [(i * 10000, value) for i, value in enumerate(levels)]
        events = decode("i2c", samples)["events"]
        self.assertEqual(events[0]["kind"], "start")
        self.assertEqual(events[1]["value_hex"], "78")
        self.assertTrue(events[1]["ack"])
        self.assertEqual(events[-1]["kind"], "stop")

    def test_uart_8n1(self):
        period = 1000000
        levels = [1] + [0] + [(0xA5 >> bit) & 1 for bit in range(8)] + [1, 1]
        samples = [(i * 10000, levels[i // 100]) for i in range(len(levels) * 100)]
        event = decode("uart", samples, rate=1000)["events"][0]
        self.assertEqual(event["value_hex"], "A5")
        self.assertFalse(event["framing_error"])
        self.assertFalse(event["uncertain"])

    def test_pwm_and_pulse(self):
        samples = [(i * 1000, x) for i, x in enumerate([0, 1, 1, 0, 0, 1, 1, 0])]
        event = decode("pwm", samples)["events"][0]
        self.assertEqual(event["period_ns"], 4000)
        self.assertEqual(event["high_ns"], 2000)
        self.assertEqual(event["duty"], 0.5)
        self.assertTrue(decode("pulse", samples)["events"])

    def test_background_capture_and_input_guard(self):
        class FakeBridge:
            def gpio_read_mask(self, mask):
                return 0
            def close(self):
                pass
        service = Service()
        service.bridge = FakeBridge()
        with self.assertRaises(ValueError):
            service.call("gpio_sniff", {"protocol": "uart", "rate": 300})
        service.gpio_configured.add(0)
        service.gpio_outputs.add(0)
        with self.assertRaises(ValueError):
            service.call("gpio_sniff", {"protocol": "uart", "rate": 300})
        service.gpio_outputs.clear()
        service.call("gpio_capture_start", {"protocol": "pulse", "duration_ms": 30})
        time.sleep(0.04)
        result = service.call("gpio_capture_stop", {})
        self.assertGreater(result["sample_count"], 1)
        self.assertEqual(result["mask"], 1)
        service.close()

    def test_scpi_and_validation(self):
        class Recorder:
            def call(self, name, args):
                return name, args
        query, (name, args) = scpi_execute("GPIO:SNIFF? spi,1000,0,3,20,4096,0", Recorder())
        self.assertTrue(query)
        self.assertEqual(name, "gpio_sniff")
        self.assertFalse(args["miso"])
        validate(name, args)
        query, (name, args) = scpi_execute("GPIO:CAPT:STOP?", Recorder())
        self.assertTrue(query)
        self.assertEqual(name, "gpio_capture_stop")


if __name__ == "__main__":
    unittest.main()
