# Validation results

Results describe one bench setup. They are not guaranteed performance limits. Software tests use simulated devices and can be run without a probe.

| Feature | Observed | Remaining limits |
| --- | --- | --- |
| SPI | All four modes accepted. Scope checked SCK/MOSI at a requested 187.5 kHz. Static MISO and NSS checks passed | Higher requested rates up to 24 MHz were driver-level checks. No external target or simultaneous full-duplex exchange was verified |
| I²C | Both transports completed writes to a target at address 0x3C | A readable target and repeated-start transactions were not verified |
| GPIO | All four pins passed static read/write checks | USB polling can miss edges |
| PWM | Requested 20, 50 and 100 Hz measured about 19.4, 47 and 88–91 Hz respectively | Host-timed. Short 100 Hz captures showed about 0.7–1.6 ms peak-to-peak period variation |
| UART | Ordinary VCP loopback returned test bytes at requested rates from 9,600 to 16 Mbaud | High-rate byte echo does not establish signal integrity or exact baud timing |
| CAN | Controller loopback returned a classic CAN frame. Logic-level checks decoded a frame without ACK | Physical bus, acknowledgement, arbitration and independent receive need a transceiver and another node |

GPIO input capture at 750 Hz was the most consistent square-wave test rate across the two transports. Some cycles were missed even in passing runs. Higher rates were inconsistent, and 1 MHz was not decoded correctly. This is a host-polling observation, not a lossless sampling specification.

Separate host GPIO writes requested 6, 60 and 480 microsecond delays. Measured median low pulses were roughly 0.7–1.7 ms, with considerable variation. No actual 1-Wire transaction was tested. Use a dedicated timing controller for reliable 1-Wire.

## Reproduce software checks

```powershell
py -3 -m unittest discover -v
py -3 -m tests.integration_check
py -3 -m tests.spi_transport_check
py -3 -m tests.can_transport_check
```

The integration checks exercise the actual MCP and SCPI servers with simulated hardware, including cleanup and error paths. Hardware checks require appropriate wiring and independently verified electrical conditions. No test here establishes a target reset operation or a DAC output.
