"""Shared operations for the MCP and SCPI transports."""
import time
import threading

from .native import Bridge, BridgeError
from .serial_win import Serial


def unhex(value):
    if not isinstance(value, str):
        raise ValueError("Data must be a hexadecimal string")
    return bytes.fromhex(value)


class Service:
    def __init__(self, driver=None, uart_port=None):
        self.driver = driver
        self.uart_port = uart_port
        self.bridge = None
        self.uart = None
        self.active = set()
        self.gpio_outputs = set()
        self.gpio_configured = set()
        self.can_mode = None
        self.capture_thread = None
        self.capture_cancel = threading.Event()
        self.capture_result = self.capture_error = None

    def device(self):
        if self.bridge is None:
            b = Bridge(self.driver)
            b.open()
            self.bridge = b
        return self.bridge

    def close(self):
        errors = []
        if self.capture_thread:
            self.capture_cancel.set()
            self.capture_thread.join()
            self.capture_thread = None
            self.capture_result = self.capture_error = None
            self.capture_cancel.clear()

        def attempt(operation, *args):
            try:
                operation(*args)
            except (RuntimeError, OSError, ValueError) as exc:
                errors.append(str(exc))

        uart, self.uart = self.uart, None
        b, self.bridge = self.bridge, None
        active, self.active = self.active, set()
        outputs, self.gpio_outputs = self.gpio_outputs, set()
        self.gpio_configured.clear()
        self.can_mode = None
        if uart:
            attempt(uart.close)
        if b:
            for interface in sorted(active):
                if interface == 2:
                    attempt(b.spi_cs, True)
                if interface == 4:
                    attempt(b.status, 0x45)
                if interface == 6:
                    for pin in sorted(outputs):
                        attempt(b.gpio_init, pin)
                attempt(b.close_interface, interface)
            attempt(b.close)
        if errors:
            raise BridgeError("; ".join(errors))
        return "OK"

    def call(self, name, a):
        if name == "bridge_close":
            return self.close()
        if name == "gpio_capture_start":
            if self.capture_thread:
                raise ValueError("Collect the previous GPIO capture first")
            self.capture_cancel.clear()
            self.capture_result = self.capture_error = None

            def collect():
                try:
                    self.capture_result = self.call("gpio_sniff", a)
                except (RuntimeError, OSError, ValueError, KeyError) as exc:
                    self.capture_error = str(exc)

            self.capture_thread = threading.Thread(target=collect, daemon=True)
            self.capture_thread.start()
            return {"started": True}
        if name == "gpio_capture_stop":
            if not self.capture_thread:
                raise ValueError("No background GPIO capture")
            self.capture_cancel.set()
            self.capture_thread.join()
            self.capture_thread = None
            self.capture_cancel.clear()
            if self.capture_error:
                error, self.capture_error = self.capture_error, None
                raise RuntimeError(error)
            result, self.capture_result = self.capture_result, None
            return result
        if name == "gpio_sniff":
            from .gpio_sniffer import decode
            if self.capture_thread and threading.current_thread() != self.capture_thread:
                raise ValueError("Collect the background GPIO capture first")
            protocol = a["protocol"]
            masks = {"raw": 15, "spi": 15, "i2c": 3, "uart": 1, "pwm": 1, "pulse": 1}
            if protocol not in masks:
                raise ValueError("Unsupported GPIO capture protocol")
            miso = bool(a.get("miso", True))
            pin = int(a.get("pin", 0))
            if pin not in range(4):
                raise ValueError("GPIO pin must be 0..3")
            mask = (1 << pin if protocol in ("uart", "pwm", "pulse") else
                    11 if protocol == "spi" and not miso else masks[protocol])
            pins = {p for p in range(4) if mask & (1 << p)}
            if not pins <= self.gpio_configured or pins & self.gpio_outputs:
                raise ValueError("Configure all capture pins as inputs first")
            duration = int(a.get("duration_ms", 1000))
            max_samples = int(a.get("max_samples", 65536))
            limit = int(a.get("limit", 100))
            rate = int(a.get("rate", 0))
            mode = int(a.get("mode", 0))
            if not 1 <= duration <= 30000 or not 2 <= max_samples <= 65536 or not 1 <= limit <= 1000:
                raise ValueError("Invalid capture duration, sample limit or event limit")
            if mode not in range(4) or (protocol == "uart" and not 50 <= rate <= 1000000):
                raise ValueError("Invalid SPI mode or UART baud rate")
            b = self.device()
            reader = (b.gpio_reader(mask) if hasattr(b, "gpio_reader")
                      else lambda: b.gpio_read_mask(mask))
            samples = []
            start = time.perf_counter_ns()
            deadline = start + duration * 1000000
            background = threading.current_thread() == self.capture_thread
            while (len(samples) < max_samples and
                   (not samples or time.perf_counter_ns() < deadline) and
                   not (background and self.capture_cancel.is_set())):
                before = time.perf_counter_ns()
                value = reader()
                after = time.perf_counter_ns()
                samples.append(((before + after) // 2 - start, value))
                if background and len(samples) % 16 == 0:
                    time.sleep(0)
            if len(samples) < 2:
                raise RuntimeError("Capture produced fewer than two samples")
            decoded_samples = ([(t, (v >> pin) & 1) for t, v in samples]
                               if protocol in ("uart", "pwm", "pulse") else samples)
            result = decode(protocol, decoded_samples, rate=rate, mode=mode, limit=limit, capture_miso=miso)
            result.update(mask=mask, sample_count=len(samples),
                          duration_ns=samples[-1][0] - samples[0][0],
                          max_period_ns=max(y[0] - x[0] for x, y in zip(samples, samples[1:])),
                          sample_limit_reached=len(samples) == max_samples,
                          timing="host_read_midpoint")
            if protocol == "raw":
                result["samples"] = samples
            return result
        if name == "bridge_info":
            b = self.device()
            return {"spi_clock_khz": b.clock(2)[0], "i2c_clock_khz": b.clock(3)[0],
                    "can_clock_khz": b.clock(4)[0], "gpio_count": 4}
        if name == "spi_configure":
            hz, mode = int(a.get("hz", 1000000)), int(a.get("mode", 0))
            b = self.device()
            clock = b.clock(2)[0] * 1000
            choices = [(clock // (2 << i), i) for i in range(8)]
            valid = [(rate, i) for rate, i in choices if rate <= hz]
            if not valid or mode not in range(4):
                raise ValueError("Unsupported SPI rate or mode")
            rate, index = max(valid)
            b.spi_init(mode, index)
            self.active.add(2)
            return {"hz": rate, "mode": mode}
        if name in ("spi_write", "spi_read", "spi_transaction"):
            if 2 not in self.active:
                raise ValueError("Configure SPI first")
            data = unhex(a.get("data", ""))
            count = int(a.get("read", a.get("count", 0)))
            if not 0 <= count <= 65535 or len(data) > 65535 or not (data or count):
                raise ValueError("Invalid SPI transfer length")
            b = self.device()
            b.spi_cs(False)
            try:
                if data:
                    b.spi_write(data)
                result = b.spi_read(count) if count else b""
            finally:
                b.spi_cs(True)
            return {"written": len(data), "data": result.hex().upper()}
        if name == "i2c_configure":
            b = self.device()
            if "timing" in a:
                value = a["timing"]
                timing = int(value, 0) if isinstance(value, str) else int(value)
            else:
                if b.clock(3)[0] != 192000:
                    raise ValueError("Provide a timing register for this I2C clock")
                timing = 0xF0F33B3C
            b.i2c_init(timing)
            self.active.add(3)
            return {"timing": f"0x{timing:08X}", "validated_on_bus": False}
        if name in ("i2c_write", "i2c_read"):
            if 3 not in self.active:
                raise ValueError("Configure I2C first")
            addr = int(a["address"])
            if name == "i2c_write":
                data = unhex(a["data"])
                self.device().i2c_write(addr, data)
                return {"written": len(data)}
            return {"data": self.device().i2c_read(addr, int(a["count"])).hex().upper()}
        if name == "gpio_configure":
            if self.capture_thread and self.capture_thread.is_alive():
                raise ValueError("Stop GPIO capture before reconfiguring pins")
            pin = int(a["pin"])
            output = a.get("direction", "input")
            if output not in ("input", "output"):
                raise ValueError("Direction must be input or output")
            self.device().gpio_init(pin, output == "output", int(a.get("pull", 0)),
                                    bool(a.get("open_drain", False)))
            self.active.add(6)
            self.gpio_configured.add(pin)
            if output == "output":
                self.gpio_outputs.add(pin)
            else:
                self.gpio_outputs.discard(pin)
            return "OK"
        if name == "gpio_write":
            pin = int(a["pin"])
            if pin not in self.gpio_outputs:
                raise ValueError("Configure this GPIO as output first")
            self.device().gpio_write(pin, int(a["value"]))
            return "OK"
        if name == "gpio_pwm":
            pin = int(a["pin"])
            period = int(a.get("period_ms", 100))
            duty = int(a.get("duty_percent", 50))
            cycles = int(a.get("cycles", 10))
            high_ns = period * 1000000 * duty // 100
            low_ns = period * 1000000 - high_ns
            if (pin not in self.gpio_outputs or not 10 <= period <= 10000 or
                    not 1 <= duty <= 99 or min(high_ns, low_ns) < 2000000 or
                    not 1 <= cycles <= 1000 or period * cycles > 30000):
                raise ValueError("Configure an output and use 10..10000 ms periods, "
                                 "2 ms minimum phases and at most 30 seconds")
            b = self.device()
            edges = []

            def write_level(value):
                before = time.perf_counter_ns()
                b.gpio_write(pin, value)
                return (before + time.perf_counter_ns()) // 2

            def wait_until(deadline):
                remaining = deadline - time.perf_counter_ns()
                if remaining > 0:
                    time.sleep(remaining / 1e9)

            try:
                for _ in range(cycles):
                    rising = write_level(1)
                    wait_until(rising + high_ns)
                    falling = write_level(0)
                    edges.append((rising, falling))
                    wait_until(falling + low_ns)
            finally:
                b.gpio_write(pin, 0)
            return {"cycles": cycles, "requested_period_ms": period,
                    "requested_duty_percent": duty,
                    "estimated_high_ns": [fall - rise for rise, fall in edges],
                    "estimated_period_ns": [b[0] - a[0] for a, b in zip(edges, edges[1:])],
                    "timing": "host_write_midpoint", "final_level": 0}
        if name == "gpio_read":
            return {"value": self.device().gpio_read(int(a["pin"]))}
        if name == "gpio_sample":
            count, mask = int(a["count"]), int(a.get("mask", 15))
            if not 2 <= count <= 1024 or not 1 <= mask <= 15:
                raise ValueError("GPIO sample count must be 2..1024 and mask 1..15")
            pins = {pin for pin in range(4) if mask & (1 << pin)}
            if not pins <= self.gpio_configured:
                raise ValueError("Configure every sampled GPIO first")
            b = self.device()
            fast = bool(a.get("fast", True))
            reader = (b.gpio_reader(mask) if fast and hasattr(b, "gpio_reader")
                      else lambda: b.gpio_read_mask(mask))
            samples, longest = [], 0
            origin = None
            for _ in range(count):
                before = time.perf_counter_ns()
                value = reader()
                after = time.perf_counter_ns()
                midpoint = (before + after) // 2
                if origin is None:
                    origin = midpoint
                samples.append([midpoint - origin, value])
                longest = max(longest, after - before)
            periods = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
            duration = samples[-1][0]
            return {"mask": mask, "samples": samples, "duration_ns": duration,
                    "average_samples_per_second": (count - 1) * 1e9 / duration if duration else None,
                    "min_period_ns": min(periods), "max_period_ns": max(periods),
                    "max_read_ns": longest, "timing": "host_read_midpoint",
                    "reader": "cached" if fast and hasattr(b, "gpio_reader") else "standard"}
        if name == "uart_configure":
            port = a.get("port") or self.uart_port
            if not port:
                raise ValueError("Specify the ST-Link virtual COM port")
            if self.uart:
                self.uart.close()
                self.uart = None
            self.uart = Serial(port, int(a.get("baud", 115200)))
            return "OK"
        if name in ("uart_write", "uart_read"):
            if not self.uart:
                raise ValueError("Configure UART first")
            if name == "uart_write":
                return {"written": self.uart.write(unhex(a["data"]))}
            return {"data": self.uart.read(int(a["count"])).hex().upper()}
        if name == "uart_capture":
            if not self.uart:
                raise ValueError("Configure UART first")
            count, timeout = int(a["count"]), int(a.get("timeout_ms", 5000))
            if not 1 <= count <= 65535 or not 100 <= timeout <= 30000:
                raise ValueError("Invalid UART capture count or timeout")
            start = time.monotonic()
            data = bytearray()
            while len(data) < count and time.monotonic() - start < timeout / 1000:
                data.extend(self.uart.read(min(count - len(data), 4096)))
            return {"data": data.hex().upper(), "count": len(data),
                    "limit_reached": len(data) == count,
                    "elapsed_ms": round((time.monotonic() - start) * 1000)}
        if name == "can_configure":
            modes = {"normal": 0, "loopback": 1, "silent": 2, "silent_loopback": 3}
            mode_name = a.get("mode")
            if mode_name not in modes:
                raise ValueError("Specify an explicit CAN mode")
            mode = modes[mode_name]
            b = self.device()
            try:
                if 4 in self.active:
                    self.active.remove(4)
                    self.can_mode = None
                    try:
                        b.status(0x45)
                    finally:
                        b.close_interface(4)
                b.can_init(int(a.get("bitrate", 500000)), mode)
            except (RuntimeError, OSError) as exc:
                # A failed CAN initialization can invalidate other bridge
                # interfaces. Release the session and require reconfiguration.
                try:
                    self.close()
                except (RuntimeError, OSError) as cleanup:
                    raise BridgeError(f"{exc}; cleanup: {cleanup}") from exc
                raise
            self.active.add(4)
            self.can_mode = mode_name
            return "OK"
        if name in ("can_write", "can_read"):
            if 4 not in self.active:
                raise ValueError("Configure CAN first")
            if name == "can_write":
                if self.can_mode == "silent":
                    raise ValueError("CAN writes require normal or loopback mode")
                self.device().can_write(int(a["id"]), unhex(a["data"]), bool(a.get("extended", False)))
                return "OK"
            return self.device().can_read() or {"frame": None}
        if name == "can_capture":
            if 4 not in self.active or self.can_mode != "normal":
                raise ValueError("CAN capture requires normal mode with TX physically isolated")
            count, timeout = int(a.get("count", 100)), int(a.get("timeout_ms", 5000))
            if not 1 <= count <= 1000 or not 100 <= timeout <= 30000:
                raise ValueError("Invalid CAN capture count or timeout")
            start = time.monotonic()
            frames = []
            while len(frames) < count and time.monotonic() - start < timeout / 1000:
                frame = self.device().can_read()
                if frame is not None:
                    frames.append(frame)
                else:
                    time.sleep(0.001)
            return {"frames": frames, "limit_reached": len(frames) == count,
                    "elapsed_ms": round((time.monotonic() - start) * 1000)}
        raise ValueError("Unknown operation")
