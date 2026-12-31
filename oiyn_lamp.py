import asyncio
import sys
from bleak import BleakScanner, BleakClient

SERVICE_UUID = "0000fff0-0000-1000-8000-00805f9b34fb"
CHAR_UUID = "0000fff3-0000-1000-8000-00805f9b34fb"

def build_packet(*args: int) -> bytearray:
    """Builds a 9-byte OIYN packet: 0x1D + args + 0xFF padding + 0xD1."""
    payload = [0x1D] + [a & 0xFF for a in args]
    while len(payload) < 8:
        payload.append(0xFF)
    payload.append(0xD1)
    return bytearray(payload)

# Command builders mapped directly from h5.f
def cmd_power(on: bool) -> bytearray:
    return build_packet(0x04, 0x00, 0x0F if on else 0x00)

def cmd_rgb(r: int, g: int, b: int) -> bytearray:
    return build_packet(0x05, 0x01, r, g, b)

def cmd_white(brightness: int = 100) -> bytearray:
    return build_packet(0x05, 0x02, brightness, 0x00, 0x00)

def cmd_brightness(level: int) -> bytearray:
    # level typically 1-100
    return build_packet(0x01, 0x01, level)

def cmd_mode(mode_id: int) -> bytearray:
    return build_packet(0x02, mode_id)

async def find_lamp():
    print("Scanning for OIYN / HYD floor lamp (5 seconds)...")
    devices = await BleakScanner.discover(timeout=5.0)
    for d in devices:
        name = d.name or ""
        if any(tag in name.upper() for tag in ("HYD", "OIYN", "HDY")):
            print(f"Found lamp: {name} ({d.address})")
            return d.address
    print("No HYD/OIYN lamp found. Available devices:")
    for d in devices:
        print(f"  {d.name} -> {d.address}")
    return None

async def send_command(address: str, packet: bytearray):
    async with BleakClient(address) as client:
        print(f"Connected! Sending: {packet.hex(' ').upper()}")
        # Try write with response first; fall back to response=False if needed
        try:
            await client.write_gatt_char(CHAR_UUID, packet, response=True)
        except Exception:
            await client.write_gatt_char(CHAR_UUID, packet, response=False)
        await asyncio.sleep(0.2)

async def main():
    address = await find_lamp()
    if not address:
        return

    action = sys.argv[1].lower() if len(sys.argv) > 1 else "on"
    if action == "on":
        pkt = cmd_power(True)
    elif action == "off":
        pkt = cmd_power(False)
    elif action == "red":
        pkt = cmd_rgb(255, 0, 0)
    elif action == "green":
        pkt = cmd_rgb(0, 255, 0)
    elif action == "blue":
        pkt = cmd_rgb(0, 0, 255)
    elif action == "white":
        pkt = cmd_white(100)
    elif action == "bright" and len(sys.argv) > 2:
        pkt = cmd_brightness(int(sys.argv[2]))
    elif action == "mode" and len(sys.argv) > 2:
        pkt = cmd_mode(int(sys.argv[2]))
    else:
        print("Usage: python oiyn_lamp.py [on|off|red|green|blue|white|bright 1-100|mode 0-255]")
        return

    await send_command(address, pkt)

if __name__ == "__main__":
    asyncio.run(main())
