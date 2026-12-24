"""MCP stdio and loopback SCPI server for the ST-Link V3 bridge."""
import argparse
import json
import socketserver
import sys

from .service import Service


def integer(low, high):
    return {"type": "integer", "minimum": low, "maximum": high}


def string(values=None):
    return {"type": "string", **({"enum": values} if values else {})}


PIN = integer(0, 3)
COUNT = integer(1, 65535)
BOOL = {"type": "boolean"}
HEX = string()
SNIFF_ARGS = {"protocol": string(["raw", "spi", "i2c", "uart", "pwm", "pulse"]),
              "duration_ms": integer(1, 30000), "rate": integer(0, 1000000),
              "mode": integer(0, 3), "limit": integer(1, 1000),
              "max_samples": integer(2, 65536), "miso": BOOL, "pin": PIN}
TOOLS = {
    "bridge_info": ("Read bridge clocks and capabilities.", {}, []),
    "bridge_close": ("Release the bridge and configured interfaces.", {}, []),
    "spi_configure": ("Configure SPI master. Actual rate is rounded down.", {"hz": integer(1, 24000000), "mode": integer(0, 3)}, []),
    "spi_write": ("Write hexadecimal bytes with chip select asserted.", {"data": HEX}, ["data"]),
    "spi_read": ("Clock and read bytes with chip select asserted.", {"count": COUNT}, ["count"]),
    "spi_transaction": ("Write then read under one chip select. This is sequential, not full-duplex exchange.", {"data": HEX, "read": integer(0, 65535)}, ["data", "read"]),
    "i2c_configure": ("Configure I2C. Default timing is an experimental 100 kHz preset for a 192 MHz clock.", {"timing": string()}, []),
    "i2c_write": ("Write hex bytes to a 7-bit I2C address.", {"address": integer(8, 119), "data": HEX}, ["address", "data"]),
    "i2c_read": ("Read from a 7-bit I2C address.", {"address": integer(8, 119), "count": COUNT}, ["address", "count"]),
    "gpio_configure": ("Configure GPIO 0..3. Configure GPIO 0 first. Pull 0=none, 1=up, 2=down.", {"pin": PIN, "direction": string(["input", "output"]), "pull": integer(0, 2), "open_drain": BOOL}, ["pin"]),
    "gpio_write": ("Set a configured GPIO output.", {"pin": PIN, "value": integer(0, 1)}, ["pin", "value"]),
    "gpio_pwm": ("Generate finite, best-effort host-timed GPIO pulses. Requires an explicitly configured output. Ends low. Timing is not hardware guaranteed.",
                 {"pin": PIN, "period_ms": integer(10, 10000),
                  "duty_percent": integer(1, 99), "cycles": integer(1, 1000)}, ["pin"]),
    "gpio_read": ("Read a bridge GPIO.", {"pin": PIN}, ["pin"]),
    "gpio_sample": ("Poll configured GPIOs with host timestamps. Timing is not hardware guaranteed.",
                    {"count": integer(2, 1024), "mask": integer(1, 15), "fast": BOOL}, ["count"]),
    "gpio_sniff": ("Passively poll configured GPIO inputs and decode slow signals. Host timing is best effort. GPIO0 is clock/RX, GPIO1 data, GPIO2 MISO, GPIO3 NSS for SPI.",
                   SNIFF_ARGS, ["protocol"]),
    "gpio_capture_start": ("Start bounded background GPIO capture. Collect it with gpio_capture_stop.",
                           SNIFF_ARGS, ["protocol"]),
    "gpio_capture_stop": ("Stop and return the current background GPIO capture.", {}, []),
    "uart_configure": ("Open one ST-Link VCP at 8N1 without flow control. CN3 uses the ordinary VCP; CN9 requires the optional second VCP.", {"port": string(), "baud": integer(300, 16000000)}, []),
    "uart_write": ("Transmit hexadecimal bytes over UART.", {"data": HEX}, ["data"]),
    "uart_read": ("Read up to count UART bytes with a short timeout.", {"count": COUNT}, ["count"]),
    "uart_capture": ("Receive UART bytes without transmitting. Connect only the external TX to ST RX.",
                     {"count": COUNT, "timeout_ms": integer(100, 30000)}, ["count"]),
    "can_configure": ("Configure classic CAN. Normal mode can affect the bus. ST does not document silent modes as supported; never rely on them for passive capture.", {"bitrate": integer(1000, 1000000), "mode": string(["normal", "loopback", "silent", "silent_loopback"])}, ["mode"]),
    "can_write": ("Transmit a classic CAN data frame. Requires a transceiver on a physical bus.", {"id": integer(0, 536870911), "data": HEX, "extended": BOOL}, ["id", "data"]),
    "can_read": ("Read one queued classic CAN frame, or return null frame.", {}, []),
    "can_capture": ("Receive queued CAN frames in normal mode. Physically isolate ST CAN_TX for passive monitoring.",
                    {"count": integer(1, 1000), "timeout_ms": integer(100, 30000)}, []),
}


def validate(name, args):
    if name not in TOOLS or not isinstance(args, dict):
        raise ValueError("Unknown tool or invalid arguments")
    _, props, required = TOOLS[name]
    if set(args) - set(props) or set(required) - set(args):
        raise ValueError("Unknown or missing arguments")
    for key, value in args.items():
        spec = props[key]
        expected = {"integer": int, "string": str, "boolean": bool}[spec["type"]]
        if type(value) is not expected:
            raise ValueError(f"Invalid type for {key}")
        if "enum" in spec and value not in spec["enum"]:
            raise ValueError(f"Invalid value for {key}")
        if "minimum" in spec and not spec["minimum"] <= value <= spec["maximum"]:
            raise ValueError(f"Out of range: {key}")


def tool_list():
    return [{"name": name, "description": description,
             "inputSchema": {"type": "object", "properties": props, "required": required,
                             "additionalProperties": False}}
            for name, (description, props, required) in TOOLS.items()]


def mcp_message(message, service):
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    if "id" not in message:
        return None
    ident, method, params = message["id"], message.get("method"), message.get("params") or {}
    try:
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25") else "2025-06-18"
            result = {"protocolVersion": version, "capabilities": {"tools": {}},
                      "serverInfo": {"name": "v3set-bridge", "version": "0.1.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tool_list()}
        elif method == "tools/call":
            try:
                name, args = params["name"], params.get("arguments", {})
                validate(name, args)
                value = service.call(name, args)
                result = {"content": [{"type": "text", "text": json.dumps(value)}], "isError": False}
            except (ValueError, KeyError, RuntimeError, OSError) as exc:
                result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        else:
            return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32601, "message": "Method not found"}}
        return {"jsonrpc": "2.0", "id": ident, "result": result}
    except (TypeError, AttributeError, KeyError):
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": -32602, "message": "Invalid parameters"}}


def number(s):
    return int(s.strip(), 0)


def boolean01(s):
    value = number(s)
    if value not in (0, 1):
        raise ValueError("Expected 0 or 1")
    return bool(value)


def scpi_execute(line, service):
    """Return (is_query, result). Raises on malformed or failed commands."""
    head, _, tail = line.strip().partition(" ")
    head = head.upper().lstrip(":")
    args = [x.strip() for x in tail.split(",")] if tail else []
    if head == "*IDN?" and not args:
        return True, "v3set-bridge,STLINK-V3SET,HOST,0.1.0"
    if head == "SYST:INFO?" and not args:
        return True, service.call("bridge_info", {})
    if head == "SYST:CLOSE" and not args:
        service.close()
        return False, None
    mapping = {
        "SPI:CONF": ("spi_configure", ["hz", "mode"], [number, number]),
        "SPI:WRITE": ("spi_write", ["data"], [str]),
        "SPI:READ?": ("spi_read", ["count"], [number]),
        "SPI:TRAN?": ("spi_transaction", ["data", "read"], [str, number]),
        "I2C:CONF": ("i2c_configure", ["timing"], [str]),
        "I2C:WRITE": ("i2c_write", ["address", "data"], [number, str]),
        "I2C:READ?": ("i2c_read", ["address", "count"], [number, number]),
        "GPIO:CONF": ("gpio_configure", ["pin", "direction", "pull", "open_drain"], [number, str.lower, number, boolean01]),
        "GPIO:WRITE": ("gpio_write", ["pin", "value"], [number, number]),
        "GPIO:PWM?": ("gpio_pwm", ["pin", "period_ms", "duty_percent", "cycles"],
                      [number, number, number, number]),
        "GPIO:READ?": ("gpio_read", ["pin"], [number]),
        "GPIO:SAMP?": ("gpio_sample", ["count", "mask", "fast"], [number, number, boolean01]),
        "GPIO:SNIFF?": ("gpio_sniff",
                        ["protocol", "duration_ms", "rate", "mode", "limit", "max_samples", "miso", "pin"],
                        [str.lower, number, number, number, number, number, boolean01, number]),
        "GPIO:CAPT:START": ("gpio_capture_start",
                            ["protocol", "duration_ms", "rate", "mode", "limit", "max_samples", "miso", "pin"],
                            [str.lower, number, number, number, number, number, boolean01, number]),
        "GPIO:CAPT:STOP?": ("gpio_capture_stop", [], []),
        "UART:CONF": ("uart_configure", ["port", "baud"], [str, number]),
        "UART:WRITE": ("uart_write", ["data"], [str]),
        "UART:READ?": ("uart_read", ["count"], [number]),
        "UART:CAPT?": ("uart_capture", ["count", "timeout_ms"], [number, number]),
        "CAN:CONF": ("can_configure", ["bitrate", "mode"], [number, str.lower]),
        "CAN:WRITE": ("can_write", ["id", "data", "extended"], [number, str, lambda x: bool(number(x))]),
        "CAN:READ?": ("can_read", [], []),
        "CAN:CAPT?": ("can_capture", ["count", "timeout_ms"], [number, number]),
    }
    if head not in mapping:
        raise ValueError("Unknown SCPI command")
    name, keys, converters = mapping[head]
    if len(args) > len(keys):
        raise ValueError("Too many arguments")
    values = {k: convert(v) for k, convert, v in zip(keys, converters, args)}
    validate(name, values)
    result = service.call(name, values)
    return head.endswith("?"), result


class ScpiHandler(socketserver.StreamRequestHandler):
    def handle(self):
        errors = []

        def queue_error(exc):
            errors.append('-200,"' + str(exc).replace('"', "'").replace("\n", " ") + '"')
            del errors[:-32]

        def reply(value):
            self.wfile.write((value + "\n").encode("ascii", "backslashreplace"))

        try:
            while True:
                raw = self.rfile.readline(262145)
                if not raw or len(raw) > 262144:
                    break
                try:
                    line = raw.decode("ascii").strip()
                except UnicodeError as exc:
                    queue_error(exc)
                    self.wfile.flush()
                    continue
                for command in line.split(";"):
                    command = command.strip()
                    if not command:
                        continue
                    if command.upper() == "SYST:ERR?":
                        reply(errors.pop(0) if errors else '0,"No error"')
                        continue
                    try:
                        query, value = scpi_execute(command, self.server.service)
                    except (ValueError, KeyError, RuntimeError, OSError) as exc:
                        queue_error(exc)
                        # Every query gets a reply, even when it failed.
                        if command.split(None, 1)[0].endswith("?"):
                            reply("ERR")
                        continue
                    if query:
                        response = value if isinstance(value, str) else json.dumps(value, separators=(",", ":"))
                        reply(response)
                self.wfile.flush()
        except OSError:
            pass
        finally:
            try:
                self.server.service.close()
            except (RuntimeError, OSError) as exc:
                print("SCPI cleanup:", exc, file=sys.stderr)


class ScpiServer(socketserver.TCPServer):
    allow_reuse_address = True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("transport", choices=["mcp", "scpi"])
    parser.add_argument("--driver", help="Path to the installed STLinkUSBDriver library")
    parser.add_argument("--uart-port", help="ST-Link virtual COM port")
    parser.add_argument("--port", type=int, default=5025, help="Local SCPI TCP port")
    args = parser.parse_args()
    service = Service(args.driver, args.uart_port)
    try:
        if args.transport == "mcp":
            for line in sys.stdin.buffer:
                try:
                    response = mcp_message(json.loads(line), service)
                except (ValueError, UnicodeError):
                    response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
                if response is not None:
                    print(json.dumps(response, separators=(",", ":")), flush=True)
        else:
            with ScpiServer(("127.0.0.1", args.port), ScpiHandler) as server:
                server.service = service
                server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            service.close()
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)


if __name__ == "__main__":
    main()
