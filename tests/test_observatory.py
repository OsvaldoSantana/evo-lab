"""The local server: loopback only, one page, nothing else from disk."""

from http.client import HTTPConnection
import importlib.util
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/observatory.py"
spec = importlib.util.spec_from_file_location("observatory", SCRIPT)
observatory = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observatory)

PAGE = (ROOT / "ui/preview/evo-demo.html").read_bytes()


class QuietHandler(observatory.Handler):
    def log_message(self, *args):
        pass


class ObservatoryTests(unittest.TestCase):
    def setUp(self):
        self.server = observatory.Server(0, PAGE)
        self.server.RequestHandlerClass = QuietHandler
        self.port = self.server.server_address[1]
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_binds_loopback_only(self):
        self.assertEqual(observatory.HOST, "127.0.0.1")
        self.assertEqual(self.server.socket.getsockname()[0], "127.0.0.1")
        # A wildcard bind would also answer on this other local address.
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.2", self.port), timeout=2).close()

    def test_serves_the_preview(self):
        for path in ("/", "/evo-demo.html", "/?x=1"):
            with self.subTest(path):
                self.assertEqual(self.request("GET", path), (200, PAGE))
        self.assertEqual(self.request("HEAD", "/"), (200, b""))

    def test_serves_no_other_file(self):
        for path in (
            "/pyproject.toml",
            "/scripts/observatory.py",
            "/ui/preview/evo-demo.html",
            "/../pyproject.toml",
            "/%2e%2e/pyproject.toml",
            "//etc/passwd",
            "/fixtures/p0.json",
        ):
            with self.subTest(path):
                status, body = self.request("GET", path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"evo-lab", body)

    def test_refuses_other_hosts_and_methods(self):
        self.assertEqual(self.request("GET", "/", {"Host": "example.test"})[0], 421)
        self.assertEqual(self.request("POST", "/")[0], 501)


class CommandTests(unittest.TestCase):
    def test_command_prints_loopback_url_and_serves(self):
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--port", "0", "--no-browser"],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        watchdog = threading.Timer(20, process.kill)
        watchdog.start()
        self.addCleanup(watchdog.cancel)
        found = re.search(r"http://127\.0\.0\.1:(\d+)/", process.stdout.readline())
        self.assertIsNotNone(found)
        connection = HTTPConnection("127.0.0.1", int(found[1]), timeout=5)
        self.addCleanup(connection.close)
        connection.request("GET", "/")
        self.assertEqual(connection.getresponse().read(), PAGE)


if __name__ == "__main__":
    unittest.main()
