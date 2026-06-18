# Laptop Eye-Line Height Adjuster

Modular prototype for a laptop stand that uses the laptop camera to detect the user's eye line, lets the user set a target eye height, and sends commands to Arduino-controlled height and tilt servos.

## Project Layout

- `src/laptop_adjuster/perception.py` - camera capture, Face Landmarker/Face Mesh detection, video annotation
- `src/laptop_adjuster/ui.py` - Tkinter user interface with video, eye line, current height, and Set button
- `src/laptop_adjuster/control.py` - compares target eye height and current eye height
- `src/laptop_adjuster/arduino_interface.py` - serial connection to Arduino
- `src/laptop_adjuster/app.py` - application entry point
- `arduino/laptop_adjuster_motor/laptop_adjuster_motor.ino` - Arduino motor controller sketch

## Laptop Camera Connection

Most built-in laptop cameras do not require a serial port. OpenCV connects to them by index:

- `camera_index=0` usually means the built-in laptop camera.
- `camera_index=1`, `2`, etc. may select an external USB webcam.
- For an IP camera, replace the camera index with the camera stream URL in code.

The Arduino does require a serial port, for example `COM3` on Windows or `/dev/ttyACM0` on Linux.

## Install

```bash
conda env create -f environment.yml
conda activate laptop-adjuster
pip install -e . --no-deps
```

## Run

```bash
laptop-adjuster --camera 0 --arduino-port COM3
```

## Perception + UI Testbench

Use this first to check the laptop camera video, face detection box, horizontal eye line, current eye height, approximate face orientation, and Set button without sending anything to Arduino:

```bash
laptop-adjuster-testbench --camera 0
```

The testbench uses the MediaPipe Face Landmarker Tasks API when `models/face_landmarker.task` is present. This gives 3D landmarks and facial transformation matrices for better position/orientation tracking. If the model is unavailable, it falls back to MediaPipe Face Mesh, then to the older Haar cascade detector.

To use a different Face Landmarker model:

```bash
laptop-adjuster-testbench --camera 0 --face-landmarker-model path/to/face_landmarker.task
```

The eye-line and head-pose values are temporally smoothed by default. Tune the filter with:

```bash
laptop-adjuster-testbench --camera 0 --smoothing-alpha 0.2
```

Lower values are smoother but slower to react. `1.0` disables smoothing.

You can also run it as a Python module:

```bash
python -m laptop_adjuster.testbench_perception_ui --camera 0
```

## Arduino Protocol

Upload [laptop_adjuster_motor.ino](arduino/laptop_adjuster_motor/laptop_adjuster_motor.ino) to the ESP/Nano controller.

Current actuator setup:

- Height motor signal -> `D9`
- Tilt motor signal -> `D8`
- Motor VCC -> external 5 V to 6 V servo power supply
- Motor GND -> external servo power supply GND
- Controller GND -> same external supply GND

Do not power MG996R-class motors directly from controller GPIO pins; they can draw too much current.

Hardcoded calibrated ranges:

- Height: `10` = highest point, `35` = lowest point
- Tilt: `30` = highest point, `90` = lowest point

The Arduino sketch supports:

- `H` - print help
- `P` - ping connection, replies `PONG`
- `U` - step height motor up
- `D` - step height motor down
- `L` - step tilt motor left
- `R` - step tilt motor right
- `S` - hold current motor angles
- `C` - center both motors
- `T` - run short two-motor self-test
- `A<angle>` - set absolute height angle, clamped to `10..35`
- `B<angle>` - set absolute tilt angle, clamped to `30..90`
- `X<step>` - set jog step size in degrees, for example `X1`

Current calibrated centers are height `22` and tilt `60`.

From the laptop, first test connection only:

```bash
laptop-adjuster-arduino-test --port COM3 --skip-motion
```

Then test a short controlled movement:

```bash
laptop-adjuster-arduino-test --port COM3 --move-seconds 0.6
```

Or ask Arduino to run its built-in self-test:

```bash
laptop-adjuster-arduino-test --port COM3 --arduino-self-test
```

For manual servo jogging from the laptop:

```bash
laptop-adjuster-arduino-jog --port COM3
```

Then press `u`, `d`, `l`, `r`, `s`, `c`, `t`, `p`, `h`, or `q`.

The jog tool now supports direct keypresses on Windows:

- `u` / `d` - nudge height motor on `D9` toward `10` / `35`
- `l` / `r` - nudge tilt motor on `D8` toward `30` / `90`
- `s` - hold both motors
- `c` - center both motors
- `q` - quit

Press `Enter` in the jog tool for typed commands such as `step 1`, `ha 10`, `ha 35`, `ta 30`, `ta 90`, `u 0.5`, or `l 0.5`.

The main Python app currently sends absolute height angle commands over serial:

- `A10` - set height motor to the highest calibrated point
- `A35` - set height motor to the lowest calibrated point
- `A<angle>` - set height motor to a calibrated target angle, clamped to `10..35`

The manual jog/test tools support `U`, `D`, `L`, `R`, `S`, `C`, `T`, `A<angle>`, `B<angle>`, and `X<step>` for bench testing.
