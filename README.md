# OIYN Floor Lamp Desktop Controller

A lightweight Windows desktop GUI and system tray controller for **OIYN / Haoyida (`HYD` / `HDY`)** Bluetooth Low Energy (BLE) floor lamps. Control power, RGB colors, white light, brightness, scene modes, and effect speed directly from your PC without an Android emulator.

## Features

- **Multi-Lamp Device Selector:** Automatically discovers all nearby `HYD`, `OIYN`, and `HDY` lamps and lets you switch between them from the **Active Lamp** dropdown.
- **Instant Response:** Maintains a persistent background BLE connection with write-without-response GATT packets and slider throttling.
- **Saved Device List:** Caches your discovered lamps and last active selection in `%LOCALAPPDATA%\OIYNLamp\lamp_config.json` for near-instant reconnects on startup.
- **System Tray Support:** Closing the window minimizes the app to the Windows system tray with quick-toggle actions (`Turn On`, `Turn Off`, `Warm White`).
- **Full Lighting Control:** Power On/Off, color presets, custom RGB color picker, brightness slider (`1–100`), scene mode selector (`0–255`), and effect speed slider (`1–100`).

---

## Quick Start (Windows 11 Executable)

1. Download the latest **`OIYNLamp.exe`** from the [Releases](../../releases) page.
2. **Disconnect your phone:** Turn off Bluetooth on your phone (or close the OIYN mobile app), as most BLE lamps only accept one active connection at a time.
3. Run **`OIYNLamp.exe`**. The app scans for nearby lamps, populates the **Active Lamp** dropdown, and connects automatically.

---

## Run from Source (Python)

### Prerequisites
- Python 3.10 or newer
- Windows 10/11

### Installation & Launch
```powershell
git clone https://github.com
cd YOUR_REPO_NAME
pip install -r requirements.txt
pythonw oiyn_tray_app.py
