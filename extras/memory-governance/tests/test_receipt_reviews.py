"""A review closes one route receipt. It never clears the project's standing premise."""
import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import memory_governance as mg  # noqa: E402


class ReceiptReviews(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.call("init")
        (self.root / "README.md").write_text("Draft\n", encoding="utf-8")
        self.config = self.root / ".memory/premises.json"
        self.receipts = self.root / ".memory/receipts.jsonl"
        self.premise = dict(id="P-123", assertion="Editor approved the draft.", level="P1",
                            owner="editor", detection="Read the editorial decision.",
                            failure_signal={"type": "manual"}, depends_on=["README.md"])
        self.note = self.root / "decision-73.md"
        self.note.write_text("Editor approved the proposed changes.", encoding="utf-8")
        self.approval = dict(id="P-123", evidence=self.note.name, reviewer="Editor", approved=True)

    def call(self, *args, code=0, data=""):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(sys, "stdin", io.StringIO(data)):
            got = mg.main(["--target", str(self.root), *args])
        self.assertEqual(code, got, err.getvalue() + out.getvalue())
        return json.loads(out.getvalue()) if "--json" in args and out.getvalue() else out.getvalue()

    def configure(self, *rows):
        self.config.write_text(json.dumps({"version": 1, "premises": rows}), encoding="utf-8")

    def start(self, *extra, terms=()):
        self.configure(self.premise, *extra)
        route = self.call("route", "edit", "--event", "mechanism", "--paths", "README.md",
                          "--record", "--json", *terms)
        self.rid = route["receipt"]["id"]
        self.before = self.receipts.read_bytes()
        return self.rid

    def review(self, *reviews, code=0):
        data = json.dumps({"receipt": self.rid, "reviews": list(reviews)})
        return self.call("verify", "--receipt", self.rid, "--review", "--json", data=data, code=code)

    def test_manual_p0_and_p1_remain_open_until_this_receipt_has_a_review(self):
        second = dict(self.premise, id="P-124", level="P0")
        self.start(second, dict(self.premise, id="P-125", depends_on=["other/*"]))
        required = self.call("verify", "--json", code=1)
        self.assertEqual((required["mechanical"], required["status"]), ("passed", "pending"))
        self.assertEqual([r["id"] for r in required["required_reviews"]], ["P-123", "P-124"])
        self.assertEqual(required["required_reviews"][0]["owner"], "editor")
        retry = self.call("verify", "--receipt", self.rid, code=1)
        self.assertIn("P-124 P0 UNVERIFIED", retry)
        self.assertIn("Read the editorial decision.", retry)
        self.assertIn("pending=1", self.call("doctor", "--skip-scripts", code=1))
        self.assertEqual(self.receipts.read_bytes(), self.before)
        self.review(self.approval, code=1)
        self.assertEqual(self.receipts.read_bytes(), self.before)
        approvals = [self.approval, dict(self.approval, id="P-124")]
        result = self.review(*approvals)
        self.assertEqual(result["status"], "verified")
        saved = mg.read_receipts(self.root)[-1]["reviews"]
        expected = hashlib.sha256(self.note.read_bytes()).hexdigest()
        self.assertEqual(saved, [dict(row, sha256=expected) for row in approvals])
        self.assertEqual(self.call("verify", "--json")["status"], "no_pending")
        self.assertEqual(self.call("verify", "--receipt", self.rid, "--json")["status"], "already_verified")
        self.review(*approvals, code=2)
        self.assertIn("UNVERIFIED", self.call("premise", "check", code=1))
        self.start()
        self.call("verify", code=1)

    def test_p2_is_advisory_and_unrelated_checks_stay_out(self):
        self.premise["level"] = "P2"
        self.start(dict(self.premise, id="P-125", level="P0", depends_on=["other/*"]))
        reply = self.call("verify", "--json")
        self.assertEqual(reply["required_reviews"], [])
        self.assertIn("PREMISE P-123 P2 UNVERIFIED", str(reply["notes"]))
        self.assertNotIn("P-125", str(reply))

    def test_legacy_warning_can_be_closed_without_rewriting_history(self):
        rid = self.start()
        legacy = json.loads(self.before)
        del legacy["premise_levels"]
        self.receipts.write_text(json.dumps(legacy) + "\n", encoding="utf-8")
        mg.append_receipt(self.root, dict(type="verification", receipt=rid, status="verified",
                                         notes=["PREMISE P-123 P1 UNVERIFIED: manual evidence required"]))
        history = self.receipts.read_bytes()
        self.call("verify", "--receipt", rid, code=1)
        self.assertIn("pending=1", self.call("doctor", "--skip-scripts", code=1))
        self.call("verify", code=1)
        self.review(self.approval)
        self.assertTrue(self.receipts.read_bytes().startswith(history))
        self.assertEqual(mg.pending_receipts(mg.read_receipts(self.root)), [])

    def test_configuration_drift_cannot_clear_an_open_check(self):
        self.start()
        self.config.unlink()
        self.call("verify", code=1)
        for row in [dict(self.premise, level="P2"), dict(self.premise, status="retired"),
                    dict(self.premise, id="P-999")]:
            self.configure(row)
            self.assertEqual(self.call("verify", "--json", code=1)["mechanical"], "blocked")
        self.configure(dict(self.premise, depends_on=["moved/*"]))
        self.call("verify", code=1)
        self.assertEqual(self.receipts.read_bytes(), self.before)

    def test_bad_approvals_do_not_write_or_count_as_evidence(self):
        self.start()
        for patch in ({"id": "P-000"}, {"approved": False}, {"approved": 1}, {"reviewer": ""},
                      {"evidence": "   "}, {"evidence": "TBD"}, {"reviewer": ["me"]}, {"extra": 0}):
            self.review(dict(self.approval, **patch), code=2)
        self.review(self.approval, self.approval, code=2)
        wrong = json.dumps({"receipt": "R-999999", "reviews": [self.approval]})
        self.call("verify", "--receipt", self.rid, "--review", data=wrong, code=2)
        self.call("verify", "--review", data=wrong, code=2)
        self.assertEqual(self.receipts.read_bytes(), self.before)

    def test_approval_needs_a_local_review_document(self):
        self.start()
        for path in ("../notes.md", ".memory/events.jsonl", "missing.md", "secret.md"):
            self.review(dict(self.approval, evidence=path), code=2)
        self.note.write_bytes(b"  ")
        self.review(self.approval, code=2)
        self.assertEqual(self.receipts.read_bytes(), self.before)

    def test_manual_approval_cannot_clear_a_mechanical_failure(self):
        signal = dict(type="text_contains", path="README.md", value="Final")
        self.start(dict(self.premise, id="P-222", failure_signal=signal), terms=["--terms", "Draft"])
        blocked = self.review(self.approval, code=1)
        self.assertEqual(blocked["mechanical"], "blocked")
        self.assertIn("P-222", str(blocked["blocked"]))
        self.review(dict(self.approval, id="P-222"), code=2)
        self.assertEqual(self.receipts.read_bytes(), self.before)
        (self.root / "README.md").write_text("Final\n", encoding="utf-8")
        self.review(self.approval)

    def test_several_receipts_are_listed_in_json(self):
        ids = [self.start(), self.start()]
        result = self.call("verify", "--json", code=2)
        self.assertEqual(result, {"status": "select", "receipts": ids})
