"""Check server recovery and combined interfaces with a simulated bridge."""
import json
import socket

from .transport_client import TransportClient


SERVER = "tests.integration_test_server"


def check(transport):
    client = TransportClient(transport, server_module=SERVER)

    def operation(name, args, command, query=False):
        if transport == "mcp":
            return client.call(name, args)
        result = client.scpi(command, query)
        return json.loads(result) if query else None

    try:
        try:
            operation("spi_read", {"count": 1}, "SPI:READ? 1", True)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Unconfigured read succeeded")

        operation("spi_configure", {"hz": 187500, "mode": 0}, "SPI:CONF 187500,0")
        operation("i2c_configure", {}, "I2C:CONF")
        operation("gpio_configure", {"pin": 0, "direction": "output"}, "GPIO:CONF 0,output,0")
        operation("can_configure", {"bitrate": 500000, "mode": "silent_loopback"},
                  "CAN:CONF 500000,silent_loopback")
        operation("uart_configure", {"port": "SIMULATED", "baud": 115200}, "UART:CONF SIMULATED,115200")
        operation("gpio_write", {"pin": 0, "value": 1}, "GPIO:WRITE 0,1")
        operation("i2c_write", {"address": 0x3C, "data": "00E3"}, "I2C:WRITE 0x3C,00E3")
        operation("can_write", {"id": 0x123, "data": "A55A"}, "CAN:WRITE 0x123,A55A")
        operation("uart_write", {"data": "55AA"}, "UART:WRITE 55AA")
        assert operation("spi_transaction", {"data": "A55A", "read": 2},
                         "SPI:TRAN? A55A,2", True)["data"] == "0001"
        assert operation("i2c_read", {"address": 0x3C, "count": 2},
                         "I2C:READ? 0x3C,2", True)["data"] == "C3C3"
        assert operation("gpio_read", {"pin": 0}, "GPIO:READ? 0", True)["value"] == 1
        samples = operation("gpio_sample", {"count": 8, "mask": 1}, "GPIO:SAMP? 8,1", True)
        assert len(samples["samples"]) == 8 and all(s[1] == 1 for s in samples["samples"])
        operation("gpio_configure", {"pin": 1, "direction": "input"}, "GPIO:CONF 1,input,0")
        operation("gpio_capture_start", {"protocol": "pulse", "pin": 1, "duration_ms": 1000},
                  "GPIO:CAPT:START pulse,1000,0,0,100,65536,1,1")
        pwm = operation("gpio_pwm", {"pin": 0, "period_ms": 10, "duty_percent": 50, "cycles": 2},
                        "GPIO:PWM? 0,10,50,2", True)
        assert pwm["cycles"] == 2 and pwm["final_level"] == 0
        capture = operation("gpio_capture_stop", {}, "GPIO:CAPT:STOP?", True)
        assert capture["sample_count"] >= 2
        assert operation("can_read", {}, "CAN:READ?", True)["id"] == 0x123
        assert operation("uart_read", {"count": 2}, "UART:READ? 2", True)["data"] == "55AA"
        operation("uart_write", {"data": "1234"}, "UART:WRITE 1234")
        assert operation("uart_capture", {"count": 2, "timeout_ms": 100},
                         "UART:CAPT? 2,100", True)["data"] == "1234"
        try:
            operation("i2c_write", {"address": 0x3C, "data": "DEADFA11"},
                      "I2C:WRITE 0x3C,DEADFA11")
        except RuntimeError:
            pass
        else:
            raise AssertionError("Injected I2C failure was not reported")
        assert operation("spi_read", {"count": 1}, "SPI:READ? 1", True)["data"] == "00"

        if transport == "scpi":
            # Disconnect without SYST:CLOSE and reconnect to the same server.
            peer = client.socket.getpeername()
            client.stream.close()
            client.socket.close()
            client.socket = socket.create_connection(peer, timeout=5)
            client.socket.settimeout(15)
            client.stream = client.socket.makefile("rwb")
            client.stream.write(b"BAD?;*IDN?;SYST:ERR?\n")
            client.stream.flush()
            assert client.stream.readline().strip() == b"ERR"
            assert b"v3set-bridge" in client.stream.readline()
            assert client.stream.readline().startswith(b"-200,")
        else:
            # EOF must release every configured interface.
            client.process.stdin.close()
            assert client.process.wait(timeout=5) == 0
            client.close()
            client = TransportClient(transport, server_module=SERVER)
        try:
            operation("spi_read", {"count": 1}, "SPI:READ? 1", True)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Configuration survived the disconnected session")
        operation("spi_configure", {"hz": 187500}, "SPI:CONF 187500,0")
        assert operation("spi_read", {"count": 2}, "SPI:READ? 2", True)["data"] == "0001"
        print(json.dumps({"transport": transport, "backend": "simulated",
                          "combined_interfaces": 5, "recovery": "passed"}))
    finally:
        client.close()


if __name__ == "__main__":
    for transport in ("mcp", "scpi"):
        check(transport)
