# MCP setup

The server implements MCP over stdio using JSON-RPC. Any MCP-compatible AI client can launch it. The client owns the subprocess and communicates over its standard input and output.

## Configure a client

Use the configuration format required by your client. This is a generic JSON example. Replace both placeholders with values on your own computer.

```json
{
  "mcpServers": {
    "stlink-v3set": {
      "command": "py",
      "args": ["-3", "-u", "-m", "stlink_v3set", "mcp"],
      "env": {
        "PYTHONPATH": "<project-directory>",
        "STLINK_USB_DRIVER": "<path-to-installed-STLinkUSBDriver.dll>"
      }
    }
  }
}
```

`PYTHONPATH` points to the repository root so the client can find the package from any working directory. If the driver is already discoverable, `STLINK_USB_DRIVER` can be omitted. The Python interpreter must match the DLL architecture. Do not put personal paths or credentials into a public configuration file.

## Verify the connection

1. Connect the V3SET to the host and close other programs using the probe.
2. Start the server through the MCP client. Use `tools/list` to inspect its current tool schemas.
3. Call `bridge_info` to verify the connection. This opens the probe and reads bridge clocks.
4. Call `bridge_close` when finished. The server opens the probe again on demand.

Useful tool groups include `spi_configure`, `spi_transaction`, `i2c_configure`, `i2c_write`, `i2c_read`, `gpio_configure`, `gpio_read`, `gpio_write`, `gpio_pwm`, `uart_configure`, `uart_write`, `uart_read`, `can_configure`, `can_write` and `can_read`.

`gpio_sample`, `gpio_sniff`, `gpio_capture_start` and `gpio_capture_stop` provide best-effort host-polled input capture. Configure every selected pin as input first. The capture is limited by USB latency and is not a hardware logic analyzer.

For UART, pass the COM port matching CN3 or the optional CN9 second VCP to `uart_configure`. The server opens one port at a time at 8N1 without hardware flow control. See [Wiring](WIRING.md) for the two routes.

## Example requests to an AI

- “Read the bridge information and tell me whether the probe is connected.”
- “Show the available tools and explain the wiring before configuring SPI.”
- “Configure GPIO0 as input and read its level. Do not drive any pins.”

Tool calls can change the electrical state of connected devices. Review the [AI operating guide](AI_GUIDE.md) before authorizing writes.
