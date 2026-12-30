from compression import zstd
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import unittest

import collector as c


def event(stamp, total, last):
    def usage(v):
        return dict(total_tokens=v, input_tokens=v*9//10, cached_input_tokens=v//2,
                    output_tokens=v//10, reasoning_output_tokens=v//10)
    return (json.dumps(dict(timestamp=stamp, type="event_msg", payload=dict(
        type="token_count", info=dict(total_token_usage=usage(total),
                                     last_token_usage=usage(last)))))+"\n").encode()


class CollectorTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.path = self.home / "index.json"
        self.log = self.home / "sessions/2015/12/30/rollout-id.jsonl"
        self.log.parent.mkdir(parents=True)
        self.one = event("2015-12-30T15:59:59Z", 100, 100)
        self.two = event("2015-12-30T16:00:00Z", 140, 40)
        self.log.write_bytes(self.one)

    def scan(self):
        data = c.load(self.path)
        c.scan(data, self.home, self.path)
        return c.aggregate(c.load(self.path))

    def test_midnight_repeated_and_partial(self):
        self.log.write_bytes(self.one+self.one+self.two[:100])
        before = self.scan()
        self.assertEqual(before["2015-12-30"]["hourly"][23], 100)
        self.assertEqual(len(before), 1)
        self.assertEqual(self.scan(), before)
        with self.log.open("ab") as f:
            f.write(self.two[100:])
        after = self.scan()
        self.assertEqual(after["2015-12-31"]["hourly"][0], 40)
        self.assertEqual(after["2015-12-31"]["values"], [40,36,20,4,4])
        self.assertEqual(after["2015-12-30"], before["2015-12-30"])

    def test_fork_and_restart(self):
        child = self.log.with_name("child.jsonl")
        child.write_bytes(b'{"type":"session_meta","payload":{"forked_from_id":"a"}}\n'+
                         event("2015-12-30T10:10:00Z", 10000, 30)+
                         event("2015-12-30T10:11:00Z", 10020, 20)+
                         event("2015-12-30T10:12:00Z", 10, 10))
        d = self.scan()["2015-12-30"]
        self.assertEqual(d["values"], [160,144,80,16,16])
        self.assertEqual(d["sessions"], 2)

    def test_archive_compression_and_removal(self):
        before = self.scan()
        archive = self.home / "archived_sessions" / (self.log.name+".zst")
        archive.parent.mkdir()
        archive.write_bytes(zstd.compress(self.one))
        self.assertEqual(self.scan(), before)
        self.log.unlink()
        self.assertEqual(self.scan(), before)
        archive.unlink()
        self.assertEqual(self.scan(), before)

    def test_truncation(self):
        self.log.write_bytes(self.one+self.two)
        self.assertEqual(len(self.scan()), 2)
        self.log.write_bytes(self.one)
        self.assertEqual(len(self.scan()), 1)

    def test_no_text_retained(self):
        with self.log.open('ab') as f:
            f.write(b'{"type":"response_item","payload":{"text":"private text"}}\n')
        self.scan()
        self.assertNotIn("private text", self.path.read_text())
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_anonymous_index_and_migration(self):
        meta = {"type": "session_meta", "payload": {"id": "example-session",
                "creator_user_id": "example-user", "creator_account_id": "example-account",
                "cwd": "example-folder", "username": "example-name"}}
        self.log.write_bytes(json.dumps(meta).encode()+b"\n"+self.one)
        before = self.scan()
        saved = self.path.read_text()
        for value in [*meta["payload"].values(), self.log.stem, str(self.home)]:
            self.assertNotIn(value, saved)
        # Simulate an older index, including a session no longer on disk.
        data = json.loads(saved)
        data.update(version=1, logs={self.log.stem: next(iter(data["logs"].values()))})
        self.path.write_text(json.dumps(data))
        self.log.unlink()
        self.assertEqual(self.scan(), before)
        self.assertNotIn(self.log.stem, self.path.read_text())
        self.log.write_bytes(self.one)
        self.assertEqual(self.scan(), before)

    def test_interface(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        from interface import Window, STYLE
        self.scan()
        app = QApplication.instance() or QApplication([])
        app.setStyleSheet(STYLE)
        w = Window(self.path)
        w.show()
        app.processEvents()
        w.today = date(2015, 12, 30)
        w.select(w.today)
        self.assertEqual(w.summary.items[0][1], "100")
        self.assertFalse(w.next.isEnabled())
        self.assertFalse(w.cells[31].isEnabled())
        w.cells[1].click()
        self.assertEqual(w.selected, date(2015,12,1))
        self.assertEqual(w.detail.current[1]["values"][0], 0)
        w.prev.click()
        self.assertEqual(w.selected, date(2015,11,1))
        self.assertTrue(w.cells[35].isVisible())
        w.next.click()
        self.assertEqual(w.selected, w.today)
        self.assertEqual(w.detail.current[1]["values"][0], 100)
        w.close()


if __name__ == "__main__":
    unittest.main()
