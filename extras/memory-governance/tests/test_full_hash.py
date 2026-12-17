"""Do not silently fall back to prefix comparisons, including when reading a mixed checkout."""
import hashlib
import runpy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
cli = runpy.run_path(str(ROOT / "extras/memory-cli/wallaby_memory.py"))
mcp = runpy.run_path(str(ROOT / "extras/memory-mcp/wallaby_memory_mcp.py"))


class FullHashTests(unittest.TestCase):
    def test_only_full_sha256_matches_in_both_scripts(self):
        data = b"# older\nprint(1)\n"
        sha = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "scripts").mkdir()
            filename = "memory_governance.py"
            (root / "scripts" / filename).write_bytes(data.replace(b"\n", b"\r\n"))
            for module in (cli, mcp):
                self.assertEqual(module["_script_digest"](data), sha)
                self.assertEqual(module["_script_digest"](data.replace(b"\n", b"\r\n")), sha)
            for allowed, recognized in (({sha}, True), ({sha[:16]}, False), ({sha[:16] + "0" * 48}, False)):
                with patch.dict(cli["untrusted_scripts"].__globals__, KNOWN_SCRIPT_HASHES=allowed):
                    self.assertEqual(not cli["untrusted_scripts"](root), recognized)
                with patch.dict(mcp["script_note"].__globals__, KNOWN_SCRIPT_HASHES=allowed,
                                SERVER_DIR=str((root / "scripts").resolve())), patch.dict(
                                "os.environ", WALLABY_MEMORY_TRUST_SCRIPTS="0"):
                    self.assertEqual(not mcp["script_note"](SimpleNamespace(root=str(root)), filename), recognized)

    def test_no_unrecovered_legacy_prefix_remains(self):
        for module in (cli, mcp):
            for digest in module["KNOWN_SCRIPT_HASHES"]:
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
