"""Read bridge information over the local SCPI socket without driving pins."""
import argparse
import socket


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5025)
    args = parser.parse_args()
    with socket.create_connection(("127.0.0.1", args.port), timeout=10) as connection:
        with connection.makefile("rwb") as stream:
            for command in ("*IDN?", "SYST:INFO?", "SYST:ERR?"):
                stream.write((command + "\n").encode("ascii"))
                stream.flush()
                response = stream.readline()
                if not response:
                    raise RuntimeError("Server disconnected")
                print(command, response.decode("ascii").strip())


if __name__ == "__main__":
    main()
