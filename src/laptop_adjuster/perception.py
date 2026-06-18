from dataclasses import dataclass
from pathlib import Path
import sys
import math
import time

import cv2
import numpy as np


@dataclass
class FaceOrientation:
    yaw_deg: float | None
    pitch_deg: float | None
    roll_deg: float | None
    rotation_vector: np.ndarray | None = None
    translation_vector: np.ndarray | None = None
    camera_matrix: np.ndarray | None = None
    transformation_matrix: np.ndarray | None = None


@dataclass
class EyeDetection:
    eye_y: int | None
    face_box: tuple[int, int, int, int] | None
    eye_boxes: list[tuple[int, int, int, int]]
    orientation: FaceOrientation | None
    landmarks: list[tuple[int, int]]


@dataclass
class PerceptionResult:
    frame: np.ndarray
    annotated_frame: np.ndarray
    detection: EyeDetection


class CameraPerception:
    """Captures laptop camera frames and estimates the user's horizontal eye line.

    Camera connection note:
    - Built-in laptop camera: camera_index=0 in most systems.
    - External USB camera: try camera_index=1, 2, ...
    - IP camera: use a stream URL instead of an integer index.
    """

    def __init__(
        self,
        camera_index: int | str = 0,
        smoothing_alpha: float = 0.35,
        face_landmarker_model: str | Path | None = None,
    ):
        self.camera_index = camera_index
        self.smoothing_alpha = self._clamp_smoothing_alpha(smoothing_alpha)
        self._smoothed_detection: EyeDetection | None = None
        self._start_time = time.monotonic()
        self.capture = cv2.VideoCapture(camera_index)
        if not self.capture.isOpened():
            raise RuntimeError(
                f"Could not open camera {camera_index!r}. "
                "Try camera index 0 for the built-in webcam or 1/2 for USB cameras."
            )

        self.face_landmarker_model = self._resolve_face_landmarker_model(
            face_landmarker_model
        )
        self.face_landmarker = self._create_face_landmarker()
        self.face_mesh = self._create_face_mesh()
        self.face_cascade = self._load_cascade_or_none("haarcascade_frontalface_default.xml")
        self.eye_cascade = self._load_cascade_or_none("haarcascade_eye.xml")

    def read(self) -> PerceptionResult:
        ok, frame = self.capture.read()
        if not ok:
            raise RuntimeError("Could not read a frame from the camera.")

        detection = self._smooth_detection(self._detect_eye_line(frame))
        annotated = self._annotate(frame.copy(), detection)
        return PerceptionResult(frame=frame, annotated_frame=annotated, detection=detection)

    def release(self) -> None:
        self.capture.release()
        if self.face_landmarker is not None:
            self.face_landmarker.close()
        if self.face_mesh is not None:
            self.face_mesh.close()

    def _resolve_face_landmarker_model(
        self, model_path: str | Path | None
    ) -> Path | None:
        if model_path is not None:
            path = Path(model_path)
            return path if path.exists() else None

        project_root = Path(__file__).resolve().parents[2]
        default_path = project_root / "models" / "face_landmarker.task"
        return default_path if default_path.exists() else None

    def _create_face_landmarker(self):
        if self.face_landmarker_model is None:
            return None

        try:
            from mediapipe.tasks import python
            from mediapipe.tasks.python import vision
        except ImportError:
            return None

        options = vision.FaceLandmarkerOptions(
            base_options=python.BaseOptions(
                model_asset_path=str(self.face_landmarker_model)
            ),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_facial_transformation_matrixes=True,
        )
        return vision.FaceLandmarker.create_from_options(options)

    def _create_face_mesh(self):
        try:
            import mediapipe as mp
        except ImportError:
            return None

        return mp.solutions.face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )

    def _load_cascade_or_none(self, filename: str) -> cv2.CascadeClassifier | None:
        try:
            return self._load_cascade(filename)
        except RuntimeError:
            return None

    def _clamp_smoothing_alpha(self, value: float) -> float:
        return max(0.01, min(1.0, value))

    def _load_cascade(self, filename: str) -> cv2.CascadeClassifier:
        for directory in self._cascade_directories():
            cascade_path = directory / filename
            if not cascade_path.exists():
                continue

            cascade = cv2.CascadeClassifier(str(cascade_path))
            if not cascade.empty():
                return cascade

        searched = ", ".join(str(path) for path in self._cascade_directories())
        raise RuntimeError(f"Could not load {filename}. Searched: {searched}")

    def _cascade_directories(self) -> list[Path]:
        directories: list[Path] = []

        if hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
            directories.append(Path(cv2.data.haarcascades))

        prefix = Path(sys.prefix)
        directories.extend(
            [
                prefix / "Library" / "etc" / "haarcascades",
                prefix / "share" / "opencv4" / "haarcascades",
                prefix / "share" / "opencv" / "haarcascades",
            ]
        )

        return directories

    def _detect_eye_line(self, frame: np.ndarray) -> EyeDetection:
        if self.face_landmarker is not None:
            detection = self._detect_with_face_landmarker(frame)
            if detection.face_box is not None:
                return detection

        if self.face_mesh is not None:
            detection = self._detect_with_face_mesh(frame)
            if detection.face_box is not None:
                return detection

        return self._detect_with_haar(frame)

    def _detect_with_face_landmarker(self, frame: np.ndarray) -> EyeDetection:
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        import mediapipe as mp

        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp_ms = int((time.monotonic() - self._start_time) * 1000)
        result = self.face_landmarker.detect_for_video(mp_image, timestamp_ms)

        if not result.face_landmarks:
            return EyeDetection(
                eye_y=None,
                face_box=None,
                eye_boxes=[],
                orientation=None,
                landmarks=[],
            )

        landmarks = result.face_landmarks[0]
        points = [
            (int(landmark.x * width), int(landmark.y * height))
            for landmark in landmarks
        ]

        transformation_matrix = None
        if result.facial_transformation_matrixes:
            transformation_matrix = np.array(
                result.facial_transformation_matrixes[0], dtype=np.float64
            )

        return self._detection_from_landmark_points(
            points,
            width,
            height,
            transformation_matrix=transformation_matrix,
        )

    def _smooth_detection(self, detection: EyeDetection) -> EyeDetection:
        if detection.face_box is None:
            self._smoothed_detection = None
            return detection

        previous = self._smoothed_detection
        if previous is None or previous.face_box is None:
            self._smoothed_detection = detection
            return detection

        smoothed = EyeDetection(
            eye_y=self._smooth_optional_int(previous.eye_y, detection.eye_y),
            face_box=self._smooth_box(previous.face_box, detection.face_box),
            eye_boxes=self._smooth_box_list(previous.eye_boxes, detection.eye_boxes),
            orientation=self._smooth_orientation(previous.orientation, detection.orientation),
            landmarks=self._smooth_landmarks(previous.landmarks, detection.landmarks),
        )
        self._smoothed_detection = smoothed
        return smoothed

    def _smooth_optional_int(self, previous: int | None, current: int | None) -> int | None:
        if previous is None or current is None:
            return current
        return int(round(self._smooth_scalar(float(previous), float(current))))

    def _smooth_scalar(self, previous: float, current: float) -> float:
        alpha = self.smoothing_alpha
        return previous * (1.0 - alpha) + current * alpha

    def _smooth_box(
        self,
        previous: tuple[int, int, int, int],
        current: tuple[int, int, int, int],
    ) -> tuple[int, int, int, int]:
        return tuple(
            int(round(self._smooth_scalar(float(old), float(new))))
            for old, new in zip(previous, current)
        )

    def _smooth_box_list(
        self,
        previous: list[tuple[int, int, int, int]],
        current: list[tuple[int, int, int, int]],
    ) -> list[tuple[int, int, int, int]]:
        if len(previous) != len(current):
            return current
        return [self._smooth_box(old, new) for old, new in zip(previous, current)]

    def _smooth_optional_float(
        self, previous: float | None, current: float | None
    ) -> float | None:
        if previous is None or current is None:
            return current
        return self._smooth_scalar(previous, current)

    def _smooth_array(
        self, previous: np.ndarray | None, current: np.ndarray | None
    ) -> np.ndarray | None:
        if previous is None or current is None:
            return current
        if previous.shape != current.shape:
            return current
        alpha = self.smoothing_alpha
        return previous * (1.0 - alpha) + current * alpha

    def _smooth_orientation(
        self,
        previous: FaceOrientation | None,
        current: FaceOrientation | None,
    ) -> FaceOrientation | None:
        if previous is None or current is None:
            return current

        return FaceOrientation(
            yaw_deg=self._smooth_optional_float(previous.yaw_deg, current.yaw_deg),
            pitch_deg=self._smooth_optional_float(previous.pitch_deg, current.pitch_deg),
            roll_deg=self._smooth_optional_float(previous.roll_deg, current.roll_deg),
            rotation_vector=self._smooth_array(
                previous.rotation_vector, current.rotation_vector
            ),
            translation_vector=self._smooth_array(
                previous.translation_vector, current.translation_vector
            ),
            camera_matrix=current.camera_matrix,
            transformation_matrix=self._smooth_array(
                previous.transformation_matrix, current.transformation_matrix
            ),
        )

    def _smooth_landmarks(
        self,
        previous: list[tuple[int, int]],
        current: list[tuple[int, int]],
    ) -> list[tuple[int, int]]:
        if len(previous) != len(current):
            return current

        return [
            (
                int(round(self._smooth_scalar(float(old_x), float(new_x)))),
                int(round(self._smooth_scalar(float(old_y), float(new_y)))),
            )
            for (old_x, old_y), (new_x, new_y) in zip(previous, current)
        ]

    def _detect_with_face_mesh(self, frame: np.ndarray) -> EyeDetection:
        height, width = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        results = self.face_mesh.process(rgb)

        if not results.multi_face_landmarks:
            return EyeDetection(
                eye_y=None,
                face_box=None,
                eye_boxes=[],
                orientation=None,
                landmarks=[],
            )

        face_landmarks = results.multi_face_landmarks[0]
        points = [
            (int(landmark.x * width), int(landmark.y * height))
            for landmark in face_landmarks.landmark
        ]

        return self._detection_from_landmark_points(points, width, height)

    def _detection_from_landmark_points(
        self,
        points: list[tuple[int, int]],
        width: int,
        height: int,
        transformation_matrix: np.ndarray | None = None,
    ) -> EyeDetection:
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        x_min = max(0, min(xs))
        y_min = max(0, min(ys))
        x_max = min(width - 1, max(xs))
        y_max = min(height - 1, max(ys))
        face_box = (x_min, y_min, x_max - x_min, y_max - y_min)

        eye_indices = [33, 133, 159, 263, 362, 386]
        eye_y = int(sum(points[index][1] for index in eye_indices) / len(eye_indices))
        eye_boxes = [
            self._box_from_landmarks(points, [33, 133, 159, 145]),
            self._box_from_landmarks(points, [263, 362, 386, 374]),
        ]

        orientation = self._estimate_pose_from_landmarks(points, width, height)
        if transformation_matrix is not None:
            orientation = self._orientation_from_transformation_matrix(
                transformation_matrix,
                fallback=orientation,
            )
        return EyeDetection(
            eye_y=eye_y,
            face_box=face_box,
            eye_boxes=eye_boxes,
            orientation=orientation,
            landmarks=points,
        )

    def _orientation_from_transformation_matrix(
        self,
        matrix: np.ndarray,
        fallback: FaceOrientation,
    ) -> FaceOrientation:
        if matrix.shape != (4, 4):
            return fallback

        rotation_matrix = matrix[:3, :3]
        angles, *_ = cv2.RQDecomp3x3(rotation_matrix)
        pitch_deg, yaw_deg, roll_deg = [float(angle) for angle in angles]

        return FaceOrientation(
            yaw_deg=yaw_deg,
            pitch_deg=pitch_deg,
            roll_deg=roll_deg,
            rotation_vector=fallback.rotation_vector,
            translation_vector=fallback.translation_vector,
            camera_matrix=fallback.camera_matrix,
            transformation_matrix=matrix,
        )

    def _detect_with_haar(self, frame: np.ndarray) -> EyeDetection:
        if self.face_cascade is None or self.eye_cascade is None:
            return EyeDetection(
                eye_y=None,
                face_box=None,
                eye_boxes=[],
                orientation=None,
                landmarks=[],
            )

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = self.face_cascade.detectMultiScale(
            gray,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(80, 80),
        )

        if len(faces) == 0:
            return EyeDetection(
                eye_y=None,
                face_box=None,
                eye_boxes=[],
                orientation=None,
                landmarks=[],
            )

        face = max(faces, key=lambda box: box[2] * box[3])
        x, y, w, h = [int(v) for v in face]
        upper_face_gray = gray[y : y + h // 2, x : x + w]
        eyes = self.eye_cascade.detectMultiScale(
            upper_face_gray,
            scaleFactor=1.1,
            minNeighbors=6,
            minSize=(20, 20),
        )

        eye_boxes: list[tuple[int, int, int, int]] = []
        eye_centers_y: list[int] = []
        for ex, ey, ew, eh in eyes[:2]:
            absolute_box = (int(x + ex), int(y + ey), int(ew), int(eh))
            eye_boxes.append(absolute_box)
            eye_centers_y.append(int(y + ey + eh / 2))

        if eye_centers_y:
            eye_y = int(sum(eye_centers_y) / len(eye_centers_y))
        else:
            # Fallback estimate when the face is found but eyes are not stable.
            eye_y = int(y + h * 0.38)

        orientation = self._estimate_orientation((x, y, w, h), eye_boxes, eye_y)
        return EyeDetection(
            eye_y=eye_y,
            face_box=(x, y, w, h),
            eye_boxes=eye_boxes,
            orientation=orientation,
            landmarks=[],
        )

    def _box_from_landmarks(
        self, points: list[tuple[int, int]], indices: list[int], padding: int = 6
    ) -> tuple[int, int, int, int]:
        selected = [points[index] for index in indices]
        xs = [point[0] for point in selected]
        ys = [point[1] for point in selected]
        x_min = min(xs) - padding
        y_min = min(ys) - padding
        x_max = max(xs) + padding
        y_max = max(ys) + padding
        return (x_min, y_min, x_max - x_min, y_max - y_min)

    def _estimate_pose_from_landmarks(
        self, points: list[tuple[int, int]], width: int, height: int
    ) -> FaceOrientation:
        image_points = np.array(
            [
                points[1],    # nose tip
                points[152],  # chin
                points[33],   # right eye outer corner
                points[263],  # left eye outer corner
                points[61],   # right mouth corner
                points[291],  # left mouth corner
            ],
            dtype=np.float64,
        )

        model_points = np.array(
            [
                (0.0, 0.0, 0.0),
                (0.0, -63.6, -12.5),
                (-43.3, 32.7, -26.0),
                (43.3, 32.7, -26.0),
                (-28.9, -28.9, -24.1),
                (28.9, -28.9, -24.1),
            ],
            dtype=np.float64,
        )

        focal_length = width
        camera_matrix = np.array(
            [
                [focal_length, 0, width / 2],
                [0, focal_length, height / 2],
                [0, 0, 1],
            ],
            dtype=np.float64,
        )
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)

        ok, rotation_vector, translation_vector = cv2.solvePnP(
            model_points,
            image_points,
            camera_matrix,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not ok:
            return FaceOrientation(yaw_deg=None, pitch_deg=None, roll_deg=None)

        rotation_matrix, _ = cv2.Rodrigues(rotation_vector)
        angles, *_ = cv2.RQDecomp3x3(rotation_matrix)
        pitch_deg, yaw_deg, roll_deg = [float(angle) for angle in angles]

        return FaceOrientation(
            yaw_deg=yaw_deg,
            pitch_deg=pitch_deg,
            roll_deg=roll_deg,
            rotation_vector=rotation_vector,
            translation_vector=translation_vector,
            camera_matrix=camera_matrix,
        )

    def _estimate_orientation(
        self,
        face_box: tuple[int, int, int, int],
        eye_boxes: list[tuple[int, int, int, int]],
        eye_y: int | None,
    ) -> FaceOrientation:
        x, y, w, h = face_box
        face_center_x = x + w / 2

        roll_deg: float | None = None
        yaw_deg: float | None = None
        pitch_deg: float | None = None

        if len(eye_boxes) >= 2:
            eye_centers = sorted(
                [
                    (ex + ew / 2, ey + eh / 2)
                    for ex, ey, ew, eh in eye_boxes[:2]
                ],
                key=lambda center: center[0],
            )
            left_eye, right_eye = eye_centers
            roll_deg = math.degrees(
                math.atan2(right_eye[1] - left_eye[1], right_eye[0] - left_eye[0])
            )

            eye_center_x = (left_eye[0] + right_eye[0]) / 2
            # Approximate yaw: positive means looking/turning to the user's right.
            yaw_deg = max(-35.0, min(35.0, ((eye_center_x - face_center_x) / w) * 70.0))

        if eye_y is not None:
            normalized_eye_y = (eye_y - y) / h
            # Approximate pitch: positive means the face appears tilted upward.
            pitch_deg = max(-30.0, min(30.0, (0.38 - normalized_eye_y) * 120.0))

        return FaceOrientation(yaw_deg=yaw_deg, pitch_deg=pitch_deg, roll_deg=roll_deg)

    def _annotate(self, frame: np.ndarray, detection: EyeDetection) -> np.ndarray:
        height, width = frame.shape[:2]

        if detection.face_box is not None:
            x, y, w, h = detection.face_box
            cv2.rectangle(frame, (x, y), (x + w, y + h), (80, 220, 80), 2)

        for x, y, w, h in detection.eye_boxes:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 190, 80), 2)

        self._annotate_landmarks(frame, detection)

        if detection.eye_y is not None:
            y = detection.eye_y
            cv2.line(frame, (0, y), (width, y), (80, 180, 255), 2)
            cv2.putText(
                frame,
                f"Eye height: {y}px",
                (12, max(28, y - 12)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (80, 180, 255),
                2,
                cv2.LINE_AA,
            )
            self._annotate_orientation(frame, detection)
        else:
            cv2.putText(
                frame,
                "No face detected",
                (12, height - 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (80, 80, 255),
                2,
                cv2.LINE_AA,
            )

        return frame

    def _annotate_landmarks(self, frame: np.ndarray, detection: EyeDetection) -> None:
        for index in [1, 33, 61, 133, 152, 263, 291, 362]:
            if index >= len(detection.landmarks):
                continue
            x, y = detection.landmarks[index]
            cv2.circle(frame, (x, y), 2, (180, 120, 255), -1)

    def _annotate_orientation(self, frame: np.ndarray, detection: EyeDetection) -> None:
        if detection.face_box is None or detection.orientation is None:
            return

        x, y, _w, h = detection.face_box
        orientation = detection.orientation

        def format_angle(label: str, value: float | None) -> str:
            if value is None:
                return f"{label}: --"
            return f"{label}: {value:+.1f} deg"

        lines = [
            format_angle("Yaw", orientation.yaw_deg),
            format_angle("Pitch", orientation.pitch_deg),
            format_angle("Roll", orientation.roll_deg),
        ]

        text_x = x
        text_y = y + h + 24
        for index, line in enumerate(lines):
            cv2.putText(
                frame,
                line,
                (text_x, text_y + index * 24),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (220, 220, 220),
                2,
                cv2.LINE_AA,
            )

        if (
            orientation.rotation_vector is not None
            and orientation.translation_vector is not None
            and orientation.camera_matrix is not None
        ):
            self._annotate_pose_axes(frame, orientation)

    def _annotate_pose_axes(self, frame: np.ndarray, orientation: FaceOrientation) -> None:
        axis_points = np.array(
            [
                (0.0, 0.0, 0.0),
                (45.0, 0.0, 0.0),
                (0.0, 45.0, 0.0),
                (0.0, 0.0, 45.0),
            ],
            dtype=np.float64,
        )
        projected, _ = cv2.projectPoints(
            axis_points,
            orientation.rotation_vector,
            orientation.translation_vector,
            orientation.camera_matrix,
            np.zeros((4, 1), dtype=np.float64),
        )
        origin, x_axis, y_axis, z_axis = projected.reshape(-1, 2).astype(int)
        origin_tuple = tuple(origin)

        cv2.line(frame, origin_tuple, tuple(x_axis), (80, 80, 255), 2)
        cv2.line(frame, origin_tuple, tuple(y_axis), (80, 255, 80), 2)
        cv2.line(frame, origin_tuple, tuple(z_axis), (255, 80, 80), 2)
