import tkinter as tk
from tkinter import ttk

import cv2

from .arduino_interface import ArduinoInterface
from .control import HeightController, MoveCommand, ServoControlOutput
from .perception import CameraPerception


class LaptopAdjusterUI:
    def __init__(
        self,
        perception: CameraPerception,
        controller: HeightController,
        arduino: ArduinoInterface,
        update_ms: int = 30,
    ):
        self.perception = perception
        self.controller = controller
        self.arduino = arduino
        self.update_ms = update_ms

        self.root = tk.Tk()
        self.root.title("Laptop Eye-Line Height Adjuster")
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        self.target_eye_y: int | None = None
        self.current_eye_y: int | None = None
        self.current_control = ServoControlOutput(angle=None, state="WAITING_FOR_SET", error_px=None)
        self.show_detection = tk.BooleanVar(master=self.root, value=True)

        self._build_layout()

    def run(self) -> None:
        self._update_frame()
        self.root.mainloop()

    def close(self) -> None:
        self.arduino.close()
        self.perception.release()
        self.root.destroy()

    def _build_layout(self) -> None:
        self.video_label = ttk.Label(self.root)
        self.video_label.grid(row=0, column=0, columnspan=4, sticky="nsew", padx=12, pady=12)

        self.eye_height_label = ttk.Label(self.root, text="Current eye height: --")
        self.eye_height_label.grid(row=1, column=0, sticky="w", padx=12, pady=(0, 8))

        self.target_label = ttk.Label(self.root, text="Target eye height: not set")
        self.target_label.grid(row=1, column=1, sticky="w", padx=12, pady=(0, 8))

        self.command_label = ttk.Label(self.root, text="Servo: --")
        self.command_label.grid(row=1, column=2, sticky="w", padx=12, pady=(0, 8))

        self.set_button = ttk.Button(self.root, text="Set", command=self._set_current_as_target)
        self.set_button.grid(row=1, column=3, sticky="e", padx=12, pady=(0, 8))

        self.show_detection_check = ttk.Checkbutton(
            self.root,
            text="Show video + face detection + eye line",
            variable=self.show_detection,
        )
        self.show_detection_check.grid(row=2, column=0, columnspan=4, sticky="w", padx=12, pady=(0, 12))

        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)

    def _set_current_as_target(self) -> None:
        if self.current_eye_y is None:
            return
        self.target_eye_y = self.current_eye_y
        self.target_label.configure(text=f"Target eye height: {self.target_eye_y}px")

    def _update_frame(self) -> None:
        try:
            result = self.perception.read()
            self.current_eye_y = result.detection.eye_y
            self.current_control = self.controller.decide_servo_angle(
                self.target_eye_y,
                self.current_eye_y,
                self.arduino.current_angle,
            )
            self.arduino.send_angle(self.current_control.angle)

            frame = result.annotated_frame if self.show_detection.get() else result.frame
            self._display_frame(frame)
            self._update_labels()
        except Exception as exc:
            self.command_label.configure(text=f"Error: {exc}")
            self.arduino.send(MoveCommand.STOP)

        self.root.after(self.update_ms, self._update_frame)

    def _update_labels(self) -> None:
        if self.current_eye_y is None:
            self.eye_height_label.configure(text="Current eye height: --")
        else:
            self.eye_height_label.configure(text=f"Current eye height: {self.current_eye_y}px")
        angle = "--" if self.current_control.angle is None else f"{self.current_control.angle} deg"
        error = "--" if self.current_control.error_px is None else f"{self.current_control.error_px}px"
        self.command_label.configure(
            text=f"Servo: {angle} | {self.current_control.state} | error {error}"
        )

    def _display_frame(self, frame) -> None:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        height, width = rgb.shape[:2]
        ppm = b"P6 %d %d 255 " % (width, height) + rgb.tobytes()
        image = tk.PhotoImage(data=ppm, format="PPM")
        self.video_label.configure(image=image)
        self.video_label.image = image
