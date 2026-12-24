# AI operating guide

This guide applies to any AI assistant using the bridge through MCP or SCPI. The two transports share the same operations and limitations.

The assistant or its integration must be able to launch a local MCP subprocess or reach the local TCP client on the Windows host. A remote chat alone cannot access the host's loopback socket.

## Start safely

1. Discover the available MCP tools with `tools/list`, or use the [SCPI reference](SCPI.md) with a local TCP client.
2. Read `bridge_info` or `SYST:INFO?` to check the connection. Avoid opening a second server while the first owns the probe.
3. Ask the user for the connector, target voltage, common ground, signal direction and any attached devices before driving a pin or bus.
4. Configure the interface explicitly. Verify actual returned rates and errors. Do not infer wiring or voltage from a successful software call.
5. Close the bridge when finished. If a command fails, report the error and check whether the interface needs reconfiguration.

## Interpret results

- SPI write/read is sequential under one chip select. It does not return MISO captured during the write.
- I²C uses 7-bit addresses. The default timing is experimental, and separate write/read calls do not create a repeated start.
- GPIO0–3 map to CN9 pins 11–14 on MB1440. Configure GPIO0 first when using other GPIOs.
- GPIO PWM and input sampling depend on host and USB timing. They are unsuitable for guaranteed timing or reliable 1-Wire transactions.
- UART uses the selected Windows COM port at 8N1. CN3 uses the ordinary VCP. CN9 uses the optional second VCP with dedicated probe configuration. The server opens one port at a time and does not enable RTS/CTS flow control.
- CAN normal mode can transmit or acknowledge traffic. Do not assume silent mode works. Passive monitoring requires physically isolating CAN_TX and checking the transceiver and bus configuration.
- A successful command does not prove a target received it. Report whether verification came from a target response, a scope, loopback or only a driver status.

Never expose the SCPI listener to the internet. Do not include local file paths, device serial numbers or credentials in shared reports. Obtain user authorization before writes, resets or changing wiring.
