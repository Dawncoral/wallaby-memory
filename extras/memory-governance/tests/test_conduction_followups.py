#!/usr/bin/env python3
"""Tests for the 1.5.0 conduction follow-ups: scan.skip, the old claim left behind by a resolved contradiction,
and the findings record (doctor --record, and verify naming what is new since a receipt opened).

Every test builds a synthetic project in a temporary directory; nothing touches a real project. Dates that reach
an assertion are passed in (--date), so the tests do not depend on today's date.
Run: python3 -m unittest tests.test_conduction_followups   (from extras/memory-governance/)
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[0] / "memory_governance.py"

RULES = "# Rules\n\n- Deploys go out on Fridays.\n- Old rule kept on purpose (C-002): Deploys go out on Fridays.\n"
MAP_GHOST = "# Map\n\n| Component | Keywords | Details |\n|---|---|---|\n| Notes | notes | `gone/notes.md` |\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="memory-followups-test-")
        self.root = Path(self.tmp.name)
        self.cli("init")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, ok=0):
        r = subprocess.run([sys.executable, str(CLI), "--target", str(self.root), *args], text=True,
                           capture_output=True, encoding="utf-8")
        if ok is not None:
            self.assertEqual(r.returncode, ok, f"{args}\n{r.stdout}\n{r.stderr}")
        return (r.stdout + r.stderr).strip()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def impact_config(self, **extra):
        p = self.root / ".memory" / "impact.json"
        cfg = json.loads(p.read_text(encoding="utf-8"))
        cfg.update(extra)
        p.write_text(json.dumps(cfg), encoding="utf-8")

    def add_contradiction(self):
        return self.cli("contradict", "add", "--old", "Deploys go out on Fridays.", "--new", "Deploys go out on Tuesdays.",
                        "--evidence", "team call")


class ResidueTests(Base):
    def setUp(self):
        super().setUp()
        self.write("AGENTS.md", RULES)
        self.write("LOG.md", "- [2026-12-01] Deploys go out on Fridays.\n")

    def test_add_names_where_the_old_claim_sits(self):
        out = self.add_contradiction()
        self.assertIn("ADDED C-002 open", out)
        self.assertIn("old claim still in AGENTS.md:3", out)
        self.assertNotIn("AGENTS.md:4", out, "a line naming the ID keeps the claim on purpose")
        self.assertNotIn("LOG.md", out, "the log is history, not a current file")

    def test_check_fails_on_an_open_contradiction_and_on_residue(self):
        self.add_contradiction()
        self.assertIn("OPEN CONTRADICTIONS 1", self.cli("contradict", "check", ok=1))
        out = self.cli("contradict", "resolve", "--id", "C-002", "--evidence", "AGENTS.md updated")
        self.assertIn('C-002 "Deploys go out on Fridays" AGENTS.md:3', out)
        out = self.cli("contradict", "check", ok=1)
        self.assertTrue(out.startswith("RESIDUE 1:"), out)
        self.write("AGENTS.md", "# Rules\n\n- Deploys go out on Tuesdays.\n")
        self.assertIn("No open contradictions", self.cli("contradict", "check"))

    def test_doctor_counts_residue_and_exits_1(self):
        self.add_contradiction()
        self.cli("contradict", "resolve", "--id", "C-002", "--evidence", "AGENTS.md updated")
        out = self.cli("doctor", ok=1)
        self.assertIn("CONTRADICTIONS open=0 residue=1 (contradict check lists them)", out)

    def test_short_claims_are_not_scanned(self):
        out = self.cli("contradict", "add", "--old", "Fri", "--new", "Tue", "--evidence", "x")
        self.assertIn("NOTE", out)
        self.assertNotIn("old claim still in", out)

    def test_phrase_narrows_what_counts_as_the_old_claim(self):
        out = self.cli("contradict", "add", "--old", "We said deploys go out on Fridays at noon.", "--new", "Tuesdays",
                       "--evidence", "x", "--phrase", "on Fridays")
        self.assertIn("old claim still in AGENTS.md:3", out)


class ScanSkipTests(Base):
    def setUp(self):
        super().setUp()
        self.write("notes.md", "old-name here\n")
        self.write("tmp/copy.md", "old-name here\n")

    def test_skip_drops_matches_and_says_so(self):
        out = self.cli("impact", "--event", "document", "--terms", "old-name")
        self.assertIn("tmp/copy.md", out)
        self.impact_config(scan={"skip": ["tmp/"]})
        out = self.cli("impact", "--event", "document", "--terms", "old-name")
        self.assertIn("SCOPE also skips tmp/ (impact.json scan.skip)", out)
        self.assertIn("MATCHES 1", out)
        self.assertNotIn("tmp/copy.md", out)

    def test_a_skip_that_is_not_a_list_is_refused(self):
        self.impact_config(scan={"skip": "tmp/"})
        out = self.cli("impact", "--event", "document", "--terms", "old-name", ok=2)
        self.assertIn("scan.skip needs a list of path patterns", out)

    def test_skipped_files_hold_no_residue(self):
        self.write("AGENTS.md", "# Rules\n\n- Deploys go out on Tuesdays.\n")
        self.write("tmp/AGENTS.md", RULES)
        self.impact_config(scan={"skip": ["tmp/"]})
        self.add_contradiction()
        self.cli("contradict", "resolve", "--id", "C-002", "--evidence", "x")
        self.assertIn("No open contradictions", self.cli("contradict", "check"))


class FindingsTests(Base):
    def setUp(self):
        super().setUp()
        self.write("README.md", "# Demo\n")   # the default premise wants it; without it that is a finding too

    def test_plain_doctor_writes_nothing(self):
        self.write("MAP.md", MAP_GHOST)
        out = self.cli("doctor", ok=1)
        self.assertIn("FINDINGS 1; doctor --record keeps the day each was first seen", out)
        self.assertFalse((self.root / ".memory" / "findings.json").exists())

    def test_record_then_show_what_changed(self):
        self.write("MAP.md", MAP_GHOST)
        self.cli("doctor", "--record", "--date", "2026-12-01", ok=1)
        saved = json.loads((self.root / ".memory" / "findings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["recorded_on"], "2026-12-01")
        self.assertEqual([v["first_seen"] for v in saved["findings"].values()], ["2026-12-01"])
        self.write("notes2.md", "x\n")
        self.write("MAP.md", MAP_GHOST + "| Other | other | `gone/other.md` |\n")
        out = self.cli("doctor", ok=1)
        self.assertIn("FINDINGS 2: 1 new, 0 gone since 2026-12-01; the oldest was first seen 2026-12-01", out)
        self.assertIn("NEW ghost MAP.md:6", out)
        self.write("MAP.md", "# Map\n")
        out = self.cli("doctor", "--record", "--date", "2026-12-08")
        self.assertIn("FINDINGS 0: 0 new, 1 gone since 2026-12-01", out, "what was fixed since the record is named once")
        out = self.cli("doctor")
        self.assertNotIn("FINDINGS", out.replace("DOCTOR", ""), "nothing found and nothing gone: no findings line")

    def test_a_finding_keeps_the_day_it_was_first_seen(self):
        self.write("MAP.md", MAP_GHOST)
        self.cli("doctor", "--record", "--date", "2026-12-01", ok=1)
        self.cli("doctor", "--record", "--date", "2026-12-09", ok=1)
        saved = json.loads((self.root / ".memory" / "findings.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["recorded_on"], "2026-12-09")
        self.assertEqual([v["first_seen"] for v in saved["findings"].values()], ["2026-12-01"])

    def test_bad_date_is_refused(self):
        self.cli("doctor", "--record", "--date", "12/01/2026", ok=2)

    def test_verify_names_findings_new_since_the_receipt_opened(self):
        self.write("notes.md", "notes\n")
        out = self.cli("route", "remove the notes page", "--paths", "notes.md", "--event", "file_move", "--record")
        self.assertIn("RECEIPT R-000001 pending", out)
        self.write("MAP.md", MAP_GHOST)
        out = self.cli("verify")
        self.assertIn("NEW since the receipt opened: 1 finding(s); check whether this change caused them", out)
        self.assertIn("ghost MAP.md:5 Notes", out)
        self.assertIn("VERIFIED R-000001", out)
        receipts = (self.root / ".memory" / "receipts.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertTrue(any("new_findings" in json.loads(x) for x in receipts if x.strip()))

    def test_verify_is_quiet_when_nothing_is_new(self):
        self.write("MAP.md", MAP_GHOST)
        self.write("notes.md", "notes\n")
        self.cli("route", "remove the notes page", "--paths", "notes.md", "--event", "file_move", "--record")
        out = self.cli("verify")
        self.assertNotIn("NEW since the receipt opened", out)


if __name__ == "__main__":
    unittest.main()
