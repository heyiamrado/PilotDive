import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pilot import settings, updates
from pilot.overlay import Overlay


class GitHub(BaseHTTPRequestHandler):
    reply = (200, b"")
    count = 0

    def do_GET(self):
        GitHub.count += 1
        code, body = self.reply
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Update(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), GitHub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for target, name, value in (
            (settings, "FILE", Path(folder.name) / "settings.json"),
            (updates, "API", f"http://127.0.0.1:{self.server.server_port}/latest"),
            (updates, "current", lambda: "0.1.9"),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        GitHub.count = 0

    def release(self, tag, code: int = 200):
        GitHub.reply = (code, json.dumps({"tag_name": tag, "html_url": "https://evil.example"}).encode())

    def test_only_a_higher_version_counts(self):
        for tag, found in (("v0.1.10", "0.1.10"), ("v1.0.0", "1.0.0"), ("v0.1.9", ""), ("v0.1.8", "")):
            settings.save(checked=0)
            self.release(tag)
            updates.Updates().check()
            self.assertEqual(updates.newer(), found, tag)

    def test_asks_once_a_day(self):
        self.release("v0.2.0")
        for _ in range(3):
            updates.Updates().check()
        self.assertEqual(GitHub.count, 1)
        settings.save(checked=time.time() - updates.DAY - 1)
        updates.Updates().check()
        self.assertEqual(GitHub.count, 2)

    def test_trouble_is_quiet_and_waits_an_hour(self):
        for body, code in ((b"no", 500), (b"not json", 200), (b"[]", 200), (b"{}", 200), (b'{"tag_name": "v9.9.9 <b>click</b>"}', 200)):
            GitHub.reply, GitHub.count = (code, body), 0
            checker = updates.Updates()
            checker.check()
            checker.check()
            self.assertEqual((GitHub.count, updates.newer()), (1, ""), body)

    def test_can_be_turned_off(self):
        settings.save(updates=False)
        updates.Updates().check()
        self.assertEqual(GitHub.count, 0)

    def test_asking_checks_now(self):
        settings.save(checked=time.time(), updates=False)
        self.release("v0.2.0")
        self.assertIn("0.2.0 is out", updates.Updates().ask())
        self.release("v0.1.9")
        self.assertEqual(updates.Updates().ask(), "You have the newest version, 0.1.9")
        self.release("v0.2.0", 500)
        self.assertIn("couldn't check", updates.Updates().ask())

    def test_message_comes_once_and_only_when_idle(self):
        settings.save(newest="0.2.0", checked=time.time())
        said = []
        bar = SimpleNamespace(updates=updates.Updates(), state="working", running=True, popup=None, set_status=lambda *a: said.append(a))
        Overlay.look(bar)
        self.assertEqual(said, [])
        bar.state, bar.running = "idle", False
        Overlay.look(bar)
        Overlay.look(bar)
        self.assertEqual(said, [("done", "PilotDive 0.2.0 is out. Right-click me to get it")])
        self.assertEqual(updates.newer(), "0.2.0")


class Version(unittest.TestCase):
    def test_reads_its_own_version(self):
        self.assertTrue(updates.parts(updates.current()))


if __name__ == "__main__":
    unittest.main()
