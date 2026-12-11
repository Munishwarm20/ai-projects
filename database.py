import json
import os
import sqlite3
import tempfile
from contextlib import contextmanager
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
if os.environ.get("GESTUREFLOW_MODE", "full").strip().lower() == "dashboard":
    default_database_dir = Path(tempfile.gettempdir()) / "gestureflow-dashboard"
else:
    default_database_dir = BASE_DIR / "database"
DATABASE_DIR = Path(os.environ.get("GESTUREFLOW_DATABASE_DIR", default_database_dir))
DATABASE_PATH = Path(
    os.environ.get("GESTUREFLOW_DATABASE_PATH", DATABASE_DIR / "gesture.db")
)

DEFAULT_GESTURES = (
    ("Index Finger", 1, "move_cursor", 1.0, 250),
    ("Two Fingers", 1, "scroll", 1.0, 300),
    ("Thumbs Up", 1, "volume_up", 1.0, 500),
    ("Thumbs Down", 1, "volume_down", 1.0, 500),
    ("Fist", 1, "pause_resume", 1.0, 800),
    ("Open Palm", 1, "emergency_stop", 1.0, 1000),
    ("OK Gesture", 1, "click", 1.0, 700),
)

SUPPORTED_ACTIONS = {
    "move_cursor": "Move cursor",
    "scroll": "Scroll",
    "volume_up": "Volume up",
    "volume_down": "Volume down",
    "pause_resume": "Pause / resume",
    "emergency_stop": "Emergency stop",
    "click": "Click",
    "none": "No action",
}


@contextmanager
def _connect():
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(DATABASE_PATH), timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
    except Exception:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.close()


def init_db():
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS gesture_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                gesture_name TEXT NOT NULL,
                detected_action TEXT NOT NULL,
                detected_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
                detection_status TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS gesture_settings (
                gesture_name TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                action TEXT NOT NULL,
                sensitivity REAL NOT NULL DEFAULT 1.0,
                cooldown_ms INTEGER NOT NULL DEFAULT 500
            );
            CREATE TABLE IF NOT EXISTS application_settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT NOT NULL
            );
            """
        )
        for gesture in DEFAULT_GESTURES:
            connection.execute(
                """
                INSERT OR IGNORE INTO gesture_settings
                    (gesture_name, enabled, action, sensitivity, cooldown_ms)
                VALUES (?, ?, ?, ?, ?)
                """,
                gesture,
            )
        connection.execute(
            """
            INSERT OR IGNORE INTO application_settings (setting_key, setting_value)
            VALUES ('controller_enabled', 'false')
            """
        )
        connection.execute(
            """
            INSERT OR IGNORE INTO application_settings (setting_key, setting_value)
            VALUES ('controller_paused', 'false')
            """
        )


def get_gesture_settings():
    with _connect() as connection:
        rows = connection.execute(
            "SELECT gesture_name, enabled, action, sensitivity, cooldown_ms "
            "FROM gesture_settings ORDER BY rowid"
        ).fetchall()
    return [
        {
            "gesture_name": row["gesture_name"],
            "enabled": bool(row["enabled"]),
            "action": row["action"],
            "sensitivity": float(row["sensitivity"]),
            "cooldown_ms": int(row["cooldown_ms"]),
        }
        for row in rows
    ]


def save_gesture_settings(settings):
    with _connect() as connection:
        for item in settings:
            connection.execute(
                """
                UPDATE gesture_settings
                SET enabled = ?, action = ?, sensitivity = ?, cooldown_ms = ?
                WHERE gesture_name = ?
                """,
                (
                    int(item["enabled"]),
                    item["action"],
                    float(item["sensitivity"]),
                    int(item["cooldown_ms"]),
                    item["gesture_name"],
                ),
            )
    return get_gesture_settings()


def add_history(gesture_name, detected_action, detection_status):
    with _connect() as connection:
        cursor = connection.execute(
            """
            INSERT INTO gesture_history
                (gesture_name, detected_action, detection_status)
            VALUES (?, ?, ?)
            """,
            (gesture_name, detected_action, detection_status),
        )
        return cursor.lastrowid


def get_history(search="", limit=500):
    search_value = "%" + search.strip() + "%"
    with _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, gesture_name, detected_action, detected_at, detection_status
            FROM gesture_history
            WHERE gesture_name LIKE ? OR detected_action LIKE ? OR detection_status LIKE ?
            ORDER BY id DESC LIMIT ?
            """,
            (search_value, search_value, search_value, max(1, min(int(limit), 500))),
        ).fetchall()
    return [dict(row) for row in rows]


def clear_history():
    with _connect() as connection:
        connection.execute("DELETE FROM gesture_history")


def get_dashboard_statistics():
    with _connect() as connection:
        total = connection.execute(
            "SELECT COUNT(*) AS count FROM gesture_history"
        ).fetchone()["count"]
        active = connection.execute(
            """
            SELECT COUNT(*) AS count FROM gesture_history
            WHERE detected_at >= datetime('now', 'localtime', '-24 hours')
            """
        ).fetchone()["count"]
        usage_rows = connection.execute(
            """
            SELECT gesture_name, COUNT(*) AS count
            FROM gesture_history GROUP BY gesture_name ORDER BY count DESC
            """
        ).fetchall()
        recent_rows = connection.execute(
            """
            SELECT id, gesture_name, detected_action, detected_at, detection_status
            FROM gesture_history ORDER BY id DESC LIMIT 6
            """
        ).fetchall()
        hourly_rows = connection.execute(
            """
            SELECT strftime('%H:00', detected_at) AS hour, COUNT(*) AS count
            FROM gesture_history
            WHERE detected_at >= datetime('now', 'localtime', '-23 hours')
            GROUP BY strftime('%Y-%m-%d %H', detected_at)
            ORDER BY strftime('%Y-%m-%d %H', detected_at)
            """
        ).fetchall()
    return {
        "total_gestures": total,
        "active_gestures": active,
        "usage": [dict(row) for row in usage_rows],
        "recent_activities": [dict(row) for row in recent_rows],
        "hourly_activity": [dict(row) for row in hourly_rows],
    }


def get_application_setting(key, default=None):
    with _connect() as connection:
        row = connection.execute(
            "SELECT setting_value FROM application_settings WHERE setting_key = ?",
            (key,),
        ).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["setting_value"])
    except json.JSONDecodeError:
        return row["setting_value"]


def set_application_setting(key, value):
    encoded = json.dumps(value)
    with _connect() as connection:
        connection.execute(
            """
            INSERT INTO application_settings (setting_key, setting_value)
            VALUES (?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value
            """,
            (key, encoded),
        )
