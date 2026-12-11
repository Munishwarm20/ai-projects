import math
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision


MODEL_PATH = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/1/hand_landmarker.task"
)
_model_lock = threading.Lock()


def ensure_hand_model():
    if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 1_000_000:
        return MODEL_PATH
    with _model_lock:
        if MODEL_PATH.is_file() and MODEL_PATH.stat().st_size > 1_000_000:
            return MODEL_PATH
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = MODEL_PATH.with_suffix(".download")
        try:
            with urllib.request.urlopen(MODEL_URL, timeout=30) as response:
                status_code = getattr(response, "status", 200)
                if status_code != 200:
                    raise RuntimeError(
                        "MediaPipe model download returned HTTP {}.".format(status_code)
                    )
                expected_size = int(response.headers.get("Content-Length", "0"))
                downloaded_size = 0
                with temporary_path.open("wb") as model_file:
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        model_file.write(chunk)
                        downloaded_size += len(chunk)
                if downloaded_size <= 1_000_000 or (
                    expected_size and downloaded_size != expected_size
                ):
                    raise RuntimeError("The downloaded MediaPipe model is incomplete.")
            temporary_path.replace(MODEL_PATH)
        except (OSError, urllib.error.URLError) as error:
            if temporary_path.exists():
                temporary_path.unlink()
            raise RuntimeError(
                "Could not download the MediaPipe hand model. Check your internet "
                "connection and retry camera startup."
            ) from error
        except Exception:
            if temporary_path.exists():
                temporary_path.unlink()
            raise
    return MODEL_PATH


class GestureRecognizer:
    """Rule-based gesture recognition using MediaPipe Tasks hand landmarks."""

    def __init__(
        self,
        max_num_hands=2,
        detection_confidence=0.65,
        tracking_confidence=0.6,
    ):
        model_path = ensure_hand_model()
        base_options = python.BaseOptions(model_asset_path=str(model_path))
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            running_mode=vision.RunningMode.VIDEO,
            num_hands=max_num_hands,
            min_hand_detection_confidence=detection_confidence,
            min_hand_presence_confidence=detection_confidence,
            min_tracking_confidence=tracking_confidence,
        )
        self._hands = vision.HandLandmarker.create_from_options(options)
        self._connections = [
            (connection.start, connection.end)
            for connection in vision.HandLandmarksConnections.HAND_CONNECTIONS
        ]
        self._last_timestamp_ms = 0

    def process(self, frame):
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        timestamp_ms = max(
            time.monotonic_ns() // 1_000_000, self._last_timestamp_ms + 1
        )
        self._last_timestamp_ms = timestamp_ms
        result = self._hands.detect_for_video(image, timestamp_ms)
        observations = []

        if not result.hand_landmarks:
            return observations

        handedness = result.handedness or []
        for index, hand_landmarks in enumerate(result.hand_landmarks):
            hand_label = "Unknown"
            if index < len(handedness):
                hand_label = handedness[index][0].category_name
            points = [(point.x, point.y, point.z) for point in hand_landmarks]
            observations.append(
                {
                    "landmarks": points,
                    "hand": hand_label,
                    "gesture": classify_gesture(points, hand_label),
                }
            )
        return observations

    def draw(self, frame, observations):
        for observation in observations:
            points = observation["landmarks"]
            pixel_points = [
                (int(point[0] * frame.shape[1]), int(point[1] * frame.shape[0]))
                for point in points
            ]
            for start, end in self._connections:
                cv2.line(
                    frame,
                    pixel_points[start],
                    pixel_points[end],
                    (73, 158, 255),
                    2,
                )
            for point in pixel_points:
                cv2.circle(frame, point, 3, (236, 244, 255), -1)

    def close(self):
        self._hands.close()


def _distance(first, second):
    return math.sqrt(
        (first[0] - second[0]) ** 2
        + (first[1] - second[1]) ** 2
        + (first[2] - second[2]) ** 2
    )


def _finger_states(points, handedness):
    wrist = points[0]
    palm_scale = max(_distance(wrist, points[9]), 0.08)
    margin = max(0.018, palm_scale * 0.10)
    index_up = points[8][1] < points[6][1] - margin
    middle_up = points[12][1] < points[10][1] - margin
    ring_up = points[16][1] < points[14][1] - margin
    pinky_up = points[20][1] < points[18][1] - margin
    thumb_tip, thumb_joint = points[4], points[3]
    thumb_horizontal = (
        thumb_tip[0] > thumb_joint[0]
        if handedness == "Right"
        else thumb_tip[0] < thumb_joint[0]
    )
    thumb_up = thumb_tip[1] < thumb_joint[1] - margin and thumb_horizontal
    thumb_down = thumb_tip[1] > thumb_joint[1] + margin and thumb_horizontal
    return [thumb_up or thumb_down, index_up, middle_up, ring_up, pinky_up], thumb_up, thumb_down


def classify_gesture(points, handedness="Right", sensitivity=1.0):
    if len(points) != 21:
        return None
    sensitivity = min(1.5, max(0.5, float(sensitivity)))
    fingers, thumb_up, thumb_down = _finger_states(points, handedness)
    thumb_index_gap = _distance(points[4], points[8])
    palm_scale = max(_distance(points[0], points[9]), 0.08)

    if thumb_index_gap < palm_scale * 0.32 * sensitivity and all(fingers[1:]):
        return "OK Gesture"
    if thumb_up and not any(fingers[1:]):
        return "Thumbs Up"
    if thumb_down and not any(fingers[1:]):
        return "Thumbs Down"
    if fingers[1] and fingers[2] and not fingers[3] and not fingers[4]:
        return "Two Fingers"
    if fingers[1] and not any(fingers[2:]):
        return "Index Finger"
    if not any(fingers):
        return "Fist"
    if all(fingers[1:]) and fingers[0]:
        return "Open Palm"
    return None


def draw_overlay(frame, label, confidence=None):
    text = label if confidence is None else "{}  {:.0f}%".format(label, confidence * 100)
    cv2.rectangle(frame, (12, 12), (370, 56), (13, 27, 49), -1)
    cv2.putText(
        frame,
        text,
        (24, 42),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.72,
        (88, 186, 255),
        2,
        cv2.LINE_AA,
    )
