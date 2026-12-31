import asyncio
from bleak import BleakScanner

async def main():
    print("Scanning for nearby BLE devices (5 seconds)...")
    devices = await BleakScanner.discover(timeout=5.0, return_adv=True)
    for address, (device, adv) in devices.items():
        name = device.name or adv.local_name or "Unknown"
        print(f"Address: {address} | Name: {name} | RSSI: {adv.rssi} dBm")

asyncio.run(main())
