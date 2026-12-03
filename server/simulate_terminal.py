"""Імітатор термінала ESP32 для перевірки без «заліза».

    python simulate_terminal.py 04A1B2C3D4E501 04F00000000000
Кожен аргумент — UID, який «прикладається» до зчитувача по черзі.
"""
import json
import os
import sys
import urllib.request

SERVER = os.getenv("VAHTA_SERVER", "http://127.0.0.1:8000")
KEY = os.getenv("VAHTA_DEVICE_KEY", "change-me-device-key")
DEVICE = os.getenv("VAHTA_DEVICE_ID", "vahta-1")

for uid in sys.argv[1:]:
    req = urllib.request.Request(
        f"{SERVER}/api/scan",
        data=json.dumps({"device_id": DEVICE, "uid": uid}).encode(),
        headers={"Content-Type": "application/json", "X-Device-Key": KEY},
    )
    with urllib.request.urlopen(req) as resp:
        r = json.load(resp)
    print(f"{uid:>16}  [{r['status']:^9}]  {r['line1']} | {r['line2']}")
