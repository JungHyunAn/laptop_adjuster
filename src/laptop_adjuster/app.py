import argparse

from .arduino_interface import ArduinoInterface
from .control import HeightController
from .perception import CameraPerception
from .ui import LaptopAdjusterUI


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Laptop eye-line height adjuster")
    parser.add_argument(
        "--camera",
        default="0",
        help="Camera index, usually 0 for built-in laptop camera. Use 1/2 for USB cameras.",
    )
    parser.add_argument(
        "--arduino-port",
        default=None,
        help="Arduino serial port, for example COM3 on Windows. Omit for UI-only testing.",
    )
    parser.add_argument("--baudrate", type=int, default=9600)
    parser.add_argument("--tolerance-px", type=int, default=12)
    parser.add_argument("--servo-min-angle", type=int, default=10)
    parser.add_argument("--servo-center-angle", type=int, default=22)
    parser.add_argument("--servo-max-angle", type=int, default=35)
    parser.add_argument(
        "--pixels-per-degree",
        type=float,
        default=4.0,
        help="Eye-line pixel error represented by one servo degree.",
    )
    parser.add_argument(
        "--max-step-degrees",
        type=int,
        default=2,
        help="Maximum servo angle change per UI frame.",
    )
    parser.add_argument(
        "--smoothing-alpha",
        type=float,
        default=0.35,
        help="EMA smoothing factor for eye height and head pose. Lower is smoother; 1 disables smoothing.",
    )
    parser.add_argument(
        "--face-landmarker-model",
        default=None,
        help="Path to MediaPipe Face Landmarker .task model. Defaults to models/face_landmarker.task.",
    )
    return parser.parse_args()


def normalize_camera(value: str) -> int | str:
    try:
        return int(value)
    except ValueError:
        return value


def main() -> None:
    args = parse_args()
    perception = CameraPerception(
        normalize_camera(args.camera),
        smoothing_alpha=args.smoothing_alpha,
        face_landmarker_model=args.face_landmarker_model,
    )
    controller = HeightController(
        tolerance_px=args.tolerance_px,
        min_angle=args.servo_min_angle,
        center_angle=args.servo_center_angle,
        max_angle=args.servo_max_angle,
        pixels_per_degree=args.pixels_per_degree,
        max_step_degrees=args.max_step_degrees,
    )
    arduino = ArduinoInterface(port=args.arduino_port, baudrate=args.baudrate)
    ui = LaptopAdjusterUI(perception, controller, arduino)
    ui.run()


if __name__ == "__main__":
    main()
