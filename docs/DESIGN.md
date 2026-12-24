# Architecture and limitations

The `stlink_v3set` package contains the server and bridge implementation. `server.py` provides MCP stdio and local SCPI TCP transports. Both call the same `Service` in `service.py`. The service manages interface configuration and cleanup. `native.py` sends bridge commands through the installed Windows ST USB driver. `serial_win.py` uses Windows serial APIs for the VCP. `gpio_sniffer.py` decodes host-polled samples. The `tests` directory contains hardware-independent tests and simulated servers.

The project uses Python's standard library. The ST DLL and firmware are not distributed. This is an independent implementation of the host interface, not an official ST SDK binding.

## Timing and ownership

Use one server per probe. Hardware opens on demand. The SCPI server releases the session when a client disconnects. Cleanup attempts to release chip select, close interfaces and return configured GPIO outputs to inputs. A crash or USB removal can leave electrical state uncertain.

GPIO reads and PWM writes are timed by the host over USB. Reported timestamps are host write/read midpoints, not hardware timestamps. A mask read covers the selected pins in one request and shares the available polling throughput. It does not provide an independent sampling rate per pin.

## Interface limits

- SPI transfers are sequential. Simultaneous full-duplex exchange and SPI slave mode are not exposed.
- I²C uses 7-bit addresses and a timing register. Separate read/write calls do not implement a combined repeated-start transaction.
- UART uses the ordinary CN3 VCP or the separately configured CN9 second VCP at 8N1. The server opens one port at a time and does not enable RTS/CTS flow control.
- CAN support is experimental classic CAN. Controller loopback does not verify a physical bus. Silent modes are not a reliable basis for passive capture.
- GPIO PWM and decoding are best effort. There is no hardware-timed PWM, 1-Wire master, DAC or debug target reset operation in this server.

See [Validation](VALIDATION.md) for the extent of hardware checks and [Wiring](WIRING.md) for connector details.

## References

- [STLINK-V3SET user manual](https://www.st.com/resource/en/user_manual/um2448-stlinkv3set-debuggerprogrammer-for-stm8-and-stm32-stmicroelectronics.pdf)
- [ST bridge API](https://www.st.com/en/development-tools/stlink-v3-bridge.html)
- [ST known limitations](https://www.st.com/resource/en/release_note/DM00107009-.pdf)
- [MCP transport specification](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports)
