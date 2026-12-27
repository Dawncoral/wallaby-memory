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

    def test_discovery_distinguishes_no_data_behavior_labels_and_mistakes(self):
        self.report.unlink()
        self.assertEqual(self.call("--json")["discovery"]["state"], "no_recognized_sources")
        self.assertIn("No recognized", self.call())
        self.report = self.root / "evals_subtitle-check.json"
        rows = [dict(input=TARGET, expect=["write a caption"], forbid=["guess"], passed=False),
                dict(input=CONTROL, expect=["review the deck"])]
        data = dict(skill="subtitle-check", cases=rows)
        self.save(data)
        before = self.snapshot()
        for options in ([], ["--baseline"]):
            report = self.call("--json", *options)
            self.assertEqual(report["candidates"], [])
            self.assertEqual(report["discovery"]["state"], "behavior_without_routing_evidence")
            self.assertEqual(report["discovery"]["behavior_rows"], 2)
            self.assertIn("should_trigger", report["gaps"][0])
            self.assertNotIn(TARGET, json.dumps(report))
        self.assertEqual(before, self.snapshot())
        rows[0]["should_trigger"], rows[1]["should_trigger"] = True, False
        self.save(data)
        self.assertEqual(self.call("--json")["discovery"]["state"], "labels_only")
        self.assertIn("--baseline", self.call())
        self.assertEqual(len(self.call("--baseline", "--prepare")["jobs"]), 2)
        del rows[0]["passed"]
        rows[0]["triggered"] = True
        self.save(data)
        self.assertEqual(self.call("--json")["discovery"]["state"], "observations_without_mistakes")
        rows[0]["triggered"] = False
        self.save(data)
        report = self.call("--json")
        self.assertEqual(report["discovery"]["state"], "recorded_mistakes")
        self.assertEqual(report["candidates"][0]["wrong"], 1)
        self.assertFalse(self.call("--baseline", "--json")["candidates"])

    def test_mixed_behavior_suite_needs_explicit_row_selection(self):
        rows = [dict(input=TARGET, should_trigger=True), dict(input="Check sync", expect=["ok"]),
                dict(input=CONTROL, should_trigger=False)]
        self.save(dict(cases=rows))
        self.assertEqual(self.call("--baseline", "--json")["discovery"]["state"], "select_labeled_rows")
        self.assertIn("--case", self.call())
        case = dict(rows=[1, 3], skill="skills/subtitle-check/SKILL.md",
                    source="skills/subtitle-check/evals/results.json")
        args = ["--case", "--baseline", "--prepare"]
        plan = self.call(*args, incoming=json.dumps({"case": case}))
        self.assertEqual(set(plan["jobs"][0]["requests"]), {TARGET, CONTROL})
        self.assertNotIn("Check sync", str(plan))
        bad = dict(case, rows=[2, 3])
        self.call(*args, incoming=json.dumps({"case": bad}), status=2)
        rows[0]["prompt"] = TARGET
        self.save(dict(cases=rows))
        self.call(*args, incoming=json.dumps({"case": case}), status=2)

    def test_discovery_exclusions_and_broken_eval_files(self):
        self.report.unlink()
        bad = self.root / "evals_cut.json"
        bad.write_text("{", encoding="utf-8")
        report = self.call("--json")
        self.assertEqual(report["discovery"]["state"], "no_usable_rows")
        self.assertEqual(len(report["gaps"]), 1)
        (self.root / ".memory").mkdir()
        (self.root / ".memory/impact.json").write_text(json.dumps({"scan": {"skip": [bad.name]}}), encoding="utf-8")
        self.assertEqual(self.call("--json")["discovery"]["sources"], 0)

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

    def spec(self, **kwargs):
        case = {"source": self.report.relative_to(self.root).as_posix(),
                "skill": self.skill.relative_to(self.root).as_posix(), "rows": [2, 1], "cue": CUE}
        case.update(kwargs)
        return case

    def prepare(self, spec, *options, status=0):
        return self.call("--case", "--prepare", *options, incoming=json.dumps({"case": spec}), status=status)

    def replies(self, plan, **fields):
        replies = [dict(id=j["id"], session=str(i), choices=[q == TARGET for q in j["requests"]])
                   for i, j in enumerate(plan["jobs"])]
        return dict(nonce=plan["nonce"], receipt=plan["receipt"], answers=replies, **fields)

    def test_case_can_select_one_phrase_and_share_the_same_context(self):
        before = self.snapshot()
        spec = self.spec(cue="for requests ", context="This project contains transcripts and a slide deck.")
        plan = self.prepare(spec)
        self.assertEqual(len(plan["jobs"]), 8)
        self.assertEqual({j["description"] for j in plan["jobs"]}, {DESCRIPTION, DESCRIPTION.replace(spec["cue"], "")})
        for job in plan["jobs"]:
            self.assertEqual(job["context"], spec["context"])
            self.assertEqual(set(job), {"id", "task", "skill", "description", "context", "requests"})
        data = self.replies(plan, case=spec)
        result = self.call("--case", "--score", incoming=json.dumps(data))
        self.assertEqual(result["verdict"], "no_loss_seen")
        self.assertEqual(result["by_row"][0]["source"], spec["source"])
        self.assertEqual(self.snapshot(), before)
        self.call("--score", incoming=json.dumps(data), status=2)
        for patch in [dict(cue=CUE), dict(context="A different project.")]:
            self.call("--case", "--score", incoming=json.dumps(dict(data, case=dict(spec, **patch))), status=2)

    def test_case_selection_never_supplies_answers(self):
        for patch in [dict(rows=[1, 2]), dict(rows=[2, True]), dict(rows=[1, 1]), dict(rows=[1, 3]),
                      dict(rows=[1] * 9), dict(rows=[0, 1]), dict(rows=[-1, 1]), dict(rows=[1]),
                      dict(rows=[2, dict(row=1, should_trigger=True)]), dict(cue=""), dict(cue="absent"),
                      dict(context="expected_answer: true"), dict(context="Label = false"), dict(record=None),
                      dict(context="someone@example.org"), dict(wrong=1), dict(skill=[]), dict(source=None)]:
            with self.subTest(patch=patch):
                self.prepare(self.spec(**patch), status=2)
        self.prepare(self.spec(), "--skill", "subtitle-check", status=2)
        self.prepare(self.spec(), "--source", self.spec()["source"], status=2)

    def test_case_must_respect_the_scan_boundary(self):
        for name in ("../outside.json", self.report.as_posix(), "private-key.json", "SKILL.md"):
            self.prepare(self.spec(source=name), status=2)
        (self.root / ".memory").mkdir()
        config = self.root / ".memory/impact.json"
        config.write_text('{"scan":{"skip":["skills/"]}}', encoding="utf-8")
        self.prepare(self.spec(), status=2)
        for bad in (b"\xff", b'{"scan":{"skip":true}}', b"null", b'{"key":NaN}'):
            config.write_bytes(bad)
            self.prepare(self.spec(), status=2)
        config.unlink()
        self.report.write_bytes(b"\xff")
        self.prepare(self.spec(), status=2)

    @unittest.skipIf(os.name == "nt", "symlinks can require extra privileges")
    def test_case_uses_the_same_link_checks(self):
        for path in (self.report, self.skill):
            other = path.with_suffix(".save")
            path.rename(other)
            for link in [path.symlink_to, lambda x: os.link(x, path)]:
                link(other)
                self.prepare(self.spec(), status=2)
                path.unlink()
            other.rename(path)
        (self.root / ".memory").symlink_to(self.skill.parent)
        self.prepare(self.spec(), status=2)

    def test_case_rejects_permission_fragments_and_negations(self):
        self.skill.write_text(HEADER.replace(CUE, "Only when authorized, do not publish without approval."), encoding="utf-8")
        for cue in ("Only when ", "authorized", "uthorize", "do not ", "not", "without", "approval."):
            with self.subTest(cue=cue):
                self.prepare(self.spec(cue=cue), status=2)

    def test_second_source_can_supply_a_control_and_is_bound_to_the_receipt(self):
        control = self.root / "controls.json"
        control.write_text(json.dumps([dict(query=CONTROL, should_trigger=False)]), encoding="utf-8")
        self.save([REPORT["results"][0]])
        spec = self.spec(rows=[dict(source=control.name, row=1), 1])
        plan = self.prepare(spec)
        data = self.replies(plan, case=spec)
        scored = self.call("--case", "--score", incoming=json.dumps(data))
        self.assertEqual([r["source"] for r in scored["by_row"]], [spec["source"], control.name, spec["source"]])
        control.write_bytes(control.read_bytes() + b"\n")
        self.call("--case", "--score", incoming=json.dumps(data), status=2)
        control.write_text(json.dumps([REPORT["results"][1], dict(query=TARGET, should_trigger=False)]), encoding="utf-8")
        self.assertIn("conflicting", self.prepare(spec, status=2))

    def test_explicit_skill_selection_can_use_a_shared_query_file(self):
        self.save([dict(x, skill="subtitle-check") for x in REPORT["results"]] +
                  [dict(query=CONTROL, should_trigger=True, skill="slide-check")])
        self.assertFalse(self.call("--json")["candidates"])
        self.prepare(self.spec())
        self.prepare(self.spec(rows=[3, 1]), status=2)
        for field in ("skill_name", "skill"):
            self.save(dict(REPORT, **{field: "slide-check"}))
            self.prepare(self.spec(), status=2)
            self.save([dict(x, **{field: "slide-check"}) for x in REPORT["results"]])
            self.prepare(self.spec(), status=2)

    def test_link_an_existing_load_fraction_by_id_or_exact_quote(self):
        path = self.root / "counts.json"
        labels = [dict(id="ask", query=TARGET, should_trigger=True), dict(query=CONTROL, should_trigger=False)]
        self.save(labels)
        for key, record in [("ask", "1/3"), ("note", "Earlier: '" + TARGET + "' 1/3.")]:
            path.write_text(json.dumps({"per_query_triggers": {key: record}}), encoding="utf-8")
            spec = self.spec(record=dict(source=path.name, keys=["per_query_triggers", key]))
            plan = self.prepare(spec)
            self.assertEqual(plan["candidates"][0]["wrong"], 2)
            self.assertEqual(plan["candidates"][0]["runs"], 3)
            self.assertNotIn("Earlier", json.dumps(plan["jobs"]))
            path.write_bytes(path.read_bytes() + b"\n")
            self.call("--case", "--score", incoming=json.dumps(self.replies(plan, case=spec)), status=2)
        self.save(labels + [dict(id="ask", query="Other", should_trigger=True)])
        self.prepare(spec, status=2)

    def test_ambiguous_fractions_or_failed_records_are_not_mistakes(self):
        path = self.root / "counts.json"
        self.save([dict(id="ask", query=TARGET, should_trigger=True), dict(query=CONTROL, should_trigger=False)])
        note = '"' + TARGET + '" 1/3'
        for record in ("1/3", '"' + TARGET[:-2] + '..." 1/3', note * 2, note + "/5", note + "abc",
                       note + ".5", note.replace("1/3", "2/1"), note.replace("1/3", "0/0")):
            path.write_text(json.dumps({"loads": {"note": record}}), encoding="utf-8")
            self.prepare(self.spec(record=dict(source=path.name, keys=["loads", "note"])), status=2)
        for field, patch in [("scores", {}), ("loads", dict(mock=True)), ("loads", dict(meta={"invalid": True})),
                             ("loads", dict(status="failed")), ("loads", dict(skill="other"))]:
            path.write_text(json.dumps({field: {"ask": "1/3"}, **patch}), encoding="utf-8")
            self.prepare(self.spec(record=dict(source=path.name, keys=[field, "ask"])), status=2)

    def test_history_uses_one_explicit_iteration_with_the_current_description(self):
        group = dict(REPORT, iteration=3, description=DESCRIPTION)
        history = [dict(group, iteration=1, description="Old"), group]
        self.save(dict(history=history))
        self.assertIn("iteration", self.call())
        self.prepare(self.spec(iteration=3))
        for n in (1, 2, 0, "3", True, None):
            self.prepare(self.spec(iteration=n), status=2)
        for data in (dict(history=history * 2), dict(history=history, mock=True),
                     dict(history=history, skill="other"), dict(history=[dict(group, valid=False)])):
            self.save(data)
            self.prepare(self.spec(iteration=3), status=2)

    def test_discovery_accepts_identical_mirrors_only_with_a_matching_name(self):
        path = self.root / "testing/subtitle-check/trigger-results.json"
        path.parent.mkdir(parents=True)
        self.report.rename(path)
        copy_path = self.root / "another/SKILL.md"
        copy_path.parent.mkdir()
        copy_path.write_bytes(self.skill.read_bytes())
        result = self.call("--json")
        self.assertEqual(len(result["candidates"]), 1)
        self.assertIn("identical", str(result["gaps"]))
        copy_path.write_bytes(copy_path.read_bytes() + b"Different instructions")
        self.assertFalse(self.call("--json")["candidates"])

    def test_current_baseline_has_two_jobs_and_no_retirement_verdict(self):
        self.save([dict(query=TARGET, should_trigger=True), dict(query=CONTROL, should_trigger=False)])
        self.assertIn("--baseline", self.call())
        plan = self.call("--baseline", "--prepare")
        self.assertEqual(len(plan["jobs"]), 2)
        self.assertTrue(all(j["description"] == DESCRIPTION for j in plan["jobs"]))
        data = self.replies(plan)
        ok = self.call("--baseline", "--score", incoming=json.dumps(data))
        self.assertEqual(ok["missed"], [])
        self.assertNotIn("verdict", ok)
        self.assertNotIn("sentence", plan["candidates"][0])
        self.call("--baseline", "--probe", "--prepare", status=2)
        self.call("--score", incoming=json.dumps(data), status=2)
        self.prepare(self.spec(), "--baseline", status=2)
        self.save(REPORT)
        self.assertFalse(self.call("--baseline", "--json")["candidates"])

    def test_baseline_reports_source_row_numbers_and_split_votes(self):
        self.save([dict(query="Another request", should_trigger=False), dict(query=TARGET, should_trigger=True),
                   dict(query=CONTROL, should_trigger=False)])
        case = self.spec(rows=[3, 2])
        del case["cue"]
        plan = self.prepare(case, "--baseline")
        data = self.replies(plan, case=case)
        data["answers"][0]["choices"] = [True, False]
        data["answers"][1]["choices"] = [True, True]
        result = self.call("--case", "--baseline", "--score", incoming=json.dumps(data))
        self.assertEqual(result["missed"], [3])
        self.assertEqual(result["unstable"], [2])
        self.assertNotIn("verdict", result)

    def test_batch_only_miss_changes_the_diagnosis(self):
        plan, data = self.trial()
        for reply in data["answers"]:
            if len(reply["choices"]) > 1:
                reply["choices"][-1] = False
        result = self.call("--score", incoming=json.dumps(data))
        self.assertEqual(result["verdict"], "missed_in_both")
        self.assertTrue(result["batch_only_miss"])
        self.assertIn("order", result["action"])
        self.assertEqual(result["by_row"][-1]["change"], "both_missed")


    def test_failed_calls_never_supply_a_decision(self):
        calls = [dict(exit=1, triggered=False), dict(exit=0, triggered=True, skillInputs=["subtitle-check"]),
                 dict(exit=0, error="timeout", triggered=True)]
        row = dict(query=CONTROL, skill="subtitle-check", should_trigger=False, triggers=2, calls=calls)
        self.save([row, dict(query=TARGET, should_trigger=True, triggered=True)])
        plan = self.call("--prepare")
        self.assertIn("excluded 2 failed calls", str(plan["gaps"]))
        self.assertEqual((plan["candidates"][0]["wrong"], plan["candidates"][0]["runs"]), (1, 1))
        for patch in [dict(triggers=1), dict(rate=0.9), dict(calls=calls[::2]), dict(calls=[dict(exit=True)]),
                      dict(calls=[dict(exit=0, triggered=True, skillInputs=[])], triggers=1)]:
            self.save([dict(row, **patch), dict(query=TARGET, should_trigger=True, triggered=True)])
            self.assertFalse(self.call("--json")["candidates"])

    def test_complete_outcomes_bind_to_each_successful_attempt(self):
        outcomes = [True, False, True]
        attempts = [[dict(ok=False, exit_code=2), dict(ok=True, exit_code=0, triggered=v)] for v in outcomes]
        row = dict(query=TARGET, should_trigger=True, triggered=True, outcomes=outcomes,
                   attempts=attempts, runs_required=3, complete=True)
        self.save([row, REPORT["results"][1]])
        claim = self.call("--prepare")["candidates"][0]
        self.assertEqual((claim["wrong"], claim["runs"]), (1, 3))
        for patch in [dict(attempts=attempts[1:]), dict(attempts=[attempts[0]] * 3), dict(complete=False),
                      dict(outcomes=[True, 0, True]), dict(runs_required=4), dict(triggers=2),
                      dict(attempts=[g * 2 for g in attempts])]:
            self.save([dict(row, **patch), REPORT["results"][1]])
            self.prepare(self.spec(), status=2)

    def test_repeated_rows_are_one_request_only_with_a_declared_count(self):
        rows = [dict(query=TARGET, should_trigger=True, triggered=False),
                dict(query=CONTROL, should_trigger=False, triggered=False)]
        repeated = rows + [dict(rows[0], triggered=True), rows[1]]
        self.save(dict(results=repeated, runs_per_query=2))
        selected = self.prepare(self.spec())["candidates"][0]
        self.assertEqual((selected["row"], selected["runs"], selected["wrong"]), ("1,3", 2, 1))
        self.prepare(self.spec(rows=[2, 3]), status=2)
        for records in (dict(results=repeated), dict(results=repeated[:-1], runs_per_query=2),
                        dict(results=repeated, runs_per_query=3),
                        dict(results=rows + [dict(rows[0], should_trigger=False), rows[1]], runs_per_query=2)):
            self.save(records)
            self.prepare(self.spec(), status=2)

    def test_truncated_rate_uses_exact_counts_with_a_notice(self):
        report = copy.deepcopy(REPORT)
        report["results"][0]["trigger_rate"] = 0.66
        self.save(report)
        plan = self.prepare(self.spec())
        self.assertIn("truncates", str(plan["gaps"]))
        self.assertEqual(plan["candidates"][0]["wrong"], 1)
        for rate in [0.65, 0.68, True, "0.66"]:
            report["results"][0]["trigger_rate"] = rate
            self.save(report)
            self.prepare(self.spec(), status=2)
        self.save([dict(query=TARGET, should_trigger=True, trigger_rate=0), REPORT["results"][1]])
        self.prepare(self.spec(), status=2)

    def test_literal_description_and_activation_report_discovery(self):
        multiline = HEADER.replace(DESCRIPTION, "|-\n  " + DESCRIPTION + "\n  Keep this line intact.")
        self.skill.write_text(multiline, encoding="utf-8")
        self.report = self.report.rename(self.report.with_name("activation-rerun.json"))
        self.assertTrue(self.call("--json")["candidates"])
        plan = self.prepare(self.spec())
        self.assertTrue(all(j["description"].endswith("\nKeep this line intact.") for j in plan["jobs"]))
        self.skill.write_text(multiline.replace("  Keep this", " Keep this"), encoding="utf-8")
        self.prepare(self.spec(), status=2)

    def test_bad_collector_or_unavailable_fixture_does_not_create_a_replay(self):
        for patch in (dict(meta={"mode": "simulated"}), dict(mock=True), dict(summary={"valid": False}),
                      dict(dry_run=True), dict(complete=False)):
            self.save(dict(REPORT, **patch))
            self.assertFalse(self.call("--json")["candidates"])
            self.prepare(self.spec(), status=2)
        for patch in (dict(status="timeout"), dict(simulated=True), dict(fixture={"file": "data"}),
                      dict(context="other"), dict(exit_code=1), dict(errors=1), dict(valid_runs=2)):
            self.save([dict(REPORT["results"][0], **patch), REPORT["results"][1]])
            self.prepare(self.spec(), status=2)
            self.assertFalse(self.call("--baseline", "--json")["candidates"])

    def test_multiple_missed_positives_without_a_single_load_need_a_collector_check(self):
        self.save([dict(query=q, should_trigger=(q != CONTROL), triggered=False)
                   for q in (TARGET, CONTROL, "Check another transcript")])
        self.assertIn("collector", self.call())
        self.assertIn("collector", self.prepare(self.spec(rows=[2, 3, 1]), status=2))

    def test_unrelated_filtered_data_stays_out_of_worker_jobs(self):
        self.save(REPORT["results"] + [dict(query="someone@example.org", should_trigger=True)])
        self.assertFalse(self.call("--json")["candidates"])
        plan = self.prepare(self.spec())
        self.assertNotIn("someone@", json.dumps(plan))
        self.prepare(self.spec(rows=[3, 2, 1]), status=2)


    def test_incomplete_summary_must_account_for_each_failed_row(self):
        report = dict(REPORT, summary=dict(complete=False, incomplete_queries=1))
        self.save(report)
        self.prepare(self.spec(), status=2)
        self.save(dict(report, results=report["results"] + [dict(query="Other", should_trigger=False, errors=1)]))
        self.prepare(self.spec())
        self.prepare(self.spec(rows=[3, 1]), status=2)
        self.assertIn("excluded 1", str(self.call("--json")["gaps"]))

    def test_project_exclusions_must_survive_config_parsing(self):
        config = self.root / ".memory/impact.json"
        config.parent.mkdir()
        config.write_bytes(b'\xef\xbb\xbf{"scan":{"skip":["skills/"]}}')
        self.prepare(self.spec(), status=2)
        config.write_text('{"scan":{"skip":[""]}}', encoding="utf-8")
        self.prepare(self.spec(), status=2)


if __name__ == "__main__":
    unittest.main()
