import os

from flask import Flask, Response, abort, jsonify, render_template, request

import database


app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False
app.config["DASHBOARD_ONLY"] = (
    os.environ.get("GESTUREFLOW_MODE", "full").strip().lower() == "dashboard"
)
database.init_db()
if app.config["DASHBOARD_ONLY"]:
    controller = None
    camera = None
else:
    from camera import CameraManager
    from computer_control import ComputerController

    controller = ComputerController()
    camera = CameraManager(controller)
    controller.set_enabled(False)
    database.set_application_setting("controller_enabled", False)
    database.set_application_setting("controller_paused", False)


def require_full_mode():
    if app.config["DASHBOARD_ONLY"]:
        abort(404)


@app.get("/")
def dashboard():
    return render_template("index.html", page="dashboard")


@app.get("/live")
def live_detection():
    require_full_mode()
    return render_template("live_detection.html", page="live")


@app.get("/controls")
def controls():
    require_full_mode()
    return render_template("controls.html", page="controls")


@app.get("/settings")
def settings():
    require_full_mode()
    return render_template("settings.html", page="settings")


@app.get("/history")
def history():
    return render_template("history.html", page="history")


@app.get("/about")
def about():
    return render_template("about.html", page="about")


@app.get("/api/health")
def api_health():
    return jsonify({"ok": True, "service": "AI Hand Controller", "status": "running"})


@app.get("/video_feed")
def video_feed():
    require_full_mode()
    return Response(
        camera.mjpeg_frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
    )


@app.get("/api/status")
def api_status():
    require_full_mode()
    return jsonify({"ok": True, "status": camera.status()})


@app.post("/api/camera/start")
def api_camera_start():
    require_full_mode()
    try:
        return jsonify({"ok": True, "status": camera.start()})
    except Exception as error:
        return jsonify({"ok": False, "error": str(error)}), 503


@app.post("/api/camera/stop")
def api_camera_stop():
    require_full_mode()
    try:
        return jsonify({"ok": True, "status": camera.stop()})
    except Exception as error:
        return jsonify({"ok": False, "error": str(error)}), 500


@app.get("/api/dashboard")
def api_dashboard():
    result = database.get_dashboard_statistics()
    if app.config["DASHBOARD_ONLY"]:
        result["controller_enabled"] = False
        result["webcam_running"] = False
    else:
        status = camera.status()
        result["controller_enabled"] = status["controller_enabled"]
        result["webcam_running"] = status["running"]
    return jsonify({"ok": True, **result})


@app.get("/api/gestures")
def api_get_gestures():
    if app.config["DASHBOARD_ONLY"]:
        abort(404)
    return jsonify(
        {
            "ok": True,
            "gestures": database.get_gesture_settings(),
            "actions": database.SUPPORTED_ACTIONS,
        }
    )


@app.put("/api/gestures")
def api_save_gestures():
    require_full_mode()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("gestures"), list):
        return jsonify({"ok": False, "error": "A gestures array is required."}), 400
    existing = {item["gesture_name"] for item in database.get_gesture_settings()}
    updated = []
    for item in payload["gestures"]:
        if not isinstance(item, dict):
            return jsonify({"ok": False, "error": "Each gesture setting must be an object."}), 400
        name = item.get("gesture_name")
        action = item.get("action")
        if name not in existing or action not in database.SUPPORTED_ACTIONS:
            return jsonify({"ok": False, "error": "Unknown gesture or unsupported action."}), 400
        if "enabled" in item and not isinstance(item["enabled"], bool):
            return jsonify({"ok": False, "error": "The enabled setting must be true or false."}), 400
        try:
            sensitivity = float(item.get("sensitivity", 1.0))
            cooldown = int(item.get("cooldown_ms", 500))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Sensitivity and cooldown must be numbers."}), 400
        if not 0.5 <= sensitivity <= 1.5 or not 100 <= cooldown <= 5000:
            return jsonify(
                {"ok": False, "error": "Sensitivity must be 0.5–1.5 and cooldown 100–5000 ms."}
            ), 400
        updated.append(
            {
                "gesture_name": name,
                "enabled": bool(item.get("enabled", True)),
                "action": action,
                "sensitivity": sensitivity,
                "cooldown_ms": cooldown,
            }
        )
    return jsonify({"ok": True, "gestures": database.save_gesture_settings(updated)})


@app.get("/api/history")
def api_history():
    search = request.args.get("search", "")
    return jsonify({"ok": True, "records": database.get_history(search)})


@app.delete("/api/history")
def api_clear_history():
    require_full_mode()
    database.clear_history()
    return jsonify({"ok": True})


@app.post("/api/controller")
def api_controller():
    require_full_mode()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("enabled"), bool):
        return jsonify({"ok": False, "error": "An explicit enabled boolean is required."}), 400
    enabled = controller.set_enabled(payload["enabled"])
    database.set_application_setting("controller_enabled", enabled)
    if not enabled:
        database.set_application_setting("controller_paused", False)
    return jsonify(
        {
            "ok": True,
            "controller_enabled": enabled,
            "controller_paused": controller.paused,
        }
    )


@app.errorhandler(500)
def handle_internal_error(error):
    app.logger.exception("Unhandled application error: %s", error)
    return jsonify({"ok": False, "error": "An internal server error occurred."}), 500


if __name__ == "__main__":
    host = os.environ.get("GESTUREFLOW_HOST", "127.0.0.1")
    port = int(os.environ.get("GESTUREFLOW_PORT", "5000"))
    app.run(host=host, port=port, debug=False, threaded=True)
