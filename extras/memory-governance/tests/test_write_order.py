"""Writers that rewrite memory files share one lock, events follow the writes, an interrupted promote leaves no
half, a read's fingerprint is the fingerprint of the bytes it showed, and a rejection is not a completion."""
import hashlib
import runpy
from datetime import date
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import memory_governance as mg  # noqa: E402
from test_closed_loop import TODAY, log_text  # noqa: E402

GOV = HERE.parent / "memory_governance.py"
MCP = HERE.parents[1] / "memory-mcp" / "wallaby_memory_mcp.py"


class WriteOrderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="memory-order-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "README.md").write_text("# x\n", encoding="utf-8")
        self.cli("init")

    def cli(self, *args):
        r = subprocess.run([sys.executable, str(GOV), "--target", str(self.root), *args], text=True,
                           capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def test_a_split_and_a_write_at_once_keep_every_line(self):
        # bytes, so Windows writes no CR: the split refuses a file with CR line endings
        (self.root / "LOG.md").write_bytes(log_text(["2026-10", "2026-11"]).encode("utf-8"))
        writer = []
        layout = mg.volume_layout

        def slow_layout(*args, **kwargs):
            # volume_plan calls this too. Only the call in volume_apply comes after the split read LOG.md to rewrite
            # it; a write that lands then must wait for the split, or the split writes it away.
            if sys._getframe(1).f_code.co_name != "volume_apply" or writer:
                return layout(*args, **kwargs)
            writer.append(subprocess.Popen([sys.executable, str(GOV), "--target", str(self.root), "write", "log",
                                            "--text", "written during the split", "--date", TODAY],
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
            try:
                writer[0].wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            return layout(*args, **kwargs)

        with mock.patch.object(mg, "volume_layout", slow_layout):
            manifest = mg.volume_apply(self.root, "LOG.md", auto=True, today=date.fromisoformat(TODAY), threshold=100)
        out, err = writer[0].communicate(timeout=30)
        self.assertEqual(writer[0].returncode, 0, out + err)
        self.assertEqual(sorted(manifest["moved"]), ["2026-10"])
        self.assertIn("written during the split", mg.full_view(self.root / "LOG.md"))
        self.assertEqual(mg.volume_verify(self.root, ["LOG.md"]), [])

    def test_events_are_recorded_while_the_write_holds_the_lock(self):
        held = []
        record = mg.record_files

        def check_lock(root, *args, **kwargs):
            try:
                with mg.write_lock(root, wait=0):
                    held.append(False)
            except mg.LockError:
                held.append(True)
            return record(root, *args, **kwargs)

        with mock.patch.object(mg, "record_files", check_lock):
            result = mg.write_entry(self.root, "log", {"text": "one line", "date": TODAY}, actor="codex")
        self.assertTrue(result["events"])
        self.assertEqual(held, [True])

    def propose(self):
        (self.root / "MEMORY.md").write_text("# MEMORY.md\n\n## Active\n\n- [2026-12-01] One rule\n", encoding="utf-8")
        self.cli("write", "propose", "--text", "Prices are quoted in USD", "--source", "LOG.md 2026-12-01",
                 "--date", TODAY)

    def count(self, rel, words="Prices are quoted in USD"):
        return mg.full_view(self.root / rel).count(words)

    def test_an_interrupted_promote_puts_both_files_back(self):
        self.propose()
        real, calls = mg.write_text_atomic, []

        def stop_on_the_second_file(path, text):
            calls.append(path)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return real(path, text)

        with mock.patch.object(mg, "write_text_atomic", stop_on_the_second_file):
            with self.assertRaises(KeyboardInterrupt):
                mg.write_entry(self.root, "promote", {"match": "quoted in usd", "section": "Active"}, actor="codex")
        self.assertEqual((self.count("MEMORY.md"), self.count("PROPOSALS.md")), (0, 1))

    def test_a_promote_retried_after_a_kill_adds_the_fact_once(self):
        self.propose()
        real, calls = mg.write_text_atomic, []

        def killed_after_the_first_file(path, text):
            # A killed process runs no undo: every write after the first fails, the undo included.
            calls.append(path)
            if len(calls) > 1:
                raise KeyboardInterrupt
            return real(path, text)

        with mock.patch.object(mg, "write_text_atomic", killed_after_the_first_file):
            with self.assertRaises(KeyboardInterrupt):
                mg.write_entry(self.root, "promote", {"match": "quoted in usd", "section": "Active"}, actor="codex")
        self.assertEqual((self.count("MEMORY.md"), self.count("PROPOSALS.md")), (1, 1))
        self.cli("write", "promote", "--match", "quoted in usd", "--section", "Active")
        self.assertEqual((self.count("MEMORY.md"), self.count("PROPOSALS.md")), (1, 0))


class DoneFlagTests(unittest.TestCase):
    """memory_locate marks a line [says done] and warns when NOW.md still lists the work in flight."""

    def locate(self, files, query):
        mcp = runpy.run_path(str(MCP))
        with tempfile.TemporaryDirectory() as d:
            for rel, body in files.items():
                (Path(d) / rel).write_text(body, encoding="utf-8")
            text, err = mcp["t_locate"](mcp["Memory"](d), {"query": query})
        self.assertFalse(err, text)
        return text.split("Latest state", 1)[-1]

    def test_a_rejection_or_a_negation_is_not_done(self):
        state = self.locate({
            "NOW.md": "# NOW.md\n\n## In flight\n\n- [2026-12-10] Nimbus release\n",
            "LOG.md": "# LOG.md\n\n- [2026-12-15] Rejected proposal: Nimbus release completed — not yet\n"
                      "- [2026-12-16] Nimbus release not done yet\n- [2026-12-16] Nimbus 发布尚未完成\n",
            "PROPOSALS.md": "# PROPOSALS.md\n\n- [2026-12-14] Nimbus release completed — source: x (proposed)\n"},
            "nimbus")
        self.assertIn("Rejected proposal", state)
        self.assertNotIn("[says done]", state)
        self.assertNotIn("still lists it in flight", state)

    def test_the_conflict_and_both_sides_survive_the_budget(self):
        filler = "细节" * 34
        state = self.locate({
            "NOW.md": "# NOW.md\n\n## In flight\n\n" + "".join(
                f"- [2026-12-10] Nimbus step {i} {filler}\n" for i in range(5)),
            "MEMORY.md": "# MEMORY.md\n\n## Active\n\n" + "".join(
                f"- [2026-12-09] Nimbus rule {i} {filler}\n" for i in range(5)),
            "LOG.md": "# LOG.md\n\n- [2026-12-15] Nimbus release completed\n"}, "nimbus")
        self.assertIn("still lists it in flight", state)
        self.assertIn("[says done]: Nimbus release completed", state)
        self.assertIn("Nimbus step", state)
        self.assertLessEqual(len(state.encode()), 1600)


class ReadFingerprintTests(unittest.TestCase):
    def test_a_section_read_returns_the_fingerprint_of_the_text_it_shows(self):
        mcp = runpy.run_path(str(MCP))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "MEMORY.md"
            old = b"# MEMORY.md\n\n## Facts\n\n- [2026-12-01] old fact\n"
            path.write_bytes(old)
            headings = mcp["_headings"]

            def write_between(lines):
                path.write_bytes(old.replace(b"old fact", b"new fact"))   # another writer, after the read
                return headings(lines)

            mem, seen = mcp["Memory"](d), []
            # runpy returns a copy of the module's names: patch the dict the functions read
            with mock.patch.dict(mcp["t_section"].__globals__, _headings=lambda lines: seen.append(1) or write_between(lines)):
                mcp["_SEEN"].clear()
                text, err = mcp["t_section"](mem, {"file": "MEMORY.md", "heading": "Facts"})
        self.assertTrue(seen)
        self.assertFalse(err, text)
        self.assertIn("old fact", text)
        self.assertIn("[fingerprint] " + hashlib.sha256(old).hexdigest()[:16], text)

    def test_a_file_that_changes_between_two_reads_of_one_call_matches_nothing(self):
        mcp = runpy.run_path(str(MCP))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "NOW.md"
            path.write_text("a\n", encoding="utf-8")
            mcp["_SEEN"].clear()
            mcp["_read_text"](str(path))
            path.write_text("b\n", encoding="utf-8")
            mcp["_read_text"](str(path))
            self.assertEqual(mcp["seen_fingerprint"](str(path)), "0" * 16)
            self.assertEqual(mcp["_read_text"](str(path)), "b\n")

    def test_text_reads_keep_their_newlines_and_replacement_characters(self):
        mcp = runpy.run_path(str(MCP))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.md"
            data = b"\xef\xbb\xbfa\r\nb\rc\n\xff\n"
            path.write_bytes(data)
            with open(path, encoding="utf-8", errors="replace") as f:
                expected = f.read()
            self.assertEqual(mcp["_read_text"](str(path)), expected)



class JournalNoteTests(unittest.TestCase):
    """A write that lands without its event says so, instead of a plain success."""

    def note(self, state):
        mcp = runpy.run_path(str(MCP))
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text("# x\n", encoding="utf-8")
            subprocess.run([sys.executable, str(GOV), "--target", d, "init"], check=True, capture_output=True, timeout=60)
            for name in ("MEMORY.md", "NOW.md", "LOG.md"):
                (root / name).write_text(f"# {name}\n", encoding="utf-8")
            if state == "partial":
                (root / ".memory" / "events.jsonl").write_text('{"seq":1,"actor":', encoding="utf-8")
            patch = {"run_governance": lambda *a, **k: None} if state == "missing" else {}
            with mock.patch.dict(mcp["t_note"].__globals__, patch):
                text, err = mcp["t_note"](mcp["Memory"](d), {"text": "Orchid probe"})
            self.assertFalse(err, text)
            self.assertIn("Orchid probe", (root / "LOG.md").read_text(encoding="utf-8"))
        return text

    def test_a_healthy_write_says_nothing_extra(self):
        self.assertNotIn("events.jsonl", self.note("healthy"))

    def test_no_governance_cli_is_reported(self):
        self.assertIn("Not in .memory/events.jsonl (no governance CLI", self.note("missing"))

    def test_a_broken_journal_is_reported(self):
        self.assertIn("Not in .memory/events.jsonl (event not recorded for LOG.md", self.note("partial"))


if __name__ == "__main__":
    unittest.main()
