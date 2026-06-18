import argparse
import time


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Arduino connection and servo test")
    parser.add_argument("--port", required=True, help="Arduino serial port, for example COM3")
    parser.add_argument("--baudrate", type=int, default=9600)
    parser.add_argument(
        "--move-seconds",
        type=float,
        default=0.8,
        help="Duration for each laptop-side motor step test.",
    )
    parser.add_argument(
        "--skip-motion",
        action="store_true",
        help="Only test serial connection; do not move the motors.",
    )
    parser.add_argument(
        "--arduino-self-test",
        action="store_true",
        help="Ask Arduino to run its built-in two-motor self-test.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("pyserial is required for Arduino communication.") from exc

    with serial.Serial(args.port, args.baudrate, timeout=1) as board:
        time.sleep(2.0)
        board.reset_input_buffer()

        print("Checking Arduino connection...")
        send_and_print(board, b"P", wait_seconds=0.4)

        if args.skip_motion:
            send_and_print(board, b"S", wait_seconds=0.2)
            print("Connection test done. Motion was skipped.")
            return

        if args.arduino_self_test:
            print("Running Arduino built-in self-test...")
            send_and_print(board, b"T", wait_seconds=4.5)
            return

        print("Stepping height motor up briefly...")
        send_and_print(board, b"U", wait_seconds=args.move_seconds)

        print("Holding...")
        send_and_print(board, b"S", wait_seconds=0.3)

        print("Stepping height motor down briefly...")
        send_and_print(board, b"D", wait_seconds=args.move_seconds)

        print("Holding...")
        send_and_print(board, b"S", wait_seconds=0.3)

        print("Stepping tilt motor left briefly...")
        send_and_print(board, b"L", wait_seconds=args.move_seconds)

        print("Holding...")
        send_and_print(board, b"S", wait_seconds=0.3)

        print("Stepping tilt motor right briefly...")
        send_and_print(board, b"R", wait_seconds=args.move_seconds)

        print("Holding...")
        send_and_print(board, b"S", wait_seconds=0.3)
        print("Motor test done.")


def send_and_print(board, command: bytes, wait_seconds: float) -> None:
    board.write(command)
    board.flush()
    time.sleep(wait_seconds)

    while board.in_waiting:
        line = board.readline().decode("utf-8", errors="replace").strip()
        if line:
            print(f"Arduino: {line}")


if __name__ == "__main__":
    main()
