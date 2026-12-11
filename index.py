import os

from app import app


if __name__ == "__main__":
    host = os.environ.get("GESTUREFLOW_HOST", "127.0.0.1")
    port = int(os.environ.get("GESTUREFLOW_PORT", "5000"))
    app.run(host=host, port=port, debug=False, threaded=True)
