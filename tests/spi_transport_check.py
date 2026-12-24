"""Exercise SPI through MCP and SCPI using the test-only simulated bridge."""
import json

from .transport_client import TransportClient


def check(transport):
    client = TransportClient(transport, server_module="tests.spi_test_server")
    transactions = 0
    try:
        def configure(hz, mode):
            if transport == "mcp":
                return client.call("spi_configure", {"hz": hz, "mode": mode})
            client.scpi(f"SPI:CONF {hz},{mode}")

        def write(data):
            if transport == "mcp":
                return client.call("spi_write", {"data": data})
            return client.scpi("SPI:WRITE " + data)

        def read(count):
            if transport == "mcp":
                return client.call("spi_read", {"count": count})
            return json.loads(client.scpi(f"SPI:READ? {count}", query=True))

        def transaction(data, count):
            if transport == "mcp":
                return client.call("spi_transaction", {"data": data, "read": count})
            return json.loads(client.scpi(f"SPI:TRAN? {data},{count}", query=True))

        try:
            write("AA")
        except RuntimeError:
            pass
        else:
            raise AssertionError("Unconfigured SPI write succeeded")
        for mode in range(4):
            for hz in (187500, 1000000, 24000000):
                result = configure(hz, mode)
                if transport == "mcp":
                    expected = max(48000000 // (2 << i) for i in range(8)
                                   if 48000000 // (2 << i) <= hz)
                    assert result == {"hz": expected, "mode": mode}
                for length in (1, 8, 9, 16, 256):
                    data = bytes(i & 255 for i in range(length)).hex().upper()
                    result = write(data)
                    if transport == "mcp":
                        assert result["written"] == length
                    expected = bytes(i & 255 for i in range(length)).hex().upper()
                    assert read(length)["data"] == expected
                    result = transaction(data, length)
                    assert result["written"] == length and result["data"] == expected
                    transactions += 3
        try:
            write("DEADFA11")
        except RuntimeError:
            pass
        else:
            raise AssertionError("Injected failure was not reported")
        # The simulator rejects another assertion if chip select remained low.
        assert read(1)["data"] == "00"
        print(json.dumps({"transport": transport, "backend": "simulated SPI",
                          "operations_checked": transactions, "passed": True}))
    finally:
        client.close()


if __name__ == "__main__":
    for transport in ("mcp", "scpi"):
        check(transport)
