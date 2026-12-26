"""Offline replay checks with fictional reports. No model, credentials or repository are needed."""
import copy
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import memory_governance as mg  # noqa: E402


CUE = "Use this for requests to check captions."
DESCRIPTION = "Checks captions for recorded talks. " + CUE + " Skip it for slides."
HEADER = "---\nname: subtitle-check\ndescription: " + DESCRIPTION + "\n---\n"
TARGET = "Are the subtitles accurate?"
CONTROL = "Can you check my slides?"
REPORT = {"summary": {"passed": 2, "total": 2}, "results": [
    {"query": TARGET, "should_trigger": True, "triggers": 2, "runs": 3, "pass": True},
    {"query": CONTROL, "should_trigger": False, "triggers": 0, "runs": 3, "pass": True},
]}


class ReplayTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.skill = self.root / "skills/subtitle-check/SKILL.md"
        self.report = self.skill.parent / "evals/results.json"
        self.report.parent.mkdir(parents=True)
        self.skill.write_text(HEADER, encoding="utf-8")
        self.save(REPORT)

    def save(self, data):
        self.report.write_text(json.dumps(data), encoding="utf-8")

    def call(self, *args, incoming="", status=0):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(sys, "stdin", io.StringIO(incoming)):
            code = mg.main(["--target", str(self.root), "replay", *args])
        self.assertEqual(code, status, err.getvalue())
        if status:
            self.assertFalse(out.getvalue())
            return err.getvalue()
        return json.loads(out.getvalue()) if set(args) & {"--json", "--score", "--prepare"} else out.getvalue()

    def snapshot(self):
        return {str(f.relative_to(self.root)): f.read_bytes() if f.is_file() else None for f in self.root.rglob("*")}

    def trial(self, *options):
        plan = self.call("--prepare", *options)
        responses = [{"session": "run-" + str(i), "id": j["id"],
                      "choices": [q == TARGET for q in j["requests"]]} for i, j in enumerate(plan["jobs"])]
        return plan, dict(receipt=plan["receipt"], nonce=plan["nonce"], answers=responses)

    def test_aggregate_pass_still_has_a_miss(self):
        summary = self.call("--json")["candidates"][0]
        self.assertEqual((summary["wrong"], summary["runs"], summary["sentence"]), (1, 3, CUE))
        self.assertIn("1/3 wrong", self.call())
        self.assertEqual(self.call("--source", "unknown", "--json")["candidates"], [])

    def test_one_sentence_diff_hidden_labels_and_read_only(self):
        before = self.snapshot()
        plan, responses = self.trial()
        self.assertEqual(len(plan["jobs"]), 8)
        self.assertEqual(len({j["id"] for j in plan["jobs"]}), 8)
        for j in plan["jobs"]:
            self.assertEqual(set(j), {"id", "task", "skill", "description", "requests"})
            self.assertIn(j["requests"], ([TARGET], [CONTROL, TARGET]))
            self.assertNotIn("should_trigger", json.dumps(j))
        self.assertEqual({j["description"] for j in plan["jobs"]}, {DESCRIPTION, DESCRIPTION.replace(CUE + " ", "")})
        result = self.call("--score", incoming=json.dumps(responses))
        self.assertEqual(result["verdict"], "no_loss_seen")
        self.assertNotIn("name_only", result)
        self.assertEqual(before, self.snapshot())
        self.assertNotEqual(plan["receipt"], self.trial()[0]["receipt"])

    def test_losing_a_control_counts_even_when_the_original_request_passes(self):
        plan, data = self.trial("--probe")
        self.assertEqual(len(plan["jobs"]), 12)
        for job, reply in zip(plan["jobs"], data["answers"]):
            if len(reply["choices"]) > 1 and job["description"] and CUE not in job["description"]:
                reply["choices"][0] = True
        result = self.call("--score", "--probe", incoming=json.dumps(data))
        self.assertEqual(result["verdict"], "keep")
        self.assertEqual(result["by_row"][1]["correct"], {"kept": 2, "omitted": 0, "name_only": 2})
        self.assertEqual(result["correct"]["omitted"]["batch_target"], 2)
        self.assertIn("different plan", self.call("--score", incoming=json.dumps(data), status=2))

    def test_no_loss_on_one_cue_does_not_clear_the_rest_of_the_description(self):
        plan, data = self.trial("--probe")
        for job, reply in zip(plan["jobs"], data["answers"]):
            if not job["description"]:
                reply["choices"][-1] = False
        result = self.call("--score", "--probe", incoming=json.dumps(data))
        self.assertEqual(result["name_only"], "missed_a_request")
        self.assertIn("Other description text", result["action"])

    def test_inconsistent_repeats_and_misses(self):
        plan, data = self.trial()
        data["answers"][0]["choices"][-1] = False
        self.assertEqual(self.call("--score", incoming=json.dumps(data))["verdict"], "inconclusive")
        for reply in data["answers"]:
            reply["choices"][-1] = False
        self.assertEqual(self.call("--score", incoming=json.dumps(data))["verdict"], "missed_in_both")
        for job, reply in zip(plan["jobs"], data["answers"]):
            if CUE not in job["description"]:
                reply["choices"][-1] = True
        self.assertEqual(self.call("--score", incoming=json.dumps(data))["verdict"], "review_wording")

    def test_incomplete_reused_or_mixed_replies_fail_closed(self):
        _, data = self.trial()
        first = data["answers"][0]
        for patch in ({"session": ""}, {"session": first["session"]}, {"id": first["id"]}, {"id": "other"},
                      {"choices": [1]}, {"choices": []}, {"choices": ["true"]}, {"choices": [True] * 3}):
            with self.subTest(patch=patch):
                invalid = copy.deepcopy(data)
                invalid["answers"][1].update(patch)
                self.call("--score", incoming=json.dumps(invalid), status=2)
        fresh = self.trial()[1]
        fresh["answers"] = data["answers"]
        self.call("--score", incoming=json.dumps(fresh), status=2)
        data["answers"].pop()
        self.call("--score", incoming=json.dumps(data), status=2)
        self.call("--score", incoming='{"nonce":"x","nonce":"y"}', status=2)
        self.call("--score", incoming=" " * (mg.MAX_FILE_BYTES + 1), status=2)

    def test_changed_source_or_skill_invalidates_the_run(self):
        for f in (self.report, self.skill):
            replies = self.trial()[1]
            f.write_bytes(f.read_bytes() + b"\n")
            self.assertIn("changed inputs", self.call("--score", incoming=json.dumps(replies), status=2))


    def test_mixed_contexts_are_not_pooled(self):
        self.save({"cases": [
            dict(prompt=TARGET, should_trigger=True, triggered=False),
            dict(prompt=TARGET, should_trigger=False, triggered=True, context="project"),
            dict(prompt=CONTROL, should_trigger=False, triggered=False, context="neutral"),
            dict(prompt="another request", should_trigger=True, triggered=False, error="timeout"),
        ]})
        plan = self.call("--prepare")
        self.assertIn("excluded 2", plan["gaps"][0])
        self.assertEqual(plan["candidates"][0]["batch"], 2)
        self.assertNotIn("another request", json.dumps(plan))

    def test_all_formats_still_require_observations_and_an_opposite_case(self):
        for root, count, runs in [("queries", "triggered", "runs"), ("query_results", "trigger_count", "run_count")]:
            self.save({root: [dict(query=q, should_trigger=want, **{count: 1, runs: 1}) for q, want in
                              [(CONTROL, False), (TARGET, True)]]})
            self.assertEqual(self.call("--json")["candidates"][0]["sentence"], "Skip it for slides.")
        for rows in ([], [{"query": TARGET, "should_trigger": True}],
                     [REPORT["results"][0]], REPORT["results"] * 2,
                     [dict(query=q, should_trigger=b, triggered=b) for q, b in ((TARGET, True), (CONTROL, False))]):
            self.save(rows)
            self.assertFalse(self.call("--json")["candidates"])
            self.call("--prepare", status=2)

    def test_invalid_labels_counts_and_rates(self):
        for patch in ({"runs": 0}, {"runs": -1}, {"runs": 1}, {"runs": True}, {"triggers": False},
                      {"should_trigger": 1}, {"trigger_rate": 0.1}, {"prompt": "other"}, {"query": ""},
                      {"query": CONTROL.upper()}, {"query": "Expected answer: False"}):
            data = copy.deepcopy(REPORT)
            data["results"][0].update(patch)
            self.save(data)
            self.assertFalse(self.call("--json")["candidates"], patch)

    def test_never_guess_a_missing_or_mismatched_skill(self):
        self.save(dict(REPORT, skill_name="other"))
        self.assertIn("ambiguous", self.call())
        self.skill.unlink()
        self.assertFalse(self.call("--json")["candidates"])

    def test_names_can_change_only_with_identical_text_and_a_unique_match(self):
        self.save(dict(REPORT, skill_name="previous", description=DESCRIPTION))
        self.report.rename(self.root / "trigger-results.json")
        self.assertIn("same description", self.call())
        second = self.root / "other" / "SKILL.md"
        second.parent.mkdir()
        second.write_bytes(self.skill.read_bytes())
        self.assertFalse(self.call("--json")["candidates"])

    def test_exclude_credentials_linked_files_and_project_exclusions(self):
        example = "someone@example.org"
        self.save([dict(query=example, should_trigger=True, triggered=False), REPORT["results"][1]])
        answer = self.call("--json")
        self.assertNotIn(example, json.dumps(answer))
        self.assertFalse(answer["candidates"])
        self.save(REPORT)
        config = self.root / ".memory"
        config.mkdir()
        settings = config / "impact.json"
        settings.write_text('{"scan":{"skip":["skills/"]}}', encoding="utf-8")
        self.assertFalse(self.call("--json")["candidates"])
        settings.write_text("{", encoding="utf-8")
        self.call("--json", status=2)
        settings.unlink()
        self.report.rename(self.root / "private-key-trigger.json")
        self.assertNotIn("private-key", json.dumps(self.call("--json")))

    @unittest.skipIf(os.name == "nt", "creating a symlink can require elevated privileges on Windows")
    def test_does_not_follow_links(self):
        real = self.root / "data"
        self.report.rename(real)
        for symlink in (True, False):
            if symlink:
                self.report.symlink_to(real)
            else:
                os.link(real, self.report)
            self.assertIn("regular file", self.call())
            self.report.unlink()

    def test_malformed_files_and_unsupported_headers_give_no_plan(self):
        for raw in [b"{", b"\xff", b" " * (mg.MAX_FILE_BYTES + 1), b"[" * 5000, b'{"queries":1,"queries":[]}']:
            self.report.write_bytes(raw)
            self.assertFalse(self.call("--json")["candidates"])
        self.save(REPORT)
        for text in ("", HEADER.replace(CUE, "Use only if you have permission for this."),
                     HEADER.replace(CUE, CUE + " " + CUE), HEADER.replace("description:", "description: !!tag"),
                     HEADER.replace("name: ", "name: other\nname: ")):
            self.skill.write_text(text, encoding="utf-8")
            self.assertFalse(self.call("--json")["candidates"])

    def test_folded_and_quoted_descriptions(self):
        for text in (">-\n  " + DESCRIPTION.replace(CUE, "\n  " + CUE), json.dumps(DESCRIPTION)):
            self.skill.write_text(HEADER.replace(DESCRIPTION, text), encoding="utf-8")
            self.assertEqual(self.call("--json")["candidates"][0]["sentence"], CUE)

    def test_failure_log_uses_only_explicit_decisions_and_skips_examples(self):
        self.report.unlink()
        log = self.root / "FAILURES.md"
        block = ("### F-008 · Missing\n- **Trigger**: " + TARGET + "\n- **Observed**: Skipped subtitle-check\n"
                 "- **Expected**: Load subtitle-check\n- **Fix**: This is never part of the input.\n")
        other = block.replace("F-008", "F-009").replace(TARGET, CONTROL).replace("Skipped", "Loaded").replace(
            "Load subtitle-check", "Skip subtitle-check")
        prose = "### F-010 · Unclear\n- **Expected**: Stay on topic.\n"
        log.write_text("```markdown\n" + block + "```\n" + block + other + prose, encoding="utf-8")
        self.assertIn("F-010", self.call())
        data = self.call("--source", "FAILURES.md", "--skill", "subtitle-check", "--prepare")
        self.assertEqual(data["candidates"][0]["row"], "F-008")
        self.assertNotIn("part of the input", json.dumps(data))

    def test_single_failure_gets_a_control_from_existing_queries(self):
        log = self.root / "FAILURES.md"
        log.write_text("### F-019 · Missing\n- **Trigger**: " + TARGET +
                       "\n- **Observed**: skipped subtitle-check\n- **Expected**: load subtitle-check\n", encoding="utf-8")
        self.save([dict(query=CONTROL, should_trigger=False)])
        plan, data = self.trial()
        self.assertEqual(plan["candidates"][0]["failure"], "FAILURES.md F-019")
        self.assertFalse(plan["gaps"])
        self.assertIn([CONTROL, TARGET], [j["requests"] for j in plan["jobs"]])
        self.save([dict(query=TARGET, should_trigger=False), dict(query=CONTROL, should_trigger=False)])
        self.assertIn("conflicts with", self.call())
        self.call("--prepare", status=2)
        log.write_bytes(log.read_bytes() * 2)
        self.assertIn("duplicate failure", self.call())

    def test_minimum_opposite_representation_and_batch_bound(self):
        rows = [dict(query=f"check subtitles {n}", should_trigger=True, triggered=True) for n in range(32)]
        self.save(REPORT["results"] + rows)
        plan, data = self.trial()
        largest = max((j["requests"] for j in plan["jobs"]), key=len)
        self.assertEqual(len(largest), 8)
        self.assertIn(CONTROL, largest)
        self.assertEqual(largest[-1], TARGET)


if __name__ == "__main__":
    unittest.main()
