"""Runs on each server and sends its health to the API every few seconds."""
import json
import os
import shutil
import socket
import time
import urllib.request

from dotenv import load_dotenv

load_dotenv()

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000")
API_KEY = os.getenv("API_KEY", "")
SERVER_NAME = os.getenv("SERVER_NAME", socket.gethostname())
INTERVAL = int(os.getenv("INTERVAL", "5"))


def cpu_load():
    # 1 minute load average compared with the number of CPUs (Linux)
    # this is load, which is not exactly the same as CPU usage
    return os.getloadavg()[0] / os.cpu_count() * 100


def memory_usage():
    info = {}
    with open("/proc/meminfo") as file:
        for line in file:
            key, value = line.split(":")
            info[key] = int(value.split()[0])
    return (1 - info["MemAvailable"] / info["MemTotal"]) * 100


def disk_usage():
    disk = shutil.disk_usage("/")
    return disk.used / disk.total * 100


def collect():
    # FAKE_* values let us test alerts, or run the agent without Linux
    readers = {"cpu": cpu_load, "memory": memory_usage, "disk": disk_usage}
    data = {"server": SERVER_NAME}

    for name, read in readers.items():
        fake = os.getenv(f"FAKE_{name.upper()}")
        data[name] = round(float(fake) if fake else read(), 2)
    return data


def send(data):
    request = urllib.request.Request(
        f"{API_URL}/metrics",
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json", "X-API-Key": API_KEY},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status


def main():
    while True:
        try:
            data = collect()
            send(data)
            print("sent", data, flush=True)
        except OSError as error:
            # API down or network problem: try again on the next round
            print("failed:", error, flush=True)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
