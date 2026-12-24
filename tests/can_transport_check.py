"""Exercise CAN server paths with a test-only simulated bridge."""
import json

from .transport_client import TransportClient


def check(transport):
    client = TransportClient(transport, server_module="tests.can_test_server")
    try:
        def configure(mode):
            if transport == "mcp":
                client.call("can_configure", {"bitrate": 500000, "mode": mode})
            else:
                client.scpi(f"CAN:CONF 500000,{mode}")

        def write(identifier, data, extended):
            if transport == "mcp":
                client.call("can_write", {"id": identifier, "data": data, "extended": extended})
            else:
                client.scpi(f"CAN:WRITE {identifier:#x},{data},{int(extended)}")

        def read():
            if transport == "mcp":
                return client.call("can_read", {})
            return json.loads(client.scpi("CAN:READ?", query=True))

        configure("silent")
        try:
            write(0x123, "AA", False)
        except RuntimeError:
            pass
        else:
            raise AssertionError("Silent mode allowed a write")
        configure("silent_loopback")
        for extended in (False, True):
            identifier = 0x1234567 if extended else 0x123
            for length in range(9):
                data = bytes(range(length)).hex().upper()
                write(identifier, data, extended)
                result = read()
                assert result["id"] == identifier and result["extended"] == extended
                assert result["data"] == data and not result["remote"]
        assert read() == {"frame": None}
        configure("loopback")
        write(0x7FF, "A55A", False)
        assert read()["data"] == "A55A"
        print(json.dumps({"transport": transport, "backend": "simulated CAN",
                          "frames_checked": 19, "passed": True}))
    finally:
        client.close()


if __name__ == "__main__":
    for transport in ("mcp", "scpi"):
        check(transport)
