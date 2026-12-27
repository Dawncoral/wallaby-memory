"""The example must distinguish a stale build from a missing observation."""
import io
import sys
import unittest
import warnings
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
import check_archive as example  # noqa: E402


def build(*entries):
    out = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        warnings.simplefilter("ignore", UserWarning)
        for name, content in entries:
            archive.writestr(name, content)
    return out.getvalue()


class ArchiveTests(unittest.TestCase):
    def test_same_name_stale_contents_and_rebuild(self):
        target = build(("app/main.py", b"v2"))
        result = example.evaluate(b"v2", "app/main.py", target)
        self.assertEqual(result["status"], "match")
        self.assertEqual(len(set(result["archive_sha256"].values())), 3)
        self.assertEqual(example.evaluate(b"v3", "app/main.py", target)["status"], "mismatch")
        rebuilt = build(("app/main.py", b"v3"))
        self.assertEqual(example.evaluate(b"v3", "app/main.py", rebuilt)["status"], "match")

    def test_absent_or_ambiguous_member_fails(self):
        for data in (build(("b", b"v")), build(("a", b"v"), ("a", b"v"))):
            self.assertEqual(example.evaluate(b"v", "a", data)["status"], "mismatch")

    def test_absent_or_repeated_evidence_is_unknown(self):
        for target in (None, b"unreadable", example.sample("a", b"v")):
            self.assertEqual(example.evaluate(b"v", "a", target)["status"], "unknown")

    def test_a_checker_that_cannot_see_the_defect_must_stop(self):
        for answer in (True, False, 1, None, "yes"):
            result = example.evaluate(b"v", "a", build(("a", b"v")), check=lambda *_: answer)
            self.assertEqual(result["status"], "unknown")
