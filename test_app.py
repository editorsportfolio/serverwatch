"""Run with: python -m unittest -v"""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

folder = tempfile.TemporaryDirectory()
os.environ["TURSO_DATABASE_URL"] = ""  # tests must never touch the cloud database
os.environ["SQLITE_PATH"] = os.path.join(folder.name, "test.db")
os.environ["API_KEY"] = "test-key"

import uvicorn

import database
from app import app

PORT = 8765


def call(path, body=None, key="test-key"):
    request = urllib.request.Request(
        f"http://127.0.0.1:{PORT}{path}",
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json", "X-API-Key": key},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def report_disk(server, disk):
    return call("/metrics", {"server": server, "cpu": 10, "memory": 20, "disk": disk})


def incidents_for(server):
    return [i for i in call("/incidents")[1] if i["server"] == server]


class ServerWatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = uvicorn.Server(uvicorn.Config(app, port=PORT, log_level="warning"))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.time() + 10
        while not cls.server.started:
            if time.time() > deadline:
                raise RuntimeError("server did not start")
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join()
        folder.cleanup()

    def test_wrong_api_key(self):
        self.assertEqual(call("/servers", key="wrong")[0], 401)

    def test_bad_value_is_rejected(self):
        self.assertEqual(report_disk("bad", 150)[0], 422)

    def test_incident_opens_once_and_resolves(self):
        report_disk("web", 95)
        report_disk("web", 96)
        self.assertEqual(incidents_for("web"), [])  # two readings are not enough

        report_disk("web", 97)
        report_disk("web", 98)
        found = incidents_for("web")
        self.assertEqual(len(found), 1)
        self.assertIsNone(found[0]["resolved_at"])

        report_disk("web", 40)
        self.assertIsNotNone(incidents_for("web")[0]["resolved_at"])

    def test_normal_reading_breaks_the_streak(self):
        for disk in (95, 95, 50, 95, 95):
            report_disk("db", disk)
        self.assertEqual(incidents_for("db"), [])

    def test_report_and_offline_status(self):
        report_disk("cache", 40)
        report_disk("cache", 60)
        row = next(r for r in call("/report")[1] if r["server"] == "cache")
        self.assertEqual((row["readings"], row["max_disk"]), (2, 60))

        db = database.connect()
        db.execute("UPDATE servers SET last_seen = 0 WHERE name = 'cache'")
        db.commit()
        db.close()
        server = next(s for s in call("/servers")[1] if s["name"] == "cache")
        self.assertEqual(server["status"], "offline")

    def test_unknown_server(self):
        self.assertEqual(call("/servers/nobody/metrics")[0], 404)


if __name__ == "__main__":
    unittest.main()
