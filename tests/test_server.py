import json
import threading
import unittest
import urllib.error
import urllib.request

import server


class DummyMonitor:
    def snapshot(self):
        return {
            "version": "0.1.0",
            "read_only": True,
            "sensors": [],
            "fans": [],
            "pwms": [],
            "disks": [],
            "source_status": {},
            "counts": {"temperatures": 0, "fans": 0, "pwms": 0, "disks": 0}
        }

    def history(self, minutes=10):
        return []


class ServerReadOnlyTests(unittest.TestCase):
    def setUp(self):
        server.MONITOR = DummyMonitor()
        self.httpd = server.SynoThermalHTTPServer(("127.0.0.1", 0), server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        server.MONITOR = None

    def test_health_endpoint(self):
        with urllib.request.urlopen(self.base + "/api/v1/healthz", timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["read_only"])

    def test_dashboard_endpoint(self):
        with urllib.request.urlopen(self.base + "/api/v1/dashboard", timeout=2) as response:
            data = json.load(response)
        self.assertEqual(data["snapshot"], DummyMonitor().snapshot())
        self.assertEqual(data["samples"], [])

    def test_snapshot_endpoint(self):
        with urllib.request.urlopen(self.base + "/api/v1/snapshot", timeout=2) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertTrue(payload["read_only"])
        self.assertEqual(payload["counts"]["temperatures"], 0)

    def test_write_methods_are_rejected(self):
        request = urllib.request.Request(
            self.base + "/api/v1/snapshot",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request, timeout=2)
        self.assertEqual(error.exception.code, 405)


if __name__ == "__main__":
    unittest.main()
