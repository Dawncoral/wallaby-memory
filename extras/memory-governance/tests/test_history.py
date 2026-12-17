"""Stream real hash chains, including revisions on both sides of the old cutoff."""
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import memory_governance as mg  # noqa: E402

DOC = "docs/plan.md"


def chain(path, count, *, dense=False):
    """Exactly 1024 bytes per line including LF. Report 0 is the document on disk."""
    prev = ""
    with path.open("wb") as stream:
        for n in range(count):
            row = dict(seq=n + 1, event="other", prev=prev)
            if dense or not n or n == count - 1:
                version = (1 if dense else n) if n == count - 1 else n
                sha = hashlib.sha256(str(version).encode()).hexdigest()
                row.update(event="write.close", ts="2026-01-02T03:04:05+00:00", actor="codex", files=[DOC],
                           doc_generation=[dict(path=DOC, sha256=sha, model="model-%s" % n, model_source="reported")])
            raw = json.dumps(row).encode().ljust(1023, b" ")
            prev = hashlib.sha256(raw).hexdigest()[:16]
            stream.write(raw + b"\n")


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.events = self.root / ".memory/events.jsonl"
        self.events.parent.mkdir()
        (self.root / "docs").mkdir()
        (self.root / DOC).write_bytes(b"0")
        (self.root / "INDEX.md").write_text("- `%s` | plan\n" % DOC, encoding="utf-8")

    def lookup(self):
        return mg._lookup_documents(self.root, "plan", 1, True)

    def test_twenty_mib_chain_and_late_tampering(self):
        count = 20 * 1024
        chain(self.events, count)
        self.assertEqual(self.events.stat().st_size, 20 * 1024 * 1024)
        with mock.patch.object(mg, "_doc_bytes", wraps=mg._doc_bytes) as read:
            result = self.lookup()
            self.assertFalse(any(c.args[1] == ".memory/events.jsonl" for c in read.call_args_list))
        self.assertNotIn("history_warning", result)
        row = result["rows"][0]
        self.assertEqual(row["generation"]["seq"], 1)
        self.assertEqual(row["generation_history"][0]["seq"], count)
        with self.events.open("r+b") as stream:
            stream.seek(-2048, os.SEEK_END)
            raw = stream.read(1024)
            stream.seek(-2048, os.SEEK_END)
            stream.write(raw.replace(b"other", b"alter"))
        bad = self.lookup()
        self.assertIn("Broken event chain", bad["history_warning"])
        self.assertIsNone(bad["rows"][0]["generation"])
        self.assertEqual(bad["rows"][0]["generation_history"], [])

    def test_dense_history_caps_and_old_retries_never_displace_real_versions(self):
        chain(self.events, 1024, dense=True)
        history, warning = mg._document_history(self.root, [DOC])
        self.assertIsNone(warning)
        self.assertEqual(len(history[DOC]), 6)
        row = self.lookup()["rows"][0]
        self.assertEqual(row["generation"]["model"], "model-0")
        self.assertEqual([x["model"] for x in row["generation_history"]],
                         ["model-%s" % i for i in range(1022, 1017, -1)])
        (self.root / DOC).write_bytes(b"1")
        self.assertEqual(self.lookup()["rows"][0]["generation"]["model"], "model-1")

    def test_changed_inode_or_content_during_scan_discards_every_result(self):
        chain(self.events, 2)
        original = mg._history_reports

        def changed(handle, paths):
            yield from original(handle, paths)
            with self.events.open("ab") as out:
                out.write(b"\n")

        with mock.patch.object(mg, "_history_reports", changed):
            bad = self.lookup()
        self.assertIn("history_warning", bad)
        self.assertIsNone(bad["rows"][0]["generation"])

    def test_crlf_and_final_line_without_newline(self):
        chain(self.events, 2)
        self.events.write_bytes(self.events.read_bytes().rstrip(b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.lookup()["rows"][0]["generation_history"][0]["seq"], 2)
