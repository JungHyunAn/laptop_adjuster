import argparse
import sys
import time


HEIGHT_HIGHEST_ANGLE = 10
HEIGHT_LOWEST_ANGLE = 45
TILT_HIGHEST_ANGLE = 30
TILT_LOWEST_ANGLE = 90

KEY_COMMANDS = {
    "u": ("height up", b"U"),
    "d": ("height down", b"D"),
    "l": ("tilt left", b"L"),
    "r": ("tilt right", b"R"),
}

DIRECT_COMMANDS = {
    "s": ("hold both motors", b"S"),
    "c": ("center both motors", b"C"),
    "t": ("self-test both motors", b"T"),
    "p": ("ping", b"P"),
    "h": ("help", b"H"),
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manual two-motor Arduino jog test")
    parser.add_argument("--port", required=True, help="Arduino serial port, for example COM6")
    parser.add_argument("--baudrate", type=int, default=9600)
    parser.add_argument(
        "--tap-seconds",
        type=float,
        default=0.08,
        help="How long each keypress moves before sending hold.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    try:
        import serial
    except ImportError as exc:
        raise RuntimeError("pyserial is required for Arduino communication.") from exc

    with serial.Serial(args.port, args.baudrate, timeout=0.2) as board:
        time.sleep(2.0)
        drain_serial(board)

        print_intro(args.tap_seconds)

        try:
            if sys.platform.startswith("win"):
                run_keypress_loop(board, args.tap_seconds)
            else:
                print("Raw keypress mode is Windows-only here; using typed commands.")
                run_line_loop(board, args.tap_seconds)
        except KeyboardInterrupt:
            stop_and_drain(board)
            print("\nStopped.")


def print_intro(tap_seconds: float) -> None:
    print("Manual two-motor jog test")
    print("Height motor: D9 signal, keys u=up/highest(10) d=down/lowest(45)")
    print("Tilt motor:   D8 signal, keys l=toward highest(30) r=toward lowest(90)")
    print(f"Each keypress moves for {tap_seconds:.2f} seconds, then holds.")
    print("Other keys: s=hold c=center t=self-test p=ping h=Arduino help q=quit")
    print("Typed commands: step 1, ha 10..45, ta 30..90, u 0.5, l 0.5")
    print()


def run_keypress_loop(board, tap_seconds: float) -> None:
    import msvcrt

    print("Press keys directly; no Enter needed.")
    while True:
        drain_serial(board)
        key = msvcrt.getwch().lower()

        if key in {"\x00", "\xe0"}:
            msvcrt.getwch()
            continue

        if key in {"\r", "\n"}:
            run_line_loop(board, tap_seconds, single_command=True)
            print("Back to direct key mode.")
            continue

        if handle_key(board, key, tap_seconds):
            return


def run_line_loop(board, tap_seconds: float, single_command: bool = False) -> None:
    while True:
        command = input("> ").strip().lower()
        should_quit = handle_input(board, command, tap_seconds)
        if should_quit or single_command:
            return


def handle_key(board, key: str, tap_seconds: float) -> bool:
    if key == "q":
        stop_and_drain(board)
        print("Done.")
        return True

    if key in KEY_COMMANDS:
        label, command = KEY_COMMANDS[key]
        jog_once(board, command, label, tap_seconds)
        return False

    if key in DIRECT_COMMANDS:
        label, command = DIRECT_COMMANDS[key]
        send_direct(board, command, label)
        return False

    print("Unknown key. Use u/d/l/r/s/c/t/p/h/q, or Enter for typed commands.")
    return False


def handle_input(board, command: str, tap_seconds: float) -> bool:
    if not command:
        drain_serial(board)
        return False

    if len(command) == 1:
        return handle_key(board, command, tap_seconds)

    parts = command.split()
    action = parts[0]

    if len(parts) == 2 and action in KEY_COMMANDS:
        try:
            duration = float(parts[1])
        except ValueError:
            print("Duration must be a number, for example: u 0.5")
            return False
        label, serial_command = KEY_COMMANDS[action]
        timed_move(board, serial_command, label, duration)
        return False

    if len(parts) == 2 and action in {"x", "step"}:
        try:
            step = int(parts[1])
        except ValueError:
            print("Step must be a whole number, for example: step 1")
            return False
        send_step(board, step)
        return False

    if len(parts) == 2 and action in {"ha", "height"}:
        return send_angle_from_text(board, b"A", parts[1], "height")

    if len(parts) == 2 and action in {"ta", "tilt"}:
        return send_angle_from_text(board, b"B", parts[1], "tilt")

    print("Unknown command. Try u/d/l/r, 'u 0.5', 'step 1', 'ha 10', 'ta 30', or q.")
    return False


def send_angle_from_text(board, prefix: bytes, text: str, label: str) -> bool:
    try:
        angle = int(text)
    except ValueError:
        example = 10 if prefix == b"A" else 30
        print(f"{label.title()} angle must be a whole number, for example: {label} {example}")
        return False

    if prefix == b"A":
        send_angle(board, prefix, angle, HEIGHT_HIGHEST_ANGLE, HEIGHT_LOWEST_ANGLE)
    else:
        send_angle(board, prefix, angle, TILT_HIGHEST_ANGLE, TILT_LOWEST_ANGLE)
    return False


def jog_once(board, command: bytes, label: str, tap_seconds: float) -> None:
    duration = max(0.01, min(tap_seconds, 2.0))
    print(f"Jog {label}")
    board.write(command)
    board.flush()
    time.sleep(duration)
    stop_and_drain(board)


def send_direct(board, command: bytes, label: str) -> None:
    print(label.title())
    board.write(command)
    board.flush()
    time.sleep(0.4)
    drain_serial(board)


def send_angle(board, prefix: bytes, angle: int, minimum: int, maximum: int) -> None:
    angle = max(minimum, min(angle, maximum))
    board.write(prefix + f"{angle}\n".encode("ascii"))
    board.flush()
    time.sleep(0.4)
    drain_serial(board)


def send_step(board, step: int) -> None:
    step = max(1, min(step, 15))
    board.write(f"X{step}\n".encode("ascii"))
    board.flush()
    time.sleep(0.3)
    drain_serial(board)


def timed_move(board, command: bytes, label: str, duration: float) -> None:
    duration = max(0.0, min(duration, 10.0))
    print(f"Moving {label} for {duration:.1f} seconds...")
    deadline = time.monotonic() + duration

    while time.monotonic() < deadline:
        board.write(command)
        board.flush()
        time.sleep(0.05)
        drain_serial(board)

    stop_and_drain(board)
    print("Hold.")


def stop_and_drain(board) -> None:
    board.write(b"S")
    board.flush()
    time.sleep(0.2)
    drain_serial(board)


def drain_serial(board) -> None:
    while board.in_waiting:
        line = board.readline().decode("utf-8", errors="replace").strip()
        if line:
            print(f"Arduino: {line}")


if __name__ == "__main__":
    main()
