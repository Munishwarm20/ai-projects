import ctypes
import platform
import threading
import time


class ComputerController:
    """Restricts gesture actions to a small, explicit allowlist."""

    def __init__(self):
        self._lock = threading.Lock()
        self._enabled = False
        self._paused = False
        self._pyautogui = None
        self._last_scroll_y = None
        self._last_scroll_time = 0

    @property
    def enabled(self):
        with self._lock:
            return self._enabled

    @property
    def paused(self):
        with self._lock:
            return self._paused

    def set_enabled(self, enabled):
        with self._lock:
            self._enabled = bool(enabled)
            if not self._enabled:
                self._paused = False
                self._last_scroll_y = None
            return self._enabled

    def toggle_paused(self):
        with self._lock:
            if not self._enabled:
                return False
            self._paused = not self._paused
            return self._paused

    def _mouse_api(self):
        if self._pyautogui is None:
            import pyautogui

            pyautogui.FAILSAFE = True
            self._pyautogui = pyautogui
        return self._pyautogui

    def execute(self, action, landmarks=None):
        with self._lock:
            enabled = self._enabled
            paused = self._paused
        if not enabled:
            return "controller_disabled"
        if paused and action not in ("pause_resume", "emergency_stop"):
            return "controller_paused"
        try:
            if action == "move_cursor" and landmarks:
                api = self._mouse_api()
                screen_width, screen_height = api.size()
                x = int(min(1.0, max(0.0, landmarks[8][0])) * screen_width)
                y = int(min(1.0, max(0.0, landmarks[8][1])) * screen_height)
                api.moveTo(x, y, duration=0)
                return "action_executed"
            if action == "scroll" and landmarks:
                api = self._mouse_api()
                current_y = landmarks[0][1]
                now = time.monotonic()
                if self._last_scroll_y is None or now - self._last_scroll_time > 0.8:
                    self._last_scroll_y = current_y
                    self._last_scroll_time = now
                movement = self._last_scroll_y - current_y
                if abs(movement) > 0.025:
                    api.scroll(1 if movement > 0 else -1)
                    self._last_scroll_y = current_y
                    self._last_scroll_time = now
                return "action_executed"
            if action == "click":
                self._mouse_api().click()
                return "action_executed"
            if action in ("volume_up", "volume_down"):
                self._change_volume(action)
                return "action_executed"
            if action == "pause_resume":
                return "controller_paused" if self.toggle_paused() else "controller_resumed"
            if action == "emergency_stop":
                self.set_enabled(False)
                return "emergency_stopped"
            if action == "none":
                return "no_action"
            return "no_action"
        except Exception as error:
            return "action_failed: {}".format(error)

    @staticmethod
    def _change_volume(action):
        if platform.system() != "Windows":
            raise RuntimeError("Volume gestures are currently supported on Windows only.")
        key_code = 0xAF if action == "volume_up" else 0xAE
        ctypes.windll.user32.keybd_event(key_code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key_code, 0, 2, 0)
