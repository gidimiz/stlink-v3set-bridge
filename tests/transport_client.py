"""Local test client for the bridge's actual MCP stdio and SCPI TCP servers."""
import json
import os
import socket
import subprocess
import sys
import time


class TransportClient:
    def __init__(self, transport, driver=None, server_module=None):
        self.transport = transport
        self.process = self.socket = self.stream = None
        self.counter = 0
        module = server_module or "stlink_v3set"
        command = [sys.executable, "-m", module, transport]
        if driver:
            command += ["--driver", driver]
        try:
            if transport == "mcp":
                self.process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                                stdout=subprocess.PIPE)
                self.rpc("initialize", {"protocolVersion": "2025-06-18",
                         "capabilities": {}, "clientInfo": {"name": "bridge-check", "version": "1"}})
                self.process.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
                self.process.stdin.flush()
            elif transport == "scpi":
                with socket.socket() as reserve:
                    reserve.bind(("127.0.0.1", 0))
                    port = reserve.getsockname()[1]
                self.process = subprocess.Popen(command + ["--port", str(port)])
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if self.process.poll() is not None:
                        raise RuntimeError("SCPI server exited during startup")
                    try:
                        self.socket = socket.create_connection(("127.0.0.1", port), timeout=1)
                        self.socket.settimeout(15)
                        self.stream = self.socket.makefile("rwb")
                        break
                    except OSError:
                        time.sleep(0.05)
                if not self.stream:
                    raise TimeoutError("SCPI server startup timed out")
            else:
                raise ValueError("Unknown transport")
        except BaseException:
            self.close()
            raise

    def rpc(self, method, params):
        self.counter += 1
        msg = {"jsonrpc": "2.0", "id": self.counter, "method": method, "params": params}
        self.process.stdin.write(json.dumps(msg).encode("utf-8") + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("MCP server closed its output")
        response = json.loads(line)
        if response.get("id") != self.counter or "error" in response:
            raise RuntimeError("MCP error: " + str(response))
        return response["result"]

    def call(self, name, arguments):
        result = self.rpc("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            raise RuntimeError("MCP tool error: " + str(result["content"]))
        return json.loads(result["content"][0]["text"])

    def scpi(self, command, query=False):
        self.stream.write(command.encode("ascii") + b"\n")
        self.stream.flush()
        response = self.stream.readline().decode("ascii").strip() if query else None
        self.stream.write(b"SYST:ERR?\n")
        self.stream.flush()
        error = self.stream.readline().decode("ascii").strip()
        if not error.startswith("0,"):
            raise RuntimeError("SCPI error: " + error)
        return response

    def spi_configure(self):
        if self.transport == "mcp":
            return self.call("spi_configure", {"hz": 187500, "mode": 0})
        self.scpi("SPI:CONF 187500,0")

    def spi_write(self, data):
        if self.transport == "mcp":
            result = self.call("spi_write", {"data": data.hex()})
            if result["written"] != len(data):
                raise RuntimeError("Incomplete MCP SPI write")
        else:
            self.scpi("SPI:WRITE " + data.hex())

    def close(self):
        try:
            if self.process and self.process.poll() is None:
                if self.transport == "mcp":
                    self.call("bridge_close", {})
                elif self.stream:
                    self.scpi("SYST:CLOSE")
        finally:
            if self.stream:
                self.stream.close()
            if self.socket:
                self.socket.close()
            if self.process:
                if self.process.stdin:
                    self.process.stdin.close()
                try:
                    self.process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    self.process.wait(timeout=5)
                if self.process.stdout:
                    self.process.stdout.close()
                self.process = None
