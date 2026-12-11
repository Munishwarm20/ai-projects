# AI Hand Controller — Hand Gesture Recognition & Computer Control

A local-first Flask dashboard that uses MediaPipe hand landmarks and rule-based gesture recognition. It does not train a custom model. Camera frames are processed locally; SQLite stores preferences and detected activity.

## Features

- Real-time webcam hand-landmark detection with MediaPipe
- Rule-based recognition for common hand gestures
- Optional mouse, scrolling, click, and fixed Windows volume controls
- Live dashboard for camera and controller status
- SQLite-backed gesture settings and activity history
- Public dashboard mode with hardware and mutation endpoints disabled
- Responsive Flask/Bootstrap web interface

## Screenshots

> Add screenshots here:
>
> - `![Dashboard](docs/screenshots/dashboard.png)`
> - `![Live detection](docs/screenshots/live-detection.png)`

## Project structure

```text
hand_gesture_controller/
├── app.py
├── camera.py
├── computer_control.py
├── database.py
├── gesture_recognition.py
├── requirements.txt
├── requirements-dashboard.txt
├── Procfile
├── README.md
├── database/
│   └── gesture.db                 # Created by database initialization
├── models/
│   ├── .gitkeep
│   └── hand_landmarker.task        # Downloaded on first camera start
├── static/
│   ├── css/
│   │   └── style.css
│   ├── images/
│   └── js/
│       ├── camera.js
│       ├── dashboard.js
│       └── settings.js
├── tests/
│   └── test_smoke.py
└── templates/
    ├── about.html
    ├── base.html
    ├── controls.html
    ├── history.html
    ├── index.html
    ├── live_detection.html
    └── settings.html
```

## Requirements

- Windows 10 or later
- Python 3.10, 3.11, 3.12, or 3.13 (64-bit)
- A webcam
- Internet access to load the Bootstrap, Chart.js, Bootstrap Icons, and font CDNs used by the dashboard
- Internet access on first camera start to fetch the official MediaPipe hand-landmarker model

## Run from the VS Code terminal (PowerShell)

Open the `hand_gesture_controller` folder in VS Code, then run:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -c "import database; database.init_db(); print('SQLite database initialized.')"
python app.py
```

If PowerShell blocks activation, allow it for the current terminal only and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Open <http://127.0.0.1:5000> in your browser. Keep the terminal running while you use the app. Stop Flask with `Ctrl+C`.
To open the browser from another VS Code terminal, run `Start-Process "http://127.0.0.1:5000"`.
You can also start the application through the entry module with `python index.py`.
Run the backend smoke tests with `python -m unittest discover -s tests -v`.

## Public dashboard deployment

The public deployment mode is deliberately read-only: it shows the dashboard, history, and about pages, but disables camera, computer-control, and data-changing endpoints. It also uses an isolated temporary database by default, so it will not publish the activity database from your computer. Temporary hosting storage may be cleared when the service restarts.

Create a web service with this project folder as its root, then configure:

- **Build command:** `pip install -r requirements-dashboard.txt`
- **Start command:** `GESTUREFLOW_MODE=dashboard gunicorn --bind 0.0.0.0:$PORT app:app`
- **Environment variable:** `GESTUREFLOW_MODE=dashboard`

The hosting provider will assign a public URL based on the service name. Choose `ai-hand-controller` to get a project-branded address, subject to availability. You must create the hosting service from your own account; never publish the local `database/gesture.db` file or upload credentials.

## Safe use

1. Open **Live detection** and start the camera. Allow camera access if Windows asks.
2. Recognition works without computer control.
3. Use **Enable computer control** and confirm the prompt before gesture actions can affect the computer.
4. Use **Emergency stop** at any time to revoke permission. An Open Palm gesture is also mapped to emergency stop while control is enabled.

Control actions are restricted to mouse movement, scrolling, clicks, fixed Windows volume media keys, and pausing/resuming. Gesture actions do not run arbitrary keyboard shortcuts or system commands. Mouse movement uses PyAutoGUI's corner fail-safe; moving the pointer to the upper-left corner may stop a PyAutoGUI action. Use a well-lit background and keep one hand clearly visible for best results.

The hand-landmarker task model is fetched from Google's official MediaPipe model storage on first camera start and cached under `models/`. Webcam frames are processed locally and are not uploaded.

## Troubleshooting

- **Camera unavailable:** Close other apps using the webcam, confirm Windows camera privacy permissions, and retry. The app binds to the default camera device.
- **Computer control disabled:** Explicitly enable it on the Live detection or Gesture controls page. The permission intentionally resets to off when Flask restarts.
- **Volume controls unavailable:** Volume gestures use Windows media-key support and are intentionally unavailable on non-Windows systems.
- **Dashboard libraries do not load:** The visual dashboard uses CDN-hosted Bootstrap, Chart.js, Bootstrap Icons, and fonts; the Python backend and local camera pipeline remain local.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).
