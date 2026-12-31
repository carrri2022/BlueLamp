import asyncio
from bleak import BleakClient

ADDRESS = "2B:80:04:47:0B:9E"

async def main():
    async with BleakClient(ADDRESS) as client:
        print(f"Connected: {client.is_connected}")
        for service in client.services:
            print(f"\n[Service] {service.uuid}: {service.description}")
            for char in service.characteristics:
                props = ", ".join(char.properties)
                print(f"  [Char] {char.uuid} ({props})")

asyncio.run(main())
