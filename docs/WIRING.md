# Wiring and connector reference

These references apply to the STLINK-V3SET MB1440 adapter. Signal directions below are from the probe's perspective. Verify the board revision, pin 1 and connector orientation against the [ST user manual](https://www.st.com/resource/en/user_manual/um2448-stlinkv3set-debuggerprogrammer-for-stm8-and-stm32-stmicroelectronics.pdf) before connecting anything.

## CN9 bridge connector

![Logical CN9 pin reference](diagrams/cn9.svg)

The logical diagram groups pin numbers for readability. It does not show the physical orientation of the connector. CN9 pins 5 and 16 are ground. Pins 6 and 15 are reserved and should remain unconnected.

| Interface | CN9 pins | Connect to target |
| --- | --- | --- |
| SPI | 1 NSS, 2 MOSI, 3 MISO, 4 SCK | CS, data input, data output, clock |
| I²C | 7 SCL, 10 SDA | SCL and SDA with appropriate pull-ups |
| CAN | 9 TX, 8 RX | Transceiver TXD and RXD, respectively |
| GPIO | 11 GPIO0, 12 GPIO1, 13 GPIO2, 14 GPIO3 | Compatible digital signals |
| Optional bridge UART | 19 TX, 18 RX, 17 RTS, 20 CTS | Cross TX/RX and RTS/CTS if used |

The optional CN9 UART requires the dedicated second-VCP probe configuration. It can expose RTS/CTS on the connector, although this server uses no hardware flow control. This project does not change firmware or determine routing automatically.

## CN3 virtual COM port

![Logical CN3 pin reference](diagrams/cn3.svg)

The ordinary VCP uses CN3 pin 1 as probe RX and pin 2 as probe TX. Connect target TX to pin 1, target RX to pin 2, and connect common ground separately. Select the matching Windows COM port.

## Choosing between the UARTs

The ordinary VCP is routed to CN3 and is available in the standard configuration. The bridge UART is routed to CN9 and requires the dedicated second-VCP configuration. It offers RTS/CTS signals at the connector. Each appears as its own Windows COM port when enabled. The server uses the selected port through `uart_configure` or `UART:CONF`, one at a time, at 8N1 without flow control.

Use the ordinary VCP for a simple two-wire serial link. Use the second VCP when the CN9 routing is required. Cross the probe's TX to the target's RX and the probe's RX to the target's TX. Connect common ground in either case.

## CN2 debug connector

![Logical CN2 pin reference](diagrams/cn2.svg)

CN2 is the legacy Arm debug connector. It is not the bridge UART connector. Target reset belongs to the debug interface and is not exposed by this server. T_VCC is a target-voltage input. Consult the ST manual for the complete debug wiring requirements.

## GPIO capture wiring

The GPIO decoder uses CN9 pins 11–14. Configure the selected pins as inputs before capture. For a single UART, PWM or pulse signal, select the corresponding GPIO index. For SPI, GPIO0 is SCK, GPIO1 MOSI, GPIO2 MISO and GPIO3 NSS. For I²C, GPIO0 is SCL and GPIO1 is SDA. These are host-polled decoders and may miss edges.

## Electrical precautions

- Connect a common ground and verify voltage compatibility before attaching signals.
- Do not connect two driven outputs together. Disconnect other sources before enabling a GPIO output.
- Verify I²C pull-ups and their supply voltage. The adapter's optional pull-ups use T_VCC. Avoid adding parallel pull-ups without checking resistance and sink current.
- Do not treat T_VCC as a supply output. Power the target appropriately.
- CAN_TX/RX are logic signals. A physical CAN bus needs a suitable transceiver, termination and another node for acknowledgement.
- Use only appropriate low-voltage bench circuits. Check the probe and target documentation before connecting them.
