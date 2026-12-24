import io
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from pilot import shrink, voice

ROWS = np.array([[0.5, -1, 0.25], [0, 0, 0], [3, 1.5, -0.01]], np.float16)


def speech_file() -> bytes:
    rows = ROWS.tobytes()
    entries = [
        shrink.entry("decoder/embeddings/weight", (3, 3), shrink.FLOAT16, rows),
        shrink.entry("encoder/conv1/weight", (1, 3, 3), shrink.FLOAT16, rows),
        shrink.entry("encoder/bias", (3,), shrink.FLOAT16, rows[:6]),
    ]
    head = struct.pack("<I", shrink.VERSION) + shrink.label("WhisperSpec") + struct.pack("<II", 3, len(entries))
    links = struct.pack("<I", 1) + shrink.label("decoder/projection/weight") + shrink.label("decoder/embeddings/weight")
    return head + b"".join(entries) + links


class Shrink(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "models--Systran--whisper" / "snapshots" / "abc123"
        self.source.mkdir(parents=True)
        (self.source / "model.bin").write_bytes(speech_file())
        (self.source / "config.json").write_text("{}")
        home = mock.patch.object(shrink, "HOME", Path(folder.name) / "speech")
        home.start()
        self.addCleanup(home.stop)

    def test_only_the_big_tables_get_smaller(self):
        new = io.BytesIO()
        shrink.convert(io.BytesIO(speech_file()), new)
        data = new.getvalue()
        rows, scale = shrink.halve(ROWS)
        self.assertEqual(rows.tolist(), [[64, -127, 32], [0, 0, 0], [127, 64, 0]])
        self.assertTrue(np.allclose(rows / scale[:, None], ROWS, atol=0.02))
        self.assertIn(shrink.entry("decoder/embeddings/weight", (3, 3), shrink.INT8, rows.tobytes()), data)
        self.assertIn(shrink.entry("decoder/embeddings/weight_scale", (3,), shrink.FLOAT32, scale.tobytes()), data)
        self.assertIn(shrink.entry("encoder/conv1/weight", (1, 3, 3), shrink.FLOAT16, ROWS.tobytes()), data)
        self.assertTrue(data.endswith(shrink.label("decoder/projection/weight_scale") + shrink.label("decoder/embeddings/weight_scale")))
        self.assertEqual(struct.unpack_from("<I", data, 4 + 14 + 4)[0], 4)

    def test_a_copy_appears_only_when_it_is_complete(self):
        self.assertIsNone(shrink.ready(self.source))
        made = shrink.make(self.source)
        self.assertEqual(shrink.ready(self.source), made)
        self.assertEqual({f.name for f in made.iterdir()}, {"model.bin", "config.json"})
        (self.source / "model.bin").write_bytes(b"\x07\0\0\0")
        with mock.patch.object(shrink, "ready", lambda source: None), self.assertRaises(ValueError):
            shrink.make(self.source)
        self.assertEqual(list(shrink.HOME.iterdir()), [made])

    def test_a_broken_copy_is_replaced_by_the_full_file(self):
        made = shrink.make(self.source)
        opened = []

        def model(path, **_):
            opened.append(path)
            if path == str(made):
                raise RuntimeError("broken")

        with mock.patch.object(voice, "WhisperModel", model), mock.patch.object(shrink, "later") as later:
            voice.quickest(self.source, "cpu", "int8")
        self.assertEqual(opened, [str(made), str(self.source)])
        self.assertFalse(made.exists())
        later.assert_called_once_with(self.source)

    def test_a_good_copy_stays_when_the_graphics_card_is_full(self):
        made = shrink.make(self.source)
        with mock.patch.object(voice, "WhisperModel", side_effect=RuntimeError("out of memory")), self.assertRaises(RuntimeError):
            voice.quickest(self.source, "cuda", "int8_float16")
        self.assertTrue(made.exists())

    def test_no_copy_on_a_full_disk(self):
        with mock.patch.object(shrink.shutil, "disk_usage", lambda _: mock.Mock(free=1e9)), mock.patch.object(shrink.subprocess, "Popen") as start:
            shrink.later(self.source)
        start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
