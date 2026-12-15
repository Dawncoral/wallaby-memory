#!/usr/bin/env python3
"""Offline tests of the LongMemEval kit: a made-up dataset of three questions, and a stand-in for the model APIs.
No network, no key, no model. Run: python3 -m unittest discover -s extras/benchmarks/longmemeval/tests -v"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, KIT)
import judge  # noqa: E402
import lme_common as lc  # noqa: E402
import prepare  # noqa: E402
import report  # noqa: E402
import run  # noqa: E402

DATA = [
    {"question_id": "q1", "question_type": "single-session-user", "question": "What is my dog's name?",
     "question_date": "2023/06/01 (Thu) 12:00", "answer": "Biscuit", "answer_session_ids": ["s1"],
     "haystack_session_ids": ["s2", "s1"], "haystack_dates": ["2023/05/22 (Mon) 09:00", "2023/05/20 (Sat) 10:00"],
     "haystack_sessions": [
         [{"role": "user", "content": "Can you suggest a pasta recipe?\nI have   tomatoes."},
          {"role": "assistant", "content": "# Tomato pasta\n\nBoil water first."}],
         [{"role": "user", "content": "I adopted a dog last week."},
          {"role": "assistant", "content": "Congratulations! What is the dog called?"},
          {"role": "user", "content": "Her name is Biscuit."}]]},
    {"question_id": "q2_abs", "question_type": "single-session-user", "question": "What is my cat's name?",
     "question_date": "2023/06/01 (Thu) 12:00", "answer": "You did not mention a cat.", "answer_session_ids": [],
     "haystack_session_ids": ["s3"], "haystack_dates": ["2023/05/21 (Sun) 08:00"],
     "haystack_sessions": [[{"role": "user", "content": "My dog Biscuit chews shoes."},
                            {"role": "assistant", "content": "Try a chew toy."}]]},
    {"question_id": "q3", "question_type": "knowledge-update", "question": "Where do I work now?",
     "question_date": "2023/07/01 (Sat) 12:00", "answer": "Acme", "answer_session_ids": ["s5"],
     "haystack_session_ids": ["s4", "s5"], "haystack_dates": ["2023/05/01 (Mon) 09:00", "2023/06/15 (Thu) 09:00"],
     "haystack_sessions": [[{"role": "user", "content": "I work at Globex."}, {"role": "assistant", "content": "Nice."}],
                           [{"role": "user", "content": "I just moved to Acme."}, {"role": "assistant", "content": "Good luck."}]]},
]


class FakeAPI:
    """Answers like the model API would: locate, then read, then answer. Keeps every request body it got."""

    def __init__(self, api, answer="Biscuit", always_tools=False, status=None, verdict=None):
        self.api, self.answer, self.always_tools, self.status, self.verdict = api, answer, always_tools, status, verdict
        self.bodies = []

    def __call__(self, url, headers, body, timeout=900, tries=6):
        self.bodies.append(json.loads(json.dumps(body)))
        if self.status:
            return None, f"HTTP {self.status}: refused", self.status in (401, 402, 403)
        n = len(body["messages"])
        if self.api == "judge":
            text = body["messages"][0]["content"]
            yes = "Biscuit" in text.split("Model Response:")[1] or "not enough" in text.split("Model Response:")[1]
            reply = self.verdict if self.verdict is not None else ("yes" if yes else "no")
            return {"model": "judge-x", "choices": [{"message": {"content": reply}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 1}}, "", False
        step = (n - 1) // 2 if self.api == "anthropic" else (n - 2) // 2
        if self.always_tools:
            step = 0
        if self.api == "anthropic":
            usage = {"input_tokens": 1000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0, "output_tokens": 50}
            if "tool_choice" in body:
                return {"model": "claude-x", "stop_reason": "end_turn", "usage": usage,
                        "content": [{"type": "text", "text": self.answer}]}, "", False
            if step == 0:
                return {"model": "claude-x", "stop_reason": "tool_use", "usage": usage, "content": [
                    {"type": "thinking", "thinking": "look", "signature": "x"},
                    {"type": "tool_use", "id": "t1", "name": "memory_locate", "input": {"query": "dog"}}]}, "", False
            if step == 1:
                return {"model": "claude-x", "stop_reason": "tool_use", "usage": usage, "content": [
                    {"type": "tool_use", "id": "t2", "name": "memory_section",
                     "input": {"file": "history.md", "start_line": 1, "max_lines": 40}}]}, "", False
            return {"model": "claude-x", "stop_reason": "end_turn", "usage": usage,
                    "content": [{"type": "text", "text": self.answer}]}, "", False
        usage = {"prompt_tokens": 1000, "completion_tokens": 50, "prompt_tokens_details": {"cached_tokens": 400}}
        if "tools" not in body:
            return {"model": "kimi-x", "usage": usage, "choices": [{"message": {"content": self.answer}}]}, "", False
        if step == 0:
            call = {"id": "c1", "type": "function", "function": {"name": "memory_locate", "arguments": json.dumps({"query": "dog"})}}
        elif step == 1:
            call = {"id": "c2", "type": "function", "function": {"name": "memory_section",
                                                                  "arguments": json.dumps({"file": "history.md", "start_line": 1})}}
        else:
            return {"model": "kimi-x", "usage": usage, "choices": [{"message": {"content": self.answer},
                                                                     "finish_reason": "stop"}]}, "", False
        return {"model": "kimi-x", "usage": usage, "choices": [{"message": {"content": "", "reasoning_content": "r",
                                                                             "tool_calls": [call]}}]}, "", False


class KitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lme-kit-")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.data = os.path.join(self.tmp, "data.json")
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump(DATA, f)
        self.ws = os.path.join(self.tmp, "ws")
        self.out = os.path.join(self.tmp, "out")
        with contextlib.redirect_stdout(io.StringIO()):
            prepare.main(["--data", self.data, "--ws", self.ws])
        self.env = {k: os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "WALLABY_API_KEY", "OPENAI_API_KEY")}
        os.environ.update({"ANTHROPIC_API_KEY": "test-a", "WALLABY_API_KEY": "test-w", "OPENAI_API_KEY": "test-o"})
        self.addCleanup(self.restore_env)
        self.real_post = lc.post_json
        self.addCleanup(lambda: setattr(lc, "post_json", self.real_post))

    def restore_env(self):
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def run_cli(self, mod, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = mod.main(list(argv))
        return code, buf.getvalue()

    def test_prepare_writes_entries_newest_first(self):
        with open(os.path.join(self.ws, "q1", "history.md"), encoding="utf-8") as f:
            lines = f.read().split("\n")
        self.assertEqual(lines[0], "### D-002 · 2023-05-22 · Can you suggest a pasta recipe? I have tomatoes.")
        self.assertEqual(lines[1:6], ["", "2023/05/22 (Mon) 09:00", "user: Can you suggest a pasta recipe?",
                                      "  I have   tomatoes.", "assistant: # Tomato pasta"])
        self.assertIn("  Boil water first.", lines)
        self.assertIn("### D-001 · 2023-05-20 · I adopted a dog last week.", lines)
        q = lc.load_question_dir(self.ws, "q1")
        self.assertEqual([e[2:] for e in q["entries"]], [["D-002", "s2"], ["D-001", "s1"]])
        with open(os.path.join(self.ws, "q1", ".memory", "entry_files.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"files": ["history.md"]})
        with open(os.path.join(self.ws, "manifest.json"), encoding="utf-8") as f:
            m = json.load(f)
        self.assertEqual((m["questions"], m["same_file_as_our_runs"]), (3, False))

    def test_locate_finds_the_entry_through_the_mcp(self):
        run.MCP = run.load_mcp()
        text = run.run_tool(os.path.join(self.ws, "q1"), "memory_locate", {"query": "dog biscuit"})
        self.assertTrue(text.startswith("[entries] 1 with all the words in one entry"), text)
        self.assertEqual(run.touched(lc.load_question_dir(self.ws, "q1"), "memory_locate", text), {"s1"})

    def check_answers(self, api):
        recs = lc.read_jsonl(os.path.join(self.out, "answers.jsonl"))
        self.assertEqual(len(recs), 3)
        q1 = next(r for r in recs if r["question_id"] == "q1")
        self.assertEqual(q1["hypothesis"], "Biscuit")
        self.assertEqual([c["name"] for c in q1["tool_calls"]], ["memory_locate", "memory_section"])
        self.assertTrue(q1["tool_calls"][0]["evidence_hit"])
        self.assertEqual((q1["evidence"], q1["evidence_located"], q1["evidence_read"]), (1, ["s1"], ["s1"]))
        self.assertGreater(q1["cost_usd"], 0)
        self.assertEqual(q1["api"], api)

    def test_anthropic_loop(self):
        fake = FakeAPI("anthropic")
        lc.post_json = fake
        code, _ = self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        self.assertEqual(code, 0)
        self.check_answers("anthropic")
        first = fake.bodies[0]
        self.assertEqual((first["model"], first["output_config"], first["thinking"]),
                         ("claude-opus-5-5", {"effort": "high"}, {"type": "adaptive"}))
        self.assertIn("entries in history.md", first["system"])
        self.assertEqual([t["name"] for t in first["tools"]], ["memory_locate", "memory_section"])
        self.assertEqual(fake.bodies[1]["messages"][1]["content"][0]["type"], "thinking")   # sent back as it came

    def test_openai_loop(self):
        fake = FakeAPI("openai")
        lc.post_json = fake
        code, _ = self.run_cli(run, "--preset", "kimi-wallaby", "--ws", self.ws, "--out", self.out, "--workers", "1")
        self.assertEqual(code, 0)
        self.check_answers("openai")
        self.assertEqual(fake.bodies[0]["messages"][0]["role"], "system")
        self.assertEqual(fake.bodies[1]["messages"][2]["reasoning_content"], "r")

    def test_round_limit_asks_for_an_answer_without_tools(self):
        for api, preset in (("anthropic", "opus"), ("openai", "kimi-wallaby")):
            fake = FakeAPI(api, always_tools=True)
            lc.post_json = fake
            out = os.path.join(self.tmp, "limit-" + api)
            self.run_cli(run, "--preset", preset, "--ws", self.ws, "--out", out, "--ids", "q1", "--rounds", "2")
            rec = lc.read_jsonl(os.path.join(out, "answers.jsonl"))[0]
            self.assertTrue(rec["hit_round_limit"])
            self.assertEqual(rec["rounds"], 3)
            last = fake.bodies[-1]
            self.assertTrue(last.get("tool_choice") == {"type": "none"} if api == "anthropic" else "tools" not in last)

    def test_judge_retry_and_report(self):
        lc.post_json = FakeAPI("anthropic", answer="I don't know.")
        self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        judged = FakeAPI("judge")
        lc.post_json = judged
        self.run_cli(judge, "--ws", self.ws, "--out", self.out)
        self.assertEqual({(b["temperature"], b["max_tokens"], "reasoning_effort" in b) for b in judged.bodies}, {(0.0, 10, False)})
        labels = {j["question_id"]: j["label"] for j in lc.read_jsonl(os.path.join(self.out, "judge.jsonl"))}
        self.assertEqual(labels, {"q1": False, "q2_abs": False, "q3": False})
        fake = FakeAPI("anthropic", answer="Biscuit, or the information provided is not enough.")
        lc.post_json = fake
        self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--retry-wrong", "--ids", "q1,q2_abs")
        self.assertEqual({b["output_config"]["effort"] for b in fake.bodies}, {"max"})
        self.assertEqual({b["max_tokens"] for b in fake.bodies}, {32000})   # the first pass used 16000
        judged = FakeAPI("judge")
        lc.post_json = judged
        self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--retry", "--temperature", "1", "--effort", "low",
                     "--max-tokens", "1024")
        self.assertEqual({(b["temperature"], b["max_tokens"], b["reasoning_effort"]) for b in judged.bodies}, {(1.0, 1024, "low")})
        _, md = self.run_cli(report, "--ws", self.ws, "--out", self.out)
        with open(os.path.join(self.out, "report.json"), encoding="utf-8") as f:
            rep = json.load(f)
        self.assertEqual((rep["first_pass"], rep["with_retry"], rep["retried"], rep["retry_correct"]), (0, 2, 2, 2))
        self.assertEqual(rep["abstention"], {"questions": 1, "first_pass": 0, "with_retry": 1})
        self.assertEqual(rep["evidence_sessions"]["total"], 2)
        self.assertIn("- First pass: **0/3 (0.0%)**", md)
        self.assertIn("- With retry: **2/3 (66.7%)**", md)
        code, _ = self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        self.assertEqual(len(lc.read_jsonl(os.path.join(self.out, "answers.jsonl"))), 3)   # resumed: nothing new

    def test_a_refused_key_stops_the_run(self):
        lc.post_json = FakeAPI("anthropic", status=401)
        code, out = self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        recs = lc.read_jsonl(os.path.join(self.out, "answers.jsonl"))
        self.assertEqual(code, 1)
        self.assertEqual(len(recs), 1)
        self.assertIn("HTTP 401", recs[0]["error"])
        self.assertIn("not started", out)

    def test_no_key_no_request(self):
        os.environ.pop("ANTHROPIC_API_KEY")
        lc.post_json = None          # any call would fail loudly
        with self.assertRaises(SystemExit) as cm:
            self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out)
        self.assertIn("ANTHROPIC_API_KEY", str(cm.exception))

    def test_dry_run_sends_nothing(self):
        lc.post_json = None
        code, out = self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("nothing sent", out)
        self.assertFalse(os.path.exists(os.path.join(self.out, "answers.jsonl")))

    def test_the_answer_keys_stay_out_of_the_readers_reach(self):
        self.assertFalse(os.path.exists(os.path.join(self.ws, "q1", "question.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.ws, lc.KEYS, "q1.json")))
        run.MCP = run.load_mcp()
        root = os.path.join(self.ws, "q1")
        for f in ("../" + lc.KEYS + "/q1.json", ".memory/entry_files.json", "question.json"):
            text = run.run_tool(root, "memory_section", {"file": f})
            self.assertNotIn("Biscuit", text, f)
            self.assertIn("reads only history.md", text, f)
        self.assertIn("Biscuit", run.run_tool(root, "memory_section", {"file": "./history.md", "start_line": 1}))
        text = run.run_tool(root, "memory_locate", {"query": "Biscuit"})
        self.assertNotIn(lc.KEYS, text)

    def test_a_workspace_with_answers_inside_is_refused(self):
        with open(os.path.join(self.ws, "q1", "question.json"), "w", encoding="utf-8") as f:
            json.dump(lc.load_question_dir(self.ws, "q1"), f)
        lc.post_json = None
        with self.assertRaises(SystemExit) as cm:
            self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out)
        self.assertIn("run prepare.py again", str(cm.exception))
        self.assertFalse(os.path.exists(os.path.join(self.out, "answers.jsonl")))

    def test_a_question_id_that_is_not_a_plain_name_is_refused(self):
        bad = dict(DATA[0], question_id="../q1")
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump([bad], f)
        with self.assertRaises(SystemExit):
            self.run_cli(prepare, "--data", self.data, "--ws", os.path.join(self.tmp, "ws2"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "q1")))

    def test_another_judge_judges_again_and_the_report_can_count_one(self):
        lc.post_json = FakeAPI("anthropic")
        self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        lc.post_json = FakeAPI("judge")
        self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--model", "judge-a")
        second = FakeAPI("judge", verdict="no")
        lc.post_json = second
        _, said = self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--model", "judge-b")
        self.assertEqual(len(second.bodies), 3, said)          # nothing judge-a said counts for judge-b
        again = FakeAPI("judge")
        lc.post_json = again
        self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--model", "judge-b")
        self.assertEqual(again.bodies, [])                     # judge-b already judged them all
        _, md = self.run_cli(report, "--ws", self.ws, "--out", self.out, "--judge", "judge-a")
        with open(os.path.join(self.out, "report.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["first_pass"], 3)
        _, md = self.run_cli(report, "--ws", self.ws, "--out", self.out, "--judge", "judge-b")
        with open(os.path.join(self.out, "report.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["first_pass"], 0)
        _, md = self.run_cli(report, "--ws", self.ws, "--out", self.out)
        self.assertIn("More than one judge on file (judge-a, judge-b)", md)

    def test_other_judge_settings_or_an_older_record_decide_what_is_sent_again(self):
        lc.post_json = FakeAPI("anthropic")
        self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        lc.post_json = FakeAPI("judge")
        self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--model", "judge-a")
        again = FakeAPI("judge")
        lc.post_json = again
        self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--model", "judge-a", "--temperature", "1")
        self.assertEqual(len(again.bodies), 3)                 # another temperature: judged again
        dst = os.path.join(self.out, "judge.jsonl")
        rows = lc.read_jsonl(dst)
        self.assertTrue(all(r.get("prompt_sha") and r.get("judge_params") for r in rows))
        with open(dst, "w", encoding="utf-8") as f:            # records from before 1.5.2 carry neither field
            for r in rows:
                r.pop("prompt_sha"), r.pop("judge_params")
                f.write(json.dumps(r) + "\n")
        none = FakeAPI("judge")
        lc.post_json = none
        self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--model", "judge-a")
        self.assertEqual(none.bodies, [])

    def test_a_refused_judge_key_stops_and_an_empty_reply_is_not_a_no(self):
        lc.post_json = FakeAPI("anthropic")
        self.run_cli(run, "--preset", "opus", "--ws", self.ws, "--out", self.out, "--workers", "1")
        lc.post_json = FakeAPI("judge", status=403)
        code, said = self.run_cli(judge, "--ws", self.ws, "--out", self.out, "--workers", "1")
        self.assertEqual(code, 1)
        self.assertIn("2 not sent", said)
        self.assertEqual(len(lc.read_jsonl(os.path.join(self.out, "judge.jsonl"))), 1)
        lc.post_json = FakeAPI("judge", verdict="")
        code, _ = self.run_cli(judge, "--ws", self.ws, "--out", self.out)
        self.assertEqual(code, 1)
        recs = lc.read_jsonl(os.path.join(self.out, "judge.jsonl"))
        self.assertTrue(all("label" not in r and "empty reply" in r["error"] for r in recs[1:]), recs)
        fine = FakeAPI("judge")
        lc.post_json = fine
        code, _ = self.run_cli(judge, "--ws", self.ws, "--out", self.out)
        self.assertEqual((code, len(fine.bodies)), (0, 3))     # the empty replies were sent again

    def test_key_shaped_text_is_scrubbed(self):
        self.assertEqual(lc.scrub("bad key sk-abcdefghijklmnop here"), "bad key <key> here")


if __name__ == "__main__":
    unittest.main()
