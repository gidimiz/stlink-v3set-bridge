# SCPI command reference

Start the local server from the project directory.

```powershell
py -3 -m stlink_v3set scpi --port 5025
```

Connect a TCP client to `127.0.0.1:5025`. Send ASCII commands terminated by LF. A line may contain commands separated by semicolons. Queries return a line of text or compact JSON. The listener has no authentication and accepts one client at a time. Keep it on the local machine.

```text
*IDN?
SYST:INFO?
GPIO:CONF 0,input,0
GPIO:READ? 0
SYST:ERR?
SYST:CLOSE
```

`SYST:INFO?` opens the probe and returns bridge clocks. `SYST:CLOSE` releases configured interfaces. Disconnecting also attempts cleanup. Query `SYST:ERR?` after commands until it returns `0,"No error"`. A failed query returns `ERR` and queues details. A failed setter queues an error without a response.

## Commands

Parameters are comma-separated. Numbers accept decimal or `0x` hexadecimal. Hex data is a string such as `A55A` without separators. Optional parameters are shown in brackets.

| Command | Purpose |
| --- | --- |
| `*IDN?` | Identify the host server |
| `SYST:INFO?` | Read bridge clocks and GPIO count |
| `SYST:ERR?` | Read and remove the next queued error |
| `SYST:CLOSE` | Release the bridge session |
| `SPI:CONF hz,mode` | Configure SPI master, mode 0–3 |
| `SPI:WRITE hex` | Write bytes with chip select asserted |
| `SPI:READ? count` | Clock and read bytes |
| `SPI:TRAN? hex,read_count` | Write then read under one chip select |
| `I2C:CONF [timing]` | Configure the timing register, such as `0xF0F33B3C` |
| `I2C:WRITE address,hex` | Write to a 7-bit address |
| `I2C:READ? address,count` | Read from a 7-bit address |
| `GPIO:CONF pin,direction[,pull[,open_drain]]` | Configure pin 0–3, `input` or `output`; pull 0/1/2 means none/up/down |
| `GPIO:WRITE pin,value` | Set a configured output to 0 or 1 |
| `GPIO:READ? pin` | Read a pin |
| `GPIO:PWM? pin,period_ms,duty_pct,cycles` | Generate finite host-timed pulses on an output, ending low |
| `GPIO:SAMP? count,mask,fast` | Sample configured pins, with host timestamps |
| `GPIO:SNIFF? protocol,duration_ms,rate,mode,limit,max_samples,miso,pin` | Capture configured inputs with best-effort decoding |
| `GPIO:CAPT:START protocol,duration_ms,rate,mode,limit,max_samples,miso,pin` | Start bounded background capture |
| `GPIO:CAPT:STOP?` | Stop and collect background capture |
| `UART:CONF port,baud` | Open a Windows virtual COM port at 8N1 |
| `UART:WRITE hex` | Transmit bytes |
| `UART:READ? count` | Read available bytes |
| `UART:CAPT? count,timeout_ms` | Receive up to a count with a timeout |
| `CAN:CONF bitrate,mode` | Configure classic CAN explicitly |
| `CAN:WRITE id,hex[,extended]` | Transmit a classic CAN frame |
| `CAN:READ?` | Read one queued frame |
| `CAN:CAPT? count,timeout_ms` | Receive queued frames in normal mode |

For GPIO capture, protocols are `raw`, `spi`, `i2c`, `uart`, `pwm` and `pulse`. For UART, `rate` is the baud rate and `pin` selects the input. For SPI, `mode` is 0–3 and `miso` is 0 or 1. Configure all required pins as inputs first, starting with GPIO0. See [Wiring](WIRING.md).

PWM requires a configured output. Periods are 10–10000 ms, each phase must be at least 2 ms, and total duration is limited to 30 seconds. Timing is best effort.

CAN modes accepted by the API are `normal`, `loopback`, `silent` and `silent_loopback`. ST documents only normal and loopback for this probe. Do not rely on silent modes for passive monitoring. Isolate CAN_TX physically when receiving without affecting a bus.

`UART:CONF` selects one Windows COM port at a time. Use the ordinary VCP for CN3 or the separate second VCP for CN9 when the probe is configured for it. Both use 8N1 without hardware flow control in this server. See [Wiring](WIRING.md).

The [read-only example](../examples/scpi_client.py) demonstrates the socket exchange. Consult the server's tool schemas for parameter bounds and current defaults.
