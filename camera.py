import threading
import time

import cv2

import database
from computer_control import ComputerController
from gesture_recognition import GestureRecognizer, classify_gesture, draw_overlay


GESTURE_LABELS = {
    "move_cursor": "Move cursor",
    "scroll": "Scroll",
    "volume_up": "Volume up",
    "volume_down": "Volume down",
    "pause_resume": "Pause / resume",
    "emergency_stop": "Emergency stop",
    "click": "Click",
    "none": "No action",
}


class CameraManager:
    def __init__(self, controller):
        self.controller = controller
        self._lock = threading.RLock()
        self._capture = None
        self._thread = None
        self._stop_event = threading.Event()
        self._recognizer = None
        self._frame = None
        self._settings = {}
        self._last_config_refresh = 0
        self._last_gesture = None
        self._candidate_gesture = None
        self._candidate_count = 0
        self._no_gesture_count = 0
        self._last_action_time = {}
        self._status = {
            "running": False,
            "hands_detected": 0,
            "gesture": "No gesture",
            "confidence": None,
            "action": "—",
            "error": None,
        }

    def start(self, device_index=0):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return self.status()
            with self._lock:
                self._status["error"] = None
            capture = cv2.VideoCapture(int(device_index), cv2.CAP_DSHOW)
            if not capture.isOpened():
                capture.release()
                error = "No webcam is available. Check that the camera is connected and not in use."
                with self._lock:
                    self._status.update({"running": False, "error": error})
                raise RuntimeError(error)
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
            self._capture = capture
            self._stop_event.clear()
            try:
                self._recognizer = GestureRecognizer()
            except Exception:
                capture.release()
                self._capture = None
                raise
            self._last_gesture = None
            self._candidate_gesture = None
            self._candidate_count = 0
            self._status.update(
                {"running": True, "hands_detected": 0, "gesture": "No gesture", "error": None}
            )
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            return self.status()

    def stop(self):
        self._stop_event.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=3)
            if thread.is_alive():
                raise RuntimeError("Camera worker did not stop in time.")
        with self._lock:
            self._status.update(
                {"running": False, "hands_detected": 0, "gesture": "No gesture", "action": "—"}
            )
            self._frame = None
        return self.status()

    def status(self):
        with self._lock:
            result = dict(self._status)
        result["controller_enabled"] = self.controller.enabled
        result["controller_paused"] = self.controller.paused
        return result

    def mjpeg_frames(self):
        while True:
            with self._lock:
                frame = None if self._frame is None else self._frame.copy()
                running = self._status["running"]
            if frame is not None:
                success, encoded = cv2.imencode(".jpg", frame)
                if success:
                    yield (
                        b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                        + encoded.tobytes()
                        + b"\r\n"
                    )
            elif not running:
                time.sleep(0.1)
            else:
                time.sleep(0.03)

    def _refresh_settings(self):
        now = time.monotonic()
        if now - self._last_config_refresh >= 1:
            self._settings = {
                item["gesture_name"]: item for item in database.get_gesture_settings()
            }
            self._last_config_refresh = now

    def _run(self):
        try:
            while not self._stop_event.is_set():
                success, frame = self._capture.read()
                if not success:
                    raise RuntimeError("Could not read a frame from the webcam.")
                frame = cv2.flip(frame, 1)
                self._refresh_settings()
                observations = self._recognizer.process(frame)
                self._recognizer.draw(frame, observations)
                self._process_observation(observations)
                state = self.status()
                if state["gesture"] != "No gesture":
                    draw_overlay(frame, state["gesture"], state["confidence"])
                with self._lock:
                    self._frame = frame
        except Exception as error:
            with self._lock:
                self._status["error"] = str(error)
        finally:
            if self._recognizer:
                self._recognizer.close()
                self._recognizer = None
            if self._capture:
                self._capture.release()
                self._capture = None
            with self._lock:
                self._status["running"] = False

    def _process_observation(self, observations):
        if not observations:
            self._candidate_gesture = None
            self._candidate_count = 0
            self._no_gesture_count += 1
            if self._no_gesture_count >= 5:
                self._last_gesture = None
            with self._lock:
                self._status["hands_detected"] = 0
                self._status["gesture"] = "No gesture"
                self._status["confidence"] = None
                self._status["action"] = "—"
            return

        observation = observations[0]
        gesture = classify_gesture(observation["landmarks"], observation["hand"])
        settings = self._settings.get(gesture, {}) if gesture else {}
        sensitivity = settings.get("sensitivity", 1.0)
        gesture = classify_gesture(
            observation["landmarks"], observation["hand"], sensitivity
        )
        if gesture and not self._settings.get(gesture, {}).get("enabled", True):
            gesture = None

        with self._lock:
            self._status["hands_detected"] = len(observations)
        if not gesture:
            self._candidate_gesture = None
            self._candidate_count = 0
            self._no_gesture_count += 1
            if self._no_gesture_count >= 5:
                self._last_gesture = None
            with self._lock:
                self._status["gesture"] = "Unrecognized gesture"
                self._status["confidence"] = None
                self._status["action"] = "—"
            return

        self._no_gesture_count = 0
        if self._candidate_gesture == gesture:
            self._candidate_count += 1
        else:
            self._candidate_gesture = gesture
            self._candidate_count = 1
        if self._candidate_count < 3:
            return

        config = self._settings.get(gesture, {})
        action = config.get("action", "none")
        now = time.monotonic()
        cooldown = config.get("cooldown_ms", 500) / 1000.0
        last_action = self._last_action_time.get(gesture, 0)
        is_transition = gesture != self._last_gesture
        action_status = "controller_disabled"
        if action in ("move_cursor", "scroll"):
            if now - last_action >= 0.05:
                action_status = self.controller.execute(action, observation["landmarks"])
                self._last_action_time[gesture] = now
        elif action in ("pause_resume", "emergency_stop"):
            if is_transition and now - last_action >= cooldown:
                action_status = self.controller.execute(action, observation["landmarks"])
                self._last_action_time[gesture] = now
        elif action != "none" and now - last_action >= cooldown:
            action_status = self.controller.execute(action, observation["landmarks"])
            self._last_action_time[gesture] = now
        elif action == "none":
            action_status = "no_action"

        if is_transition or (
            action_status == "action_executed" and action in ("click", "volume_up", "volume_down")
        ):
            database.add_history(
                gesture, GESTURE_LABELS.get(action, action), action_status
            )
        self._last_gesture = gesture
        with self._lock:
            self._status["gesture"] = gesture
            self._status["confidence"] = None
            self._status["action"] = GESTURE_LABELS.get(action, action)
