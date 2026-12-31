import asyncio
from bleak import BleakClient

ADDRESS = "2B:80:04:47:0B:9E"
CHAR_FAB1 = "0000fab1-0000-1000-8000-00805f9b34fb"
CHAR_FAB2 = "0000fab2-0000-1000-8000-00805f9b34fb"
CHAR_FAB3 = "0000fab3-0000-1000-8000-00805f9b34fb"
CHAR_FFF4 = "0000fff4-0000-1000-8000-00805f9b34fb"

# Common Shenzhen BLE LED headers (Power Off, Power On, Red, Green, Blue)
CANDIDATES = [
    ("7E00 (ELK-BLEDOM style)", [
        bytes.fromhex("7e00040000000000ef"),  # Off
        bytes.fromhex("7e00040100000000ef"),  # On
        bytes.fromhex("7e000503ff000000ef"),  # Red
        bytes.fromhex("7e00050300ff0000ef"),  # Green
    ]),
    ("7E04 (Variants)", [
        bytes.fromhex("7e0404000000ff00ef"),  # Off
        bytes.fromhex("7e0404010000ff00ef"),  # On
        bytes.fromhex("7e040503ff000000ef"),  # Red
    ]),
    ("CC23 / CC24 (Triones / Zengge)", [
        bytes.fromhex("cc2433"),              # Off
        bytes.fromhex("cc2333"),              # On
        bytes.fromhex("56ff000000f0aa"),      # Red
    ]),
    ("55AA / AA55 (Generic 6-8 byte)", [
        bytes.fromhex("55aa010000"),          # Off
        bytes.fromhex("55aa010100"),          # On
        bytes.fromhex("aa55010000"),          # Off alt
        bytes.fromhex("aa55010100"),          # On alt
    ]),
    ("A0 / F0 (Haoyida / HYD style)", [
        bytes.fromhex("a00100"),
        bytes.fromhex("a00101"),
        bytes.fromhex("f00100"),
        bytes.fromhex("f00101"),
    ]),
]

def on_notify(sender, data):
    print(f"  [Notify from {sender.uuid}] {data.hex(' ')}")

async def main():
    async with BleakClient(ADDRESS) as client:
        print("Connected to HYD02-10FLOORW 9E")

        for notify_char in (CHAR_FAB3, CHAR_FFF4):
            try:
                await client.start_notify(notify_char, on_notify)
                print(f"Listening on {notify_char}")
            except Exception as e:
                print(f"Could not subscribe to {notify_char}: {e}")

        for target_name, target_uuid in [("FAB1", CHAR_FAB1), ("FAB2", CHAR_FAB2)]:
            print(f"\n=== Testing {target_name} ({target_uuid}) ===")
            for label, payloads in CANDIDATES:
                print(f"Trying {label}...")
                for pkt in payloads:
                    print(f"  -> Sending {pkt.hex(' ')}")
                    await client.write_gatt_char(target_uuid, pkt, response=False)
                    await asyncio.sleep(1.2)

asyncio.run(main())
