"""All four readers use the same key shapes. Build synthetic samples in memory."""
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
health = runpy.run_path(str(ROOT / "templates/health_check.py"))
writers = [runpy.run_path(str(ROOT / "extras" / script)) for script in (
    "memory-governance/memory_governance.py", "memory-mcp/wallaby_memory_mcp.py",
    "skill-forge/mcp/wallaby_skill_forge_mcp.py")]


class Patterns(unittest.TestCase):
    def test_scan_and_redact_all_shapes_without_echoing_them(self):
        rows = ["密钥" + prefix + "A" * length for prefix, length in (
            ("github_pat_", 40), ("gho_", 36), ("ghu_", 36), ("ghs_", 36), ("ghr_", 36),
            ("ghp_", 36), ("AIza", 35), ("AKIA", 16), ("ASIA", 16), ("sk_test_", 22),
            ("rk_live_", 20), ("pk_live_", 24), ("whsec_", 32), ("sk-", 24), ("xoxb-", 12),
            ("xkeysib-", 24), ("12345678:AA", 32), ("Bearer ", 32))]
        rows += ["-----BEGIN " + "PRIVATE KEY-----", "client_secret=" + "aB32", "密码为 " + "aB32!&",
                 "token=" + "aB32" * 3]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "MEMORY.md"
            path.write_text("\n".join("example doc: " + row for row in rows), encoding="utf-8")
            findings, _ = health["scan_secrets"](folder)
        self.assertEqual(len(findings), len(rows), findings)
        for i, (row, finding) in enumerate(zip(rows, findings), 1):
            self.assertTrue(finding.startswith(f"MEMORY.md:{i}: possible "))
            self.assertNotIn(row, finding)
            for writer in writers:
                self.assertNotEqual(writer["redact"](row), row)
        self.assertIsNone(health["_secret_on_line"]("password: required"))
        self.assertIsNone(health["_secret_on_line"]("password=" + "$" + "{DB_PASSWORD}"))
        self.assertIsNone(health["_secret_on_line"]("密码：[REDACTED]"))
        self.assertIsNone(health["_secret_on_line"]("sk-example" + "z" * 16))
        self.assertTrue(health["_secret_on_line"]("password: required, password=" + "cB38!"))
        self.assertTrue(health["_secret_on_line"]("github_pat_" + "x" * 50))
        # The scan reads code too: an expression or a word is not a secret written out.
        for line in ("token = m.group(0)", "token = os.environ[\"API_TOKEN\"]", "password = get_password()",
                     "token: per-request", "see `password=` in the README", "password: hunter"):
            self.assertIsNone(health["_secret_on_line"](line), line)
        self.assertTrue(health["_secret_on_line"]("token = \"" + "aB32" * 3 + "\""))

    def test_unmodified_quickstart_scripts_have_no_findings(self):
        with tempfile.TemporaryDirectory() as folder:
            for file in ("templates/health_check.py", "templates/reconcile.py",
                         "extras/memory-governance/memory_governance.py", "extras/memory-mcp/wallaby_memory_mcp.py"):
                (Path(folder) / Path(file).name).write_bytes((ROOT / file).read_bytes())
            self.assertEqual(health["scan_secrets"](folder)[0], [])

    def test_tracked_credential_names_are_reported_by_path(self):
        tracked = {"config/" + name for name in (".netrc", ".npmrc", ".pypirc", ".env.test",
                   "id_rsa", "id_ed25519", "server.pem", "tls.key", "cert.pfx", ".pgpass")}
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                health["scan_secrets"].__globals__, _git_tracked_files=lambda root: tracked):
            findings, _ = health["scan_secrets"](folder)
        self.assertEqual(findings, ["tracked credential file: " + rel for rel in sorted(tracked)])
        for rel in tracked:
            self.assertTrue(writers[0]["SECRET_NAME_RE"].search(Path(rel).name))

    def test_git_keeps_utf8_names_for_tracked_files_and_content(self):
        with tempfile.TemporaryDirectory() as folder:
            config = Path(folder) / "配置"
            config.mkdir()
            path = config / ".npmrc"
            path.write_bytes(b"")
            doc = config / "记录.md"
            doc.write_text("github_pat_" + "A" * 42, encoding="utf-8")
            subprocess.run(["git", "init", "-q", folder], check=True)
            subprocess.run(["git", "-C", folder, "add", "-f", "--", "配置"], check=True)
            findings, used_git = health["scan_secrets"](folder)
            self.assertTrue(used_git)
            self.assertEqual(findings, ["tracked credential file: " + str(path.relative_to(folder)),
                                        str(doc.relative_to(folder)) + ":1: possible GitHub token"])

    def test_ledger_keeps_its_extra_short_and_embedded_masks(self):
        ledger = writers[-1]["ledger_redact"]
        self.assertNotIn("ab12", ledger("token=" + "ab12"))
        self.assertNotIn("A" * 18, ledger("prefixsk-" + "A" * 18))
