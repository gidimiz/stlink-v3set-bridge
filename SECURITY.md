# Security

The SCPI server binds to the loopback address and has no authentication. Do not expose it to a network or forward its port. Any local client that can connect may operate the attached hardware.

MCP runs as a local subprocess with the permissions of its client. Treat tool calls that drive pins, write buses or transmit frames as hardware control. Confirm the wiring and use the least access needed.

Do not post credentials, private device identifiers or sensitive captures in public issues. If private vulnerability reporting is available in the repository's Security tab, use it for sensitive reports.
