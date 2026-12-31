import asyncio
import json
import os
import threading
import time
import tkinter as tk
from tkinter import colorchooser, ttk
from bleak import BleakClient, BleakScanner
from PIL import Image, ImageDraw
import pystray

SERVICE_UUID = "0000fff0-0000-1000-8000-00805f9b34fb"
CHAR_UUID = "0000fff3-0000-1000-8000-00805f9b34fb"

APP_DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "OIYNLamp")
os.makedirs(APP_DATA_DIR, exist_ok=True)
CONFIG_FILE = os.path.join(APP_DATA_DIR, "lamp_config.json")


def build_packet(*args: int) -> bytearray:
    payload = [0x1D] + [a & 0xFF for a in args]
    while len(payload) < 8:
        payload.append(0xFF)
    payload.append(0xD1)
    return bytearray(payload)


def cmd_power(on: bool) -> bytearray:
    return build_packet(0x04, 0x00, 0x0F if on else 0x00)


def cmd_rgb(r: int, g: int, b: int) -> bytearray:
    return build_packet(0x05, 0x01, r, g, b)


def cmd_white(brightness: int = 100) -> bytearray:
    return build_packet(0x05, 0x02, brightness, 0x00, 0x00)


def cmd_brightness(level: int) -> bytearray:
    return build_packet(0x01, 0x01, max(1, min(100, level)))


def cmd_speed(level: int) -> bytearray:
    return build_packet(0x01, 0x02, max(1, min(100, level)))


def cmd_mode(mode_id: int) -> bytearray:
    return build_packet(0x02, max(0, min(255, mode_id)))


class PersistentLampWorker:
    """Runs an asyncio loop on a daemon thread and keeps one BLE connection alive."""

    def __init__(self, on_status, on_devices_updated):
        self.on_status = on_status
        self.on_devices_updated = on_devices_updated
        self.loop = asyncio.new_event_loop()
        self.queue: asyncio.Queue[bytearray] = asyncio.Queue()

        self.known_devices: dict[str, str] = {}  # {address: name}
        self.address: str | None = None
        self.force_scan = False
        self.switch_requested = False
        self.connected = False

        self._load_config()
        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _load_config(self):
        if not os.path.exists(CONFIG_FILE):
            return
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.address = data.get("address")
            saved_devices = data.get("devices", {})
            if isinstance(saved_devices, dict):
                self.known_devices = saved_devices
            elif self.address:
                self.known_devices = {self.address: "OIYN Lamp"}
        except Exception:
            pass

    def _save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(
                    {"address": self.address, "devices": self.known_devices},
                    f,
                    indent=2,
                )
        except Exception:
            pass

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.on_devices_updated(dict(self.known_devices), self.address)
        self.loop.run_until_complete(self._connection_manager())

    def send(self, packet: bytearray):
        if self.loop.is_running():
            self.loop.call_soon_threadsafe(self.queue.put_nowait, packet)

    def select_device(self, address: str):
        if not address or address == self.address:
            return
        self.address = address
        self.switch_requested = True
        self._save_config()
        self.send(bytearray())

    def rescan(self):
        self.force_scan = True
        self.switch_requested = True
        self.send(bytearray())

    async def _discover_all(self):
        self.on_status("Scanning for OIYN lamps...")
        devices = await BleakScanner.discover(timeout=3.5)
        found: dict[str, str] = {}
        for d in devices:
            name = (d.name or "").strip()
            if any(tag in name.upper() for tag in ("HYD", "OIYN", "HDY")):
                found[d.address] = name or "OIYN Lamp"

        if found:
            self.known_devices.update(found)
            if not self.address or self.address not in self.known_devices:
                self.address = next(iter(found))
            self._save_config()
            self.on_devices_updated(dict(self.known_devices), self.address)
        return found

    async def _connection_manager(self):
        use_response = None
        while True:
            try:
                if self.force_scan or not self.address:
                    self.force_scan = False
                    found = await self._discover_all()
                    if not found and not self.address:
                        self.on_status("No lamps found — retrying in 3s...")
                        await asyncio.sleep(3.0)
                        continue

                target = self.address
                if not target:
                    await asyncio.sleep(1.0)
                    continue

                self.switch_requested = False
                label = self.known_devices.get(target, target)
                self.on_status(f"Connecting to {label}...")

                async with BleakClient(target, timeout=8.0) as client:
                    self.connected = True
                    use_response = None
                    self.on_status(f"Connected: {label}")

                    # Drain stale queued commands on fresh connect
                    while not self.queue.empty():
                        self.queue.get_nowait()

                    while client.is_connected and not self.switch_requested:
                        try:
                            pkt = await asyncio.wait_for(self.queue.get(), timeout=0.4)
                        except asyncio.TimeoutError:
                            continue

                        if not pkt or self.switch_requested:
                            continue

                        # Coalesce rapid slider updates to only send the latest packet
                        while not self.queue.empty():
                            latest = self.queue.get_nowait()
                            if latest:
                                pkt = latest

                        if use_response is None:
                            try:
                                await client.write_gatt_char(CHAR_UUID, pkt, response=False)
                                use_response = False
                            except Exception:
                                await client.write_gatt_char(CHAR_UUID, pkt, response=True)
                                use_response = True
                        else:
                            await client.write_gatt_char(CHAR_UUID, pkt, response=use_response)

            except Exception:
                self.connected = False
                if not self.switch_requested:
                    self.on_status("Disconnected — reconnecting...")
                    await asyncio.sleep(1.5)


class OiynApp:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("OIYN Floor Lamp")
        self.root.geometry("370x515")
        self.root.resizable(False, False)
        self.root.configure(bg="#18181b")

        self.last_slider_send = 0.0
        self.current_rgb = (255, 180, 100)
        self.status_var = tk.StringVar(value="Starting...")
        self.device_var = tk.StringVar(value="Scanning...")
        self.display_to_address: dict[str, str] = {}

        self._build_ui()
        self.worker = PersistentLampWorker(self._set_status, self._on_devices_updated)

        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.tray_icon = None
        self._start_tray()

    def _set_status(self, text: str):
        self.root.after(0, lambda: self.status_var.set(text))

    def _on_devices_updated(self, devices: dict[str, str], active_address: str | None):
        def update_combo():
            self.display_to_address.clear()
            options = []
            selected_display = None
            for addr, name in devices.items():
                display = f"{name} ({addr})"
                self.display_to_address[display] = addr
                options.append(display)
                if addr == active_address:
                    selected_display = display

            if options:
                self.device_combo["values"] = options
                self.device_var.set(selected_display or options[0])
            else:
                self.device_combo["values"] = []
                self.device_var.set("No lamps found")

        self.root.after(0, update_combo)

    def _on_device_selected(self, _event=None):
        selected = self.device_var.get()
        addr = self.display_to_address.get(selected)
        if addr:
            self.worker.select_device(addr)

    def _build_ui(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TScale", background="#18181b", troughcolor="#27272a")
        style.configure(
            "TCombobox",
            fieldbackground="#27272a",
            background="#3f3f46",
            foreground="#f4f4f5",
            arrowcolor="#f4f4f5",
        )

        header = tk.Frame(self.root, bg="#18181b")
        header.pack(fill="x", padx=16, pady=(14, 4))

        tk.Label(
            header,
            text="OIYN Floor Lamp",
            fg="#f4f4f5",
            bg="#18181b",
            font=("Segoe UI", 14, "bold"),
        ).pack(side="left")

        tk.Button(
            header,
            text="Rescan",
            command=lambda: self.worker.rescan(),
            bg="#27272a",
            fg="#d4d4d8",
            relief="flat",
            padx=8,
            pady=2,
        ).pack(side="right")

        tk.Label(
            self.root,
            textvariable=self.status_var,
            fg="#a1a1aa",
            bg="#18181b",
            font=("Segoe UI", 9),
        ).pack(anchor="w", padx=16, pady=(0, 8))

        # Device Selector Dropdown
        dev_frame = tk.Frame(self.root, bg="#18181b")
        dev_frame.pack(fill="x", padx=16, pady=(0, 10))

        tk.Label(
            dev_frame,
            text="Active Lamp",
            fg="#e4e4e7",
            bg="#18181b",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(0, 3))

        self.device_combo = ttk.Combobox(
            dev_frame,
            textvariable=self.device_var,
            state="readonly",
            font=("Segoe UI", 9),
        )
        self.device_combo.pack(fill="x")
        self.device_combo.bind("<<ComboboxSelected>>", self._on_device_selected)

        # Power Buttons
        power_row = tk.Frame(self.root, bg="#18181b")
        power_row.pack(fill="x", padx=16, pady=6)

        tk.Button(
            power_row,
            text="ON",
            command=lambda: self.worker.send(cmd_power(True)),
            bg="#16a34a",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            height=2,
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))

        tk.Button(
            power_row,
            text="OFF",
            command=lambda: self.worker.send(cmd_power(False)),
            bg="#dc2626",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            height=2,
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

        # Color Presets + Picker
        tk.Label(
            self.root,
            text="Colors & Presets",
            fg="#e4e4e7",
            bg="#18181b",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", padx=16, pady=(12, 6))

        presets = [
            ("Warm", (255, 160, 70), "#ff9e44"),
            ("White", None, "#f4f4f5"),
            ("Red", (255, 0, 0), "#ef4444"),
            ("Green", (0, 255, 0), "#22c55e"),
            ("Blue", (0, 0, 255), "#3b82f6"),
            ("Purple", (180, 0, 255), "#a855f7"),
        ]
        swatch_row = tk.Frame(self.root, bg="#18181b")
        swatch_row.pack(fill="x", padx=16, pady=4)

        for label, rgb, hex_bg in presets:
            fg_col = "#18181b" if label in ("Warm", "White") else "white"
            action = (
                (lambda: self.worker.send(cmd_white(100)))
                if rgb is None
                else (lambda c=rgb: self._apply_rgb(*c))
            )
            tk.Button(
                swatch_row,
                text=label,
                command=action,
                bg=hex_bg,
                fg=fg_col,
                relief="flat",
                width=6,
                pady=6,
                font=("Segoe UI", 8, "bold"),
            ).pack(side="left", expand=True, padx=2)

        tk.Button(
            self.root,
            text="Pick Custom Color...",
            command=self._pick_color,
            bg="#27272a",
            fg="#f4f4f5",
            relief="flat",
            pady=7,
            font=("Segoe UI", 9, "bold"),
        ).pack(fill="x", padx=16, pady=(8, 10))

        # Brightness Slider
        tk.Label(
            self.root,
            text="Brightness",
            fg="#e4e4e7",
            bg="#18181b",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", padx=16, pady=(6, 2))

        self.bright_scale = ttk.Scale(
            self.root,
            from_=1,
            to=100,
            value=100,
            command=self._on_brightness_slide,
        )
        self.bright_scale.pack(fill="x", padx=16, pady=(0, 10))

        # Scene Mode Selector + Speed Slider
        mode_row = tk.Frame(self.root, bg="#18181b")
        mode_row.pack(fill="x", padx=16, pady=(6, 4))

        tk.Label(
            mode_row,
            text="Scene Mode (0-255)",
            fg="#e4e4e7",
            bg="#18181b",
            font=("Segoe UI", 10, "bold"),
        ).pack(side="left")

        self.mode_var = tk.IntVar(value=1)
        spin = tk.Spinbox(
            mode_row,
            from_=0,
            to=255,
            textvariable=self.mode_var,
            width=5,
            bg="#27272a",
            fg="#f4f4f5",
            buttonbackground="#3f3f46",
            relief="flat",
            command=lambda: self.worker.send(cmd_mode(self.mode_var.get())),
        )
        spin.pack(side="right")
        spin.bind("<Return>", lambda e: self.worker.send(cmd_mode(self.mode_var.get())))

        tk.Label(
            self.root,
            text="Effect Speed",
            fg="#e4e4e7",
            bg="#18181b",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", padx=16, pady=(8, 2))

        self.speed_scale = ttk.Scale(
            self.root,
            from_=1,
            to=100,
            value=50,
            command=self._on_speed_slide,
        )
        self.speed_scale.pack(fill="x", padx=16, pady=(0, 12))

        tk.Label(
            self.root,
            text="Tip: Closing this window minimizes to the system tray.",
            fg="#71717a",
            bg="#18181b",
            font=("Segoe UI", 8),
        ).pack(side="bottom", pady=8)

    def _apply_rgb(self, r: int, g: int, b: int):
        self.current_rgb = (r, g, b)
        self.worker.send(cmd_rgb(r, g, b))

    def _pick_color(self):
        rgb, _ = colorchooser.askcolor(color=self.current_rgb, title="Choose Lamp Color")
        if rgb:
            r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
            self._apply_rgb(r, g, b)

    def _on_brightness_slide(self, val: str):
        now = time.monotonic()
        if now - self.last_slider_send >= 0.04:
            self.last_slider_send = now
            self.worker.send(cmd_brightness(int(float(val))))

    def _on_speed_slide(self, val: str):
        now = time.monotonic()
        if now - self.last_slider_send >= 0.04:
            self.last_slider_send = now
            self.worker.send(cmd_speed(int(float(val))))

    def _create_tray_image(self):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((6, 6, 58, 58), fill=(250, 204, 21, 255), outline=(24, 24, 27, 255), width=4)
        draw.rectangle((26, 46, 38, 58), fill=(63, 63, 70, 255))
        return img

    def _start_tray(self):
        menu = pystray.Menu(
            pystray.MenuItem("Open Controls", self.show_from_tray, default=True),
            pystray.MenuItem("Turn On", lambda: self.worker.send(cmd_power(True))),
            pystray.MenuItem("Turn Off", lambda: self.worker.send(cmd_power(False))),
            pystray.MenuItem("Warm White", lambda: self.worker.send(cmd_white(100))),
            pystray.MenuItem("Quit", self.quit_app),
        )
        self.tray_icon = pystray.Icon("oiyn_lamp", self._create_tray_image(), "OIYN Floor Lamp", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def hide_to_tray(self):
        self.root.withdraw()

    def show_from_tray(self):
        self.root.after(0, self.root.deiconify)

    def quit_app(self):
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.after(0, self.root.destroy)

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    OiynApp().run()
