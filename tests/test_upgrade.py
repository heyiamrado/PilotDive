import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from pilot import settings, updates
from pilot.overlay import Overlay
from tests.test_updates import GitHub

PROJECT = '[project]\nname = "pilotdive"\nversion = "{}"\nrequires-python = ">=3.12"\ndependencies = ["{}"]\n'
LOCK = '[[package]]\nname = "pilotdive"\nversion = "{}"\n[[package]]\nname = "numpy"\nversion = "{}"\n'
REAL = Path(updates.__file__).with_name("swap.py")


class Site(GitHub):
    pages = {}

    def do_GET(self):
        GitHub.reply = (200, self.pages[self.path])
        super().do_GET()


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "app"
        self.fill(self.root, "0.1.9", "print('old')")

    def fill(self, root, version, code, needs="numpy", lock="1"):
        (root / "pilot").mkdir(parents=True)
        for name in ("__init__", "agent", "overlay"):
            (root / "pilot" / f"{name}.py").write_text("")
        (root / "pilot" / "__main__.py").write_text(code)
        (root / "pyproject.toml").write_text(PROJECT.format(version, needs))
        (root / "uv.lock").write_text(LOCK.format(version, lock))


class Fetching(Case):
    def setUp(self):
        super().setUp()
        server = HTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/"
        for target, name, value in ((updates, "API", self.url + "latest"), (updates, "FILES", self.url), (updates, "current", lambda: "0.1.9"), (settings, "FILE", self.root / "s")):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def offer(self, version="0.2.0", extra=None, **asset):
        fresh = self.root.parent / "fresh"
        shutil.rmtree(fresh, ignore_errors=True)
        self.fill(fresh, version, "print('new')", asset.pop("needs", "numpy"), asset.pop("lock", "1"))
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as pack:
            for file in fresh.rglob("*.*"):
                pack.write(file, file.relative_to(fresh).as_posix())
            if extra:
                pack.writestr(extra, "bad")
        raw = data.getvalue()
        info = {"name": updates.PACK, "size": len(raw), "digest": f"sha256:{hashlib.sha256(raw).hexdigest()}", "browser_download_url": self.url + "pack"} | asset
        Site.pages = {"/latest": json.dumps({"tag_name": "v0.2.0", "assets": [info]}).encode(), "/pack": raw}

    def test_a_good_update_is_ready(self):
        self.offer()
        seen = []
        self.assertEqual(updates.fetch(seen.append, self.root), "0.2.0")
        self.assertEqual((self.root / "update/new/pilot/__main__.py").read_text(), "print('new')")
        self.assertEqual(seen[-1], 100)

    def test_bad_files_are_refused(self):
        for change in ({"digest": "sha256:0"}, {"digest": None}, {"size": 10}, {"browser_download_url": "https://evil.example/pack"}, {"version": "0.1.9"}, {"version": "0.3.0"}, {"extra": "../evil.py"}, {"extra": "pilot/../../evil.py"}, {"extra": "C:/evil.py"}, {"extra": "sitecustomize.py"}, {"extra": ".venv/evil.py"}):
            self.offer(**change)
            with self.assertRaises(ValueError, msg=change):
                updates.fetch(root=self.root)
            self.assertEqual((self.root / "pilot/__main__.py").read_text(), "print('old')")
            self.assertFalse((self.root.parent / "evil.py").exists())

    def test_new_libraries_or_no_pack_need_the_full_setup(self):
        for change in ({"needs": "scipy"}, {"lock": "2"}, {"name": "PilotDive-Setup.exe"}):
            self.offer(**change)
            with self.assertRaises(updates.FullSetup, msg=change):
                updates.fetch(root=self.root)
        self.offer()
        (self.root / ".git").mkdir()
        with self.assertRaises(updates.FullSetup):
            updates.fetch(root=self.root)


class Telling(unittest.TestCase):
    def start(self, state, news):
        said = []
        model = SimpleNamespace(result=lambda: None)
        bar = SimpleNamespace(mic=SimpleNamespace(start=lambda: 1 / 0), listener=SimpleNamespace(model=model), state=state, history=SimpleNamespace(items=[{"task": "Open Paint"}]), idle=lambda: "idle", bus=SimpleNamespace(status=SimpleNamespace(emit=lambda *a: said.append(a))))
        with mock.patch.object(updates, "outcome", lambda: news):
            Overlay.prepare(bar)
        return said

    def test_the_result_is_told_after_the_restart(self):
        for state in ("idle", "done"):
            self.assertEqual(self.start(state, "Updated"), [("done", "Updated")])
        self.assertEqual(self.start("listening", "Updated"), [])
        self.assertEqual(self.start("done", ""), [])
        self.assertEqual(self.start("idle", ""), [("done", "Welcome back. Last: Open Paint")])


class Swapping(Case):
    def swap(self, code):
        self.fill(self.root / "update/new", "0.2.0", code)
        shutil.copy(REAL, self.root / "update/swap.py")
        old = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1)"])
        subprocess.run([sys.executable, str(self.root / "update/swap.py"), str(old.pid), "--auto"], cwd=self.root, check=True, timeout=60)
        old.wait()
        end = time.time() + 15
        while not (self.root / "ran").exists() and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.1)
        return (self.root / "ran").read_text(), updates.outcome(self.root), updates.parts(updates.tomllib.loads((self.root / "pyproject.toml").read_text())["project"]["version"])

    def test_the_new_version_starts(self):
        say = "import sys\nif __name__ == '__main__': open('ran', 'w').write('{} ' + sys.argv[1])"
        self.assertEqual(self.swap(say.format("new")), ("new --auto", "Updated to PilotDive 0.2.0", (0, 2, 0)))
        self.assertFalse((self.root / "update").exists())

    def test_a_broken_version_is_put_back(self):
        (self.root / "pilot/__main__.py").write_text("open('ran', 'w').write('old')")
        (self.root / "uv.lock").unlink()
        text = self.swap("import nothing_like_this")
        self.assertEqual(text, ("old", "The update didn't work, so I went back to your old version", (0, 1, 9)))
        self.assertFalse((self.root / "uv.lock").exists())


if __name__ == "__main__":
    unittest.main()
