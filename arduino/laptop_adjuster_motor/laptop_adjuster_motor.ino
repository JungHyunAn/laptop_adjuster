/*
  Laptop Eye-Line Height/Tilt Adjuster Servo Controller

  Board: ESP/Nano-style Arduino-compatible controller
  Actuators: two positional servos

  User wiring note:
    D9 -> height servo signal
    D8 -> tilt servo signal

  IMPORTANT:
    MG996R servos can draw high current, often far more than a controller pin
    can safely provide. The recommended wiring is:
      - Height servo signal -> D9
      - Tilt servo signal   -> D8
      - Servo VCC    -> external 5 V to 6 V supply
      - Servo GND    -> external supply GND
      - Controller GND and external supply GND connected together

  Serial protocol:
    H - print help
    P - ping connection, replies PONG
    U - step height servo up
    D - step height servo down
    L - step tilt servo left
    R - step tilt servo right
    S - stop stepping and hold current angles
    T - short self-test sweep
    C - center both servos
    A<angle> - set absolute height angle, clamped to 10..45
    B<angle> - set absolute tilt angle, clamped to 30..90
    X<step> - set jog step size in degrees, for example X1
*/

#if defined(ARDUINO_ARCH_ESP32)
  #include <ESP32Servo.h>
#else
  #include <Servo.h>
#endif

const int HEIGHT_SERVO_SIGNAL_PIN = 9;
const int TILT_SERVO_SIGNAL_PIN = 8;
const int STATUS_LED_PIN = LED_BUILTIN;

const int HEIGHT_HIGHEST_ANGLE = 10;
const int HEIGHT_LOWEST_ANGLE = 45;
const int HEIGHT_CENTER_ANGLE = (HEIGHT_HIGHEST_ANGLE + HEIGHT_LOWEST_ANGLE) / 2;
const int TILT_HIGHEST_ANGLE = 30;
const int TILT_LOWEST_ANGLE = 90;
const int TILT_CENTER_ANGLE = (TILT_HIGHEST_ANGLE + TILT_LOWEST_ANGLE) / 2;
const int SERVO_DEFAULT_STEP_DEGREES = 1;
const unsigned long SERVO_STEP_INTERVAL_MS = 60;
const unsigned long COMMAND_TIMEOUT_MS = 200;

Servo heightServo;
Servo tiltServo;

char activeCommand = 'S';
int heightAngle = HEIGHT_CENTER_ANGLE;
int tiltAngle = TILT_CENTER_ANGLE;
int servoStepDegrees = SERVO_DEFAULT_STEP_DEGREES;
unsigned long lastCommandAt = 0;
unsigned long lastStepAt = 0;

void setup() {
  Serial.begin(9600);

  pinMode(STATUS_LED_PIN, OUTPUT);

#if defined(ARDUINO_ARCH_ESP32)
  heightServo.setPeriodHertz(50);
  tiltServo.setPeriodHertz(50);
  heightServo.attach(HEIGHT_SERVO_SIGNAL_PIN, 500, 2500);
  tiltServo.attach(TILT_SERVO_SIGNAL_PIN, 500, 2500);
#else
  heightServo.attach(HEIGHT_SERVO_SIGNAL_PIN);
  tiltServo.attach(TILT_SERVO_SIGNAL_PIN);
#endif

  writeHeightServo(heightAngle);
  writeTiltServo(tiltAngle);

  Serial.println("READY laptop_adjuster_two_servo");
  printHelp();
  printState();
}

void loop() {
  while (Serial.available() > 0) {
    char command = Serial.read();
    handleCommand(command);
  }

  if (activeCommand != 'S' && millis() - lastCommandAt > COMMAND_TIMEOUT_MS) {
    activeCommand = 'S';
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.println("TIMEOUT HOLD");
    printState();
  }

  updateServoMotion();
}

void handleCommand(char command) {
  if (command == '\n' || command == '\r' || command == ' ') {
    return;
  }

  lastCommandAt = millis();

  if (command == 'H' || command == 'h') {
    printHelp();
  } else if (command == 'P' || command == 'p') {
    Serial.println("PONG");
    blinkStatus();
  } else if (command == 'U' || command == 'u') {
    activeCommand = 'U';
    digitalWrite(STATUS_LED_PIN, HIGH);
    Serial.println("ACK HEIGHT_UP");
  } else if (command == 'D' || command == 'd') {
    activeCommand = 'D';
    digitalWrite(STATUS_LED_PIN, HIGH);
    Serial.println("ACK HEIGHT_DOWN");
  } else if (command == 'L' || command == 'l') {
    activeCommand = 'L';
    digitalWrite(STATUS_LED_PIN, HIGH);
    Serial.println("ACK TILT_LEFT");
  } else if (command == 'R' || command == 'r') {
    activeCommand = 'R';
    digitalWrite(STATUS_LED_PIN, HIGH);
    Serial.println("ACK TILT_RIGHT");
  } else if (command == 'S' || command == 's') {
    activeCommand = 'S';
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.println("ACK HOLD");
    printState();
  } else if (command == 'C' || command == 'c') {
    activeCommand = 'S';
    writeHeightServo(HEIGHT_CENTER_ANGLE);
    writeTiltServo(TILT_CENTER_ANGLE);
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.println("ACK CENTER");
    printState();
  } else if (command == 'A' || command == 'a') {
    int requestedAngle = Serial.parseInt();
    activeCommand = 'S';
    writeHeightServo(requestedAngle);
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.print("ACK HEIGHT_ANGLE ");
    Serial.println(requestedAngle);
    printState();
  } else if (command == 'B' || command == 'b') {
    int requestedAngle = Serial.parseInt();
    activeCommand = 'S';
    writeTiltServo(requestedAngle);
    digitalWrite(STATUS_LED_PIN, LOW);
    Serial.print("ACK TILT_ANGLE ");
    Serial.println(requestedAngle);
    printState();
  } else if (command == 'X' || command == 'x') {
    int requestedStep = Serial.parseInt();
    servoStepDegrees = constrain(requestedStep, 1, 15);
    Serial.print("ACK STEP ");
    Serial.println(servoStepDegrees);
  } else if (command == 'T' || command == 't') {
    runSelfTest();
  } else {
    Serial.print("ERR UNKNOWN ");
    Serial.println(command);
  }
}

void updateServoMotion() {
  if (activeCommand == 'S') {
    return;
  }

  if (millis() - lastStepAt < SERVO_STEP_INTERVAL_MS) {
    return;
  }

  lastStepAt = millis();

  if (activeCommand == 'U') {
    writeHeightServo(heightAngle - servoStepDegrees);
  } else if (activeCommand == 'D') {
    writeHeightServo(heightAngle + servoStepDegrees);
  } else if (activeCommand == 'L') {
    writeTiltServo(tiltAngle - servoStepDegrees);
  } else if (activeCommand == 'R') {
    writeTiltServo(tiltAngle + servoStepDegrees);
  }
}

void writeHeightServo(int angle) {
  heightAngle = constrain(angle, HEIGHT_HIGHEST_ANGLE, HEIGHT_LOWEST_ANGLE);
  heightServo.write(heightAngle);
}

void writeTiltServo(int angle) {
  tiltAngle = constrain(angle, TILT_HIGHEST_ANGLE, TILT_LOWEST_ANGLE);
  tiltServo.write(tiltAngle);
}

void printHelp() {
  Serial.println("Commands: H=help P=ping U/D=height L/R=tilt S=hold C=center A10..45=height B30..90=tilt X<step>=step T=self-test");
}

void printState() {
  Serial.print("HEIGHT ");
  Serial.println(heightAngle);
  Serial.print("TILT ");
  Serial.println(tiltAngle);
  Serial.print("STEP ");
  Serial.println(servoStepDegrees);
  Serial.println("HEIGHT_RANGE highest=10 lowest=45");
  Serial.println("TILT_RANGE highest=30 lowest=90");
}

void runSelfTest() {
  activeCommand = 'S';
  digitalWrite(STATUS_LED_PIN, HIGH);
  Serial.println("TEST START");

  writeHeightServo(HEIGHT_CENTER_ANGLE);
  writeTiltServo(TILT_CENTER_ANGLE);
  Serial.println("TEST CENTER");
  delay(500);

  writeHeightServo(HEIGHT_HIGHEST_ANGLE);
  Serial.println("TEST HEIGHT_HIGHEST");
  delay(800);

  writeHeightServo(HEIGHT_LOWEST_ANGLE);
  Serial.println("TEST HEIGHT_LOWEST");
  delay(500);

  writeHeightServo(HEIGHT_CENTER_ANGLE);
  writeTiltServo(TILT_HIGHEST_ANGLE);
  Serial.println("TEST TILT_HIGHEST");
  delay(800);

  writeTiltServo(TILT_LOWEST_ANGLE);
  Serial.println("TEST TILT_LOWEST");
  delay(800);

  writeHeightServo(HEIGHT_CENTER_ANGLE);
  writeTiltServo(TILT_CENTER_ANGLE);
  Serial.println("TEST DONE");
  printState();
  digitalWrite(STATUS_LED_PIN, LOW);
}

void blinkStatus() {
  digitalWrite(STATUS_LED_PIN, HIGH);
  delay(80);
  digitalWrite(STATUS_LED_PIN, LOW);
}
