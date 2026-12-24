# Instructions for AI contributors and operators

Read [the AI operating guide](docs/AI_GUIDE.md) before controlling hardware. Use MCP tool discovery or the [SCPI reference](docs/SCPI.md) to select supported operations.

Run the simulated tests before proposing code changes. Keep both transports consistent, document electrical side effects and preserve cleanup paths. Ask for wiring and voltage confirmation before driving connected hardware.

Do not add credentials, personal paths, device identifiers, vendor binaries or private captures to the repository. Keep the documentation applicable to any AI client.
