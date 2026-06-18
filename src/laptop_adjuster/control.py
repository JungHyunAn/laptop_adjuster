from dataclasses import dataclass
from enum import Enum


class MoveCommand(str, Enum):
    UP = "UP"
    DOWN = "DOWN"
    STOP = "STOP"


@dataclass
class ServoControlOutput:
    angle: int | None
    state: str
    error_px: int | None


@dataclass
class HeightController:
    """Converts eye-line error into an absolute servo angle command.

    Image coordinates grow downward, so a smaller y value means the user's eyes
    appear higher in the camera frame.
    """

    tolerance_px: int = 12
    min_angle: int = 10
    center_angle: int = 22
    max_angle: int = 35
    pixels_per_degree: float = 4.0
    max_step_degrees: int = 2

    def decide_move(self, target_eye_y: int | None, current_eye_y: int | None) -> MoveCommand:
        if target_eye_y is None or current_eye_y is None:
            return MoveCommand.STOP

        error = current_eye_y - target_eye_y
        if abs(error) <= self.tolerance_px:
            return MoveCommand.STOP

        # Placeholder policy:
        # - current eye line below target means lift the laptop.
        # - current eye line above target means lower the laptop.
        # Replace this with calibrated geometry after motor direction is verified.
        if error > 0:
            return MoveCommand.UP
        return MoveCommand.DOWN

    def decide_servo_angle(
        self,
        target_eye_y: int | None,
        current_eye_y: int | None,
        current_servo_angle: int | None,
    ) -> ServoControlOutput:
        if target_eye_y is None or current_eye_y is None:
            return ServoControlOutput(
                angle=current_servo_angle,
                state="WAITING_FOR_SET",
                error_px=None,
            )

        angle = current_servo_angle if current_servo_angle is not None else self.center_angle
        error_px = current_eye_y - target_eye_y

        if abs(error_px) <= self.tolerance_px:
            return ServoControlOutput(angle=angle, state="HOLD", error_px=error_px)

        raw_delta = -error_px / self.pixels_per_degree
        delta = self._clamp(raw_delta, -self.max_step_degrees, self.max_step_degrees)
        next_angle = round(angle + delta)
        next_angle = int(self._clamp(next_angle, self.min_angle, self.max_angle))

        state = "ANGLE_UP" if delta < 0 else "ANGLE_DOWN"
        return ServoControlOutput(angle=next_angle, state=state, error_px=error_px)

    def _clamp(self, value: float, minimum: float, maximum: float) -> float:
        return max(minimum, min(maximum, value))
