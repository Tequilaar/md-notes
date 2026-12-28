"""只在自编临时文件上控制对调次序，真正换文件仍调用系统。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mdnote_core as core


class Exchanges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, MDNOTE_DATA=tmp.name, MDNOTE_PORT="49392")
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(tmp.name) / "demo.md"
        self.path.write_bytes(b"seed")
        self.doc = core.Doc(self.path)

    def collision(self, action):
        swap, hits = core._swap, []

        def exchange(a, b):
            hits.append(a)
            action(len(hits))
            return swap(a, b)
        with patch.object(core, "_swap", exchange), self.assertRaises(core.NoteError):
            self.doc.write(lambda text: text + " local")
        return hits

    def test_writer_still_open(self):
        files = []
        try:
            self.collision(lambda i: files.append(self.path.open("wb")) if i == 1 else None)
            files[0].write(b"finished")
        finally:
            for f in files:
                f.close()
        self.assertEqual(self.path.read_bytes(), b"finished")

    def test_changed_during_recovery(self):
        def modify(i):
            if i in (1, 2):
                self.path.write_bytes(b"first" if i == 1 else b"last")
        self.collision(modify)
        self.assertEqual(self.path.read_bytes(), b"last")
        self.assertIn(b"first", [p.read_bytes() for p in (self.doc.home/"versions").glob("*.md")])

    def test_all_retries_restore(self):
        self.collision(lambda i: self.path.write_text(str(i)) if i % 2 else None)
        self.assertEqual(self.path.read_bytes(), b"7")

    def test_invalid_external(self):
        self.collision(lambda i: self.path.write_bytes(b"\xff") if i == 1 else None)
        self.assertEqual(self.path.read_bytes(), b"\xff")

    def test_no_blind_replace(self):
        with patch.object(core, "_swap", return_value=False), self.assertRaises(core.NoteError):
            self.doc.write(lambda text: "new")
        self.assertEqual(self.path.read_bytes(), b"seed")

    def test_size_limit(self):
        with patch.object(core, "MAX_MD", 4), self.assertRaises(core.NoteError):
            self.doc.write(lambda text: "larger")
        self.assertEqual(self.path.read_bytes(), b"seed")

    def test_archive_failure_keeps_external(self):
        keep = self.doc.keep_version

        def fault(data):
            if data == b"other":
                raise OSError("archive unavailable")
            keep(data)
        with patch.object(self.doc, "keep_version", fault):
            self.collision(lambda i: self.path.write_bytes(b"other") if i == 1 else None)
        self.assertTrue(any(p.read_bytes() == b"other" for p in self.path.parent.iterdir() if p.is_file()))

    def test_writer_holds_nonempty_prefix(self):
        real = self.doc._put
        held = []

        def exchange(data):
            if not held:
                f = self.path.open("wb")
                held.append(f)
                f.write(b"partial")
                f.flush()
            return real(data)
        with patch.object(self.doc, "_put", exchange):
            self.doc.write(lambda text: text + " local")
        with held[0] as f:
            f.write(b" record")
        self.assertIn(b"partial record", [p.read_bytes() for p in (self.doc.home/"versions").rglob("*.md")])

    def test_writer_holds_the_file_returned_by_recovery(self):
        real, calls, opened = core._swap, [], []
        def swap(tmp,path):
            calls.append(tmp)
            if len(calls) == 1:
                path.write_bytes(b"other")
            if len(calls) == 2:
                opened.append(path.open("r+b"))
            return real(tmp,path)
        with patch.object(core,"_swap",swap):
            self.doc.write(lambda text: text + " local")
        with opened[0] as out:
            out.write(b"late update from another editor")
            out.truncate()
        self.assertIn(b"late update from another editor",
                      [p.read_bytes() for p in (self.doc.home/"versions").rglob("*.md")])

    def test_write_after_rollback_swap(self):
        real, hits = core._swap, []

        def exchange(tmp, path):
            hits.append(tmp)
            path.write_bytes(b"first" if len(hits) == 1 else b"second")
            ok = real(tmp, path)
            if len(hits) == 2:
                path.write_bytes(b"last")
            return ok
        with patch.object(core, "_swap", exchange), self.assertRaises(core.NoteError):
            self.doc.write(lambda t: t + " local")
        self.assertEqual(self.path.read_bytes(), b"last")
        self.assertTrue({b"first", b"second"} <= {p.read_bytes() for p in (self.doc.home/"versions").rglob("*.md")})
