# Contributing

Run the standard-library tests and simulated integration checks listed in [Validation](docs/VALIDATION.md). Include a focused test for behavior changes. Keep changes compatible with both MCP and SCPI where they share an operation.

For hardware reports, describe the connector, voltage, requested settings, observed result and verification method. Remove device identifiers, personal paths, credentials and private target data. Never include vendor DLLs, firmware images or proprietary documents in a contribution.

Electrical tests should state the required wiring and cleanup behavior. Do not run a test that drives pins without confirming the connected circuit.
