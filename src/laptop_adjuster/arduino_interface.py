from __future__ import annotations

from dataclasses import dataclass
import time

from .control import MoveCommand


HEIGHT_HIGHEST_ANGLE = 10
HEIGHT_LOWEST_ANGLE = 35
TILT_HIGHEST_ANGLE = 30
TILT_LOWEST_ANGLE = 90

SERIAL_COMMANDS = {
    MoveCommand.UP: b"U",
    MoveCommand.DOWN: b"D",
    MoveCommand.STOP: b"S",
}


@dataclass
class ArduinoInterface:
    port: str | None = None
    baudrate: int = 9600
    enabled: bool = True
    heartbeat_seconds: float = 0.4

    def __post_init__(self) -> None:
        self._serial = None
        self._last_command: MoveCommand | None = None
        self.current_angle: int | None = None
        self.current_tilt_angle: int | None = None
        self._last_angle_sent: int | None = None
        self._last_tilt_angle_sent: int | None = None
        self._last_sent_at = 0.0

        if not self.port:
            self.enabled = False
            return

        try:
            import serial
        except ImportError as exc:
            raise RuntimeError("pyserial is required for Arduino communication.") from exc

        self._serial = serial.Serial(self.port, self.baudrate, timeout=1)

    def send(self, command: MoveCommand) -> None:
        now = time.monotonic()
        if (
            command == self._last_command
            and now - self._last_sent_at < self.heartbeat_seconds
        ):
            return

        self._last_command = command
        self._last_sent_at = now
        if not self.enabled or self._serial is None:
            return

        self._serial.write(SERIAL_COMMANDS[command])
        self._serial.flush()

    def send_angle(self, angle: int | None) -> None:
        """Send a height angle command to the D9 motor."""
        if angle is None:
            return

        angle = max(HEIGHT_HIGHEST_ANGLE, min(HEIGHT_LOWEST_ANGLE, int(angle)))
        now = time.monotonic()
        if (
            angle == self._last_angle_sent
            and now - self._last_sent_at < self.heartbeat_seconds
        ):
            return

        self.current_angle = angle
        self._last_angle_sent = angle
        self._last_sent_at = now
        self._last_command = None
        if not self.enabled or self._serial is None:
            return

        self._serial.write(f"A{angle}\n".encode("ascii"))
        self._serial.flush()

    def send_tilt_angle(self, angle: int | None) -> None:
        """Send a tilt angle command to the D8 motor."""
        if angle is None:
            return

        angle = max(TILT_HIGHEST_ANGLE, min(TILT_LOWEST_ANGLE, int(angle)))
        now = time.monotonic()
        if (
            angle == self._last_tilt_angle_sent
            and now - self._last_sent_at < self.heartbeat_seconds
        ):
            return

        self.current_tilt_angle = angle
        self._last_tilt_angle_sent = angle
        self._last_sent_at = now
        self._last_command = None
        if not self.enabled or self._serial is None:
            return

        self._serial.write(f"B{angle}\n".encode("ascii"))
        self._serial.flush()

    def close(self) -> None:
        if self._serial is not None:
            self.send(MoveCommand.STOP)
            self._serial.close()
