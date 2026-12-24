# STLINK-V3SET Bridge

Control an STLINK-V3SET's SPI, I²C, GPIO, UART and classic CAN interfaces from an AI assistant or a local SCPI client. The Windows host runs a single Python server with two connection options.

**MCP** exposes typed tools to any Model Context Protocol client. **SCPI** exposes a text command interface over a local TCP socket. Both use the same bridge backend.

> Independent, experimental project. This is not an STMicroelectronics product. Check the wiring and electrical levels before enabling any output.

## What can it do?

| Interface | Available operations | Important limits |
| --- | --- | --- |
| SPI | Configure master, write, read, write then read under one chip select | Sequential transfers only, no simultaneous full-duplex exchange |
| I²C | Configure timing, write and read 7-bit addresses | Default timing is experimental. Combined repeated-start transactions are not exposed |
| GPIO | Configure and read/write four pins, finite PWM, sample inputs | PWM and sampling are host-timed and have USB/OS jitter |
| UART | Read, write and receive on either supported virtual COM port | 8N1. Select the COM port for the wired connector |
| Classic CAN | Configure, transmit, receive and loop back | Experimental. A physical bus needs a transceiver and another node |

The optional GPIO decoder supports slow raw, SPI, I²C, UART, PWM and pulse captures. It polls over USB and can miss edges. No hardware logic analyzer, 1-Wire master, DAC or target-reset operation is provided.

## Quick start

You need Windows, Python 3, an STLINK-V3SET with the appropriate adapter, and the installed ST `STLinkUSBDriver.dll`. The driver is not bundled. Use Python and a DLL of matching architecture. No Python packages are required.

From the project directory, point to the existing driver if it is not on the DLL search path.

```powershell
$env:STLINK_USB_DRIVER = "<path-to-installed-STLinkUSBDriver.dll>"
py -3 -m stlink_v3set scpi --port 5025
```

In another terminal, run the read-only connection example.

```powershell
py -3 examples/scpi_client.py
```

The server listens only on `127.0.0.1`. Stop it before starting an MCP server for the same probe. For an AI client, configure `py -3 -m stlink_v3set mcp` as a **stdio** MCP server. See [MCP setup](docs/MCP.md) and [SCPI commands](docs/SCPI.md).

## Connect an AI assistant

Add the server to the assistant's MCP configuration using your local project and driver paths. The [MCP guide](docs/MCP.md) includes a generic configuration. Any compatible AI client can discover the tools with `tools/list`.

For a client without MCP support, run the SCPI server and connect a local TCP client. The [AI operating guide](docs/AI_GUIDE.md) explains how to select commands, check errors and avoid unintended electrical output.

## Two UART connections

| Connection | Signals from the probe | How to select it |
| --- | --- | --- |
| Ordinary VCP on CN3 | Pin 1 RX, pin 2 TX | Select the ordinary ST virtual COM port |
| Optional bridge UART on CN9 | Pin 18 RX, pin 19 TX, pin 17 RTS, pin 20 CTS | Requires the dedicated second-VCP probe configuration. Select its separate COM port |

Both use Windows serial ports through the same `uart_configure` or `UART:CONF` operation. The server opens one UART port at a time and uses 8N1 without hardware flow control. CN9's RTS/CTS pins are available on the probe, but flow control is not exposed by this server. Cross TX to RX and connect a common ground.

## Wiring and validation

![Logical CN9 pin reference](docs/diagrams/cn9.svg)

The diagram is a logical pin reference. Verify pin 1 and the connector orientation on the board before wiring. See [Wiring](docs/WIRING.md) for CN9, CN3, CN2, power and ground guidance.

Hardware validation covers SPI logic signals, I²C writes, ordinary UART loopback, GPIO levels and host-timed PWM. CAN controller loopback was checked without a physical CAN bus. See [Validation](docs/VALIDATION.md) for measurements and unverified features.

## Repository layout

```text
stlink_v3set/   Python package and server
tests/          Unit tests and simulated integration checks
examples/       Client examples
docs/           Setup, commands, wiring and validation
```

## Project documentation

- [AI operating guide](docs/AI_GUIDE.md)
- [MCP setup](docs/MCP.md)
- [SCPI command reference](docs/SCPI.md)
- [Wiring and connector references](docs/WIRING.md)
- [Architecture and limitations](docs/DESIGN.md)
- [Validation results](docs/VALIDATION.md)
- [Contributing](CONTRIBUTING.md) and [Security](SECURITY.md)
- [MIT license](LICENSE)

## Tests

```powershell
py -3 -m unittest discover -v
py -3 -m tests.integration_check
py -3 -m tests.spi_transport_check
py -3 -m tests.can_transport_check
```

These commands use simulated hardware and do not drive pins. The application does not install drivers, update probe firmware or require internet access at runtime.
