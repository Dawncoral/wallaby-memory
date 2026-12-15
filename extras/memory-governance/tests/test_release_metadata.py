#!/usr/bin/env python3
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEXT_SUFFIXES = {".md", ".py", ".json", ".toml", ".yml", ".yaml", ".txt", ".sample", ".cfg"}


def release() -> str:
    """The newest version in CHANGELOG.md, released or not: every shipped number below has to match it."""
    return re.search(r"^## (\d+\.\d+\.\d+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M).group(1)


def constant(rel: str, name: str) -> str:
    return re.search(r'^%s = "([^"]+)"' % name, (ROOT / rel).read_text(encoding="utf-8"), re.M).group(1)


class ReleaseMetadataTests(unittest.TestCase):
    def test_quickstart_and_health_check_markers(self):
        """A marker moves only when its file changes: all three took the Apache-2.0 header in 1.5.3."""
        for rel, ver in (
            ("extras/memory-governance/quickstart.py", "1.5.3"),
            ("templates/health_check.py", "1.5.3"),
            ("skills/agent-memory-rules/scripts/health_check.py", "1.5.3"),
            ("templates/reconcile.py", "1.5.3"),
            ("skills/agent-memory-rules/scripts/reconcile.py", "1.5.3"),
        ):
            with self.subTest(path=rel):
                self.assertIn("# wallaby-agent-rules " + ver, (ROOT / rel).read_text(encoding="utf-8").splitlines()[:3])

    def test_mcp_version_matches_its_readme(self):
        server = constant("extras/memory-mcp/wallaby_memory_mcp.py", "SERVER_VERSION")
        readme = (ROOT / "extras/memory-mcp/README.md").read_text(encoding="utf-8")
        self.assertIn("Server version %s." % server, readme)

    def test_every_shipped_version_follows_the_changelog(self):
        """A server that ships with an older release number than the memory files tells users to update it
        (found 2026-12-09: 1.4.6 files against a server still saying 1.4.5). One release number, checked here."""
        ver = release()
        mcp = "extras/memory-mcp/wallaby_memory_mcp.py"
        self.assertEqual(constant(mcp, "RULES_VERSION"), ver)
        doc = next(ln for ln in (ROOT / mcp).read_text(encoding="utf-8").splitlines() if ln.startswith('"""'))
        self.assertIn("ships with wallaby-memory %s)" % ver, doc)
        self.assertEqual(constant("extras/memory-cli/wallaby_memory.py", "VERSION"), ver)
        self.assertEqual(constant("extras/memory-governance/memory_governance.py", "VERSION"), ver)
        npm = json.loads((ROOT / "extras/memory-cli/npm/package.json").read_text(encoding="utf-8"))
        self.assertEqual(npm["version"], ver)

    def test_links_use_the_new_name_and_markers_keep_the_old_one(self):
        """1.5.0 renamed the repository to wallaby-memory. No shipped file links to the old address; the first-line
        marker keeps the old name, because the upgrade check and the Memory MCP recognize installs by it."""
        old = "Dawncoral/" + "wallaby-agent-rules"
        skip_dirs = {"upgrade", "node_modules", "__pycache__"}
        found = []
        for path in sorted(ROOT.rglob("*")):
            parts = path.relative_to(ROOT).parts
            if (not path.is_file() or path.name == "CHANGELOG.md" or path.suffix not in TEXT_SUFFIXES
                    or any(p.startswith(".") or p in skip_dirs for p in parts[:-1])):
                continue
            if old in path.read_text(encoding="utf-8", errors="replace"):
                found.append("/".join(parts))
        self.assertEqual(found, [])
        for rel in ("README.md", "PROMPT.md", "extras/memory-cli/npm/package.json",
                    "extras/memory-cli/pypkg/pyproject.toml", "skills/agent-memory-rules/SKILL.md"):
            with self.subTest(path=rel):
                self.assertIn("Dawncoral/wallaby-memory", (ROOT / rel).read_text(encoding="utf-8"))
        self.assertIn('MARKER_RE = re.compile(r"wallaby-agent-rules\\s+',
                      (ROOT / "extras/memory-mcp/wallaby_memory_mcp.py").read_text(encoding="utf-8"))
        self.assertTrue((ROOT / "templates/INDEX.md").read_text(encoding="utf-8").startswith("<!-- wallaby-agent-rules "))

    def test_license_is_apache_2_everywhere_it_is_declared(self):
        """1.5.3 moved from MIT with the Commons Clause to Apache-2.0. LICENSE is the unedited text GitHub and the
        package indexes recognize, NOTICE names the copyright holder, both packages declare it and carry both files,
        and every script a project gets says so in its header."""
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").lstrip().startswith("Apache License\n"))
        self.assertIn("WALLABY DATA PTY LTD", (ROOT / "NOTICE").read_text(encoding="utf-8"))
        npm = json.loads((ROOT / "extras/memory-cli/npm/package.json").read_text(encoding="utf-8"))
        self.assertEqual(npm["license"], "Apache-2.0")
        self.assertIn("NOTICE", npm["files"])
        pyproject = (ROOT / "extras/memory-cli/pypkg/pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('license = "Apache-2.0"', pyproject)
        self.assertIn('license-files = ["LICENSE", "NOTICE"]', pyproject)
        for rel in ("extras/memory-cli/wallaby_memory.py", "extras/memory-governance/quickstart.py",
                    "extras/memory-governance/memory_governance.py", "extras/memory-mcp/wallaby_memory_mcp.py",
                    "templates/health_check.py", "templates/reconcile.py"):
            with self.subTest(path=rel):
                self.assertIn("# SPDX-License-Identifier: Apache-2.0",
                              (ROOT / rel).read_text(encoding="utf-8").splitlines()[:5])
        # Only the history may still name the old license: the root READMEs (what older releases keep) and CHANGELOG.
        history = {"README.md", "README.zh-CN.md", "CHANGELOG.md"}
        rels = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.md") if ".git" not in p.parts]
        self.assertEqual([r for r in rels if r not in history
                          and "Commons Clause" in (ROOT / r).read_text(encoding="utf-8")], [])

    def test_mcp_registry_entry_matches_the_packages(self):
        """server.json is what the release workflow publishes to the MCP Registry: its name is the one both packages
        prove they own (npm mcpName, the mcp-name line in the PyPI README), and its versions follow the release."""
        server = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))
        name = "io.github.Dawncoral/wallaby-memory"
        self.assertEqual(server["name"], name)
        self.assertLessEqual(len(server["description"]), 100)
        self.assertEqual(server["version"], release())
        npm = json.loads((ROOT / "extras/memory-cli/npm/package.json").read_text(encoding="utf-8"))
        self.assertEqual(npm["mcpName"], name)
        self.assertIn("<!-- mcp-name: %s -->" % name, (ROOT / "extras/memory-cli/README.md").read_text(encoding="utf-8"))
        kinds = {p["registryType"]: p for p in server["packages"]}
        self.assertEqual(set(kinds), {"pypi", "npm"})
        for p in kinds.values():
            self.assertEqual((p["identifier"], p["version"]), ("wallaby-memory", release()))
            self.assertEqual(p["transport"], {"type": "stdio"})
            self.assertEqual(p["packageArguments"][0], {"type": "positional", "value": "serve"})

    def test_readme_badges(self):
        for rel in ("README.md", "README.zh-CN.md"):
            with self.subTest(path=rel):
                self.assertIn("version-%s-blue.svg" % release(), (ROOT / rel).read_text(encoding="utf-8"))

    def test_release_workflow_publishes_only_from_an_approved_tag(self):
        """release.yml starts on a vX.Y.Z tag, or by hand with an existing one, builds from that tag,
        its publish job waits in the release environment, and it uses no token."""
        text = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
        trigger = text.split('"on":', 1)[1].split("\npermissions:", 1)[0]
        self.assertEqual(trigger.split()[:3], ["push:", "tags:", '["v*"]'])
        self.assertEqual([w for w in trigger.split()[3:] if w.endswith(":")],
                         ["workflow_dispatch:", "inputs:", "tag:", "description:", "required:"])
        build, publish = text.split("\n  publish:\n", 1)
        self.assertIn("grep -Eq '^v[0-9]+[.][0-9]+[.][0-9]+$'", build)
        self.assertIn("ref: refs/tags/${{ env.TAG }}", build)
        self.assertIn("\n    environment: release\n", publish)
        self.assertIn("\n      id-token: write\n", publish)
        self.assertNotIn("id-token", build)
        self.assertNotIn("secrets.", text)

    def test_release_workflow_can_finish_a_publish_that_failed_part_way(self):
        """A rerun skips a registry that already has the version, and the npm tarball path starts with ./:
        without it, npm reads dist-npm/<file> as a GitHub repository and refuses it (v1.5.1, 2026-12-15)."""
        publish = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8").split("\n  publish:\n", 1)[1]
        self.assertIn("skip-existing: true", publish)
        self.assertIn("registry.npmjs.org/wallaby-memory/${TAG#v}", publish)
        self.assertIn("npm publish ./dist-npm/", publish)
        self.assertNotIn("npm publish dist-npm/", publish)

    def test_changelog_dates_the_current_release(self):
        """A published release has a date in its CHANGELOG header. Work not released yet sits above it under "## Unreleased"."""
        headers = re.findall(r"^## .*$", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
        newest = headers[1] if headers[0] == "## Unreleased" else headers[0]
        self.assertRegex(newest, r"^## %s — \d{4}-\d{2}-\d{2}$" % re.escape(release()))

    def test_changelog_has_one_145_section(self):
        top = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## 1.4.4", 1)[0]
        self.assertIn("## 1.4.5 — 2026-11-20", top)
        self.assertNotIn("## 1.4.5 — unreleased", top)
        self.assertNotIn("Fewer words in `memory_locate`", top)

    def test_prompt_markers(self):
        """RELEASE_CHECKLIST step 6: the upgrade check knows the release and compares against its layout."""
        ver = release()
        for rel, fingerprint, layout in (("PROMPT.md", "  - **%s**: ", "Compare what exists against the %s layout"),
                                         ("PROMPT.zh-CN.md", "  - **%s**：", "拿现状对照 %s 布局")):
            with self.subTest(path=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertTrue(text.startswith("<!-- wallaby-agent-rules %s -->" % ver))
                self.assertIn(fingerprint % ver, text)
                self.assertIn(layout % ver, text)
        self.assertIn("scripts/reconcile.py exists with a marker older than 1.5.1",
                      (ROOT / "PROMPT.md").read_text(encoding="utf-8"))
        self.assertIn("scripts/reconcile.py 的版本标记早于 1.5.1", (ROOT / "PROMPT.zh-CN.md").read_text(encoding="utf-8"))

    def test_upgrade_prompt_offers_current_health_check(self):
        self.assertIn("health_check.py exists with a marker older than 1.5.1",
                      (ROOT / "PROMPT.md").read_text(encoding="utf-8"))
        self.assertIn("scripts/health_check.py 的版本标记早于 1.5.1",
                      (ROOT / "PROMPT.zh-CN.md").read_text(encoding="utf-8"))
        self.assertIn("worktrees whose `.git` is a file",
                      (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_cold_start_and_credential_ignore_rules(self):
        cold = (ROOT / "COLD_START.md").read_text(encoding="utf-8")
        self.assertTrue(cold.startswith("<!-- wallaby-agent-rules 1.4.5 -->"))
        self.assertIn("9-question interview", cold)
        self.assertIn("L3 — Closeout ritual", cold)
        ignores = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        for rule in (".credentials/", ".env", ".env.*", "!.env.example"):
            self.assertIn(rule, ignores)

    def test_ci_fetches_published_upgrade_fixtures(self):
        workflow = (ROOT / ".github" / "workflows" / "quickstart.yml").read_text(encoding="utf-8")
        self.assertIn("fetch-depth: 0", workflow)
        self.assertIn("ubuntu-24.04", workflow)
        self.assertIn("core.autocrlf false", workflow)


if __name__ == "__main__":
    unittest.main()
