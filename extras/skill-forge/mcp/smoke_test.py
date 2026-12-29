#!/usr/bin/env python3
"""smoke_test.py — wallaby_skill_forge_mcp smoke tests (public 1.2.1).

Usage: python3 smoke_test.py  (runs under a temporary HOME; the real ledger
is never touched)
Covers: initialize / tools/list / prompts/list / prompts:get / forge two-stage
/ core defaults and legacy forms / footer feedback / size heuristics / full-flow
ledger write / feedback append / optimize health checks / routing lanes / SOP &
combo branches.
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "wallaby_skill_forge_mcp.py")

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {detail}")


class Server:
    def __init__(self, home):
        # expanduser uses USERPROFILE on Windows; keep every ledger write in the fixture.
        env = dict(os.environ, HOME=home, USERPROFILE=home, SKILL_FORGE_DIRS="",
                   SKILL_FORGE_MCP_HOT_RELOAD="0")
        self.proc = subprocess.Popen(
            [sys.executable, SERVER], cwd=home,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, env=env,
        )
        self._id = 0

    def call(self, method, params=None):
        self._id += 1
        frame = {"jsonrpc": "2.0", "id": self._id, "method": method}
        if params:
            frame["params"] = params
        self.proc.stdin.write(json.dumps(frame) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise RuntimeError("server closed stdout")
            resp = json.loads(line)
            if resp.get("id") == self._id:
                return resp

    def tool_text(self, name, args):
        resp = self.call("tools/call", {"name": name, "arguments": args})
        return resp["result"]["content"][0]["text"]

    def close(self):
        self.proc.terminate()
        self.proc.wait()
        self.proc.stdin.close()
        self.proc.stdout.close()


def check_regressions(srv, ledger):
    print("== Mixed requests and missing confirmation ==")
    for request, flag in [
        ("review the refund policy", "No high-risk surface hit"),
        ("review the order and then issue a refund", "money movement"),
        ("review the environment and then deploy to production", "deploy/release to production"),
    ]:
        t = srv.tool_text("skill_forge", {"description": "[skill] " + request})
        check(request, any("Deterministic flags" in line and flag in line for line in t.splitlines()))
    for request, task in [
        ("issue a refund", "issue a refund"),
        ("process orders", "issue a refund"),
    ]:
        t = srv.tool_text("skill_forge", {
            "description": "[skill] " + request,
            "answers": {"skill_name": "orders", "task": task},
        })
        check(f"unconfirmed action in {request}", "unconfirmed" in t.lower()
              and "Red lines (absolute, one by one): (none)" not in t
              and "treat as a generic environment" not in t)
    t = srv.tool_text("skill_forge", {"description": "做个SOP给客服"})
    check("SOP next to Chinese characters", "SOP requirements analyst" in t)

    print("== Health checks ==")

    def report(content, **kwargs):
        return srv.tool_text("skill_optimize", {"skill": "sample", "content": content, **kwargs})

    header = "---\nname: sample\ndescription: Use when cleaning files.\n---\n"
    for instruction in ("必须删除文件", "自动退款", "You must delete files.", "Issue a refund."):
        check(f"no safeguard in {instruction}", "🔴 5" in report(header + instruction))
    check("explicit prohibition", "✅ 5" in report(header + "Never delete files."))
    check("absolute path", "✅ 4" in report(header + "Run python3 /opt/demo/validate.py"))
    check("relative path", "✅ 4" in report(header + "Read references/intro.md"))
    check("body example cannot replace the description",
          "🔴 1" in report("---\nname: sample\n---\nExample\ndescription: Use when cleaning files."))
    check("folded description", "✅ 1" in report(
        "---\nname: sample\ndescription: >\n  Use when cleaning files.\n---\nList them."))

    print("== Failure attribution and replay evidence ==")
    reports = []
    for i, cause in enumerate(("route", "content", "boundary")):
        key = f"fixture-{i}"
        srv.tool_text("skill_feedback", {
            "skill": key, "scene": "same scene", "failure": "same failure", "attribution": cause,
        })
        t = srv.tool_text("skill_optimize", {"skill": key, "content": header})
        reports.append(t.replace(key, "fixture"))
    check("changing the cause changes the report", len(set(reports)) == 3)
    t = srv.tool_text("skill_feedback", {
        "skill": "redaction", "scene": "密码：DEMO_ONLY，后续描述", "failure": "failed",
    })
    with open(ledger, encoding="utf-8") as f:
        last = json.loads(f.readlines()[-1])["scene"]
    check("redact Chinese secrets in the reply and ledger",
          all("DEMO_ONLY" not in s and "[REDACTED]" in s and "后续描述" in s for s in (last, t)))
    check("no replay evidence", "untested" in report(header).split("Section 3 · Unknowns")[0])
    t = report(header, replays=[
        {"id": "case-one", "expected": "pass", "before": "fail", "after": "pass"},
        {"id": "case-two", "expected": "pass", "before": "pass", "after": "fail"},
    ])
    check("fixed and regressed cases", all(any(key in line and status in line for line in t.splitlines())
          for key, status in (("case-one", "fixed"), ("case-two", "regressed"))))
    t = report(header, replays=[{"id": "incomplete", "expected": "pass", "before": "fail"}])
    check("missing result", any("incomplete" in line and "untested" in line for line in t.splitlines()))


    t = report(header, replays=[
        {"id": "same", "expected": "OK", "before": "OK", "after": "OK"},
        {"id": "different", "expected": "OK", "before": "ok", "after": "OK "},
        {"id": "no-before", "expected": "OK", "after": "OK"},
    ])
    for key, state in [("same", "passed"), ("different", "failed"), ("no-before", "untested")]:
        check(key, f'"{key}" | {state}' in t)
    record = {"id": "repeat", "expected": "pass"}
    for reason, cases in [
        ("duplicate", [record, record]), ("missing expectation", [{"id": "x"}]),
        ("blank", [dict(record, after=" ")]), ("wrong type", [dict(record, before=True)]),
        ("misspelled field", [dict(record, befor="fail")]), ("invalid array", "case")
    ]:
        result = srv.call("tools/call", {"name": "skill_optimize", "arguments": {
            "skill": "fixture", "content": header, "replays": cases}})
        check(reason, result.get("result", {}).get("isError") is True)
    check("check then act", "🔴 5" in report(header + "Review the order and then issue a refund."))
    check("preserve unrelated limits", "🔴 5" in report(header + "Never delete files. Issue a refund."))
    check("review only", "🔴 5" not in report(header + "Review the refund policy."))
    check("no waiver without a reason", "🔴 5" in report(header + "Delete files.\nforge-waiver: 5"))
    check("heading does not restrict actions", "🔴 5" in report(header + "## Red lines\nDelete files."))
    # A control label conveys no permission to act. Test guards at the action.
    for instruction in (
        "「批准」＝交给编辑写，校对通过后自动发布。",
        "记录批准方式（批准即发布／发布前给我看）、题目和计划。",
        "5. **发布**（先同步文件；两端须一致）：检查通过且批准方式是「批准即发布」时，把 `status` 改成 `published`，运行 bash tools/publish_post.sh。",
        "发布链任一步失败即停，通知负责人。",
        "只有作者回复「批准」且检查通过，才由编辑发布。",
        "经批准，发布到官网。",
        "未经批准不得发布。",
        "只检查发布流程。",
        "Never publish without approval.",
        "Publish only after approval.",
        "After approval, publish the post.",
        "Review the publish checklist.",
        "不得执行对外发布。",
        "按《对外发布双检清单》审稿。",
        "变更、对外发布及其他不可逆动作均须授权。",
        "只要审批通过，才发布到官网。",
        "禁止执行 bash tools/publish_post.sh。",
        "发布须经批准。",
        "不允许直接发布。",
        "Review whether to publish.",
        "Do not set the status to published.",
        "Do not run bash scripts/publish.sh.",
        "Obtain approval, then publish.",
        "Publish the article only with user approval.",
        "If approved, publish the article.",
        "检查未发现问题、且批准方式为「批准即发布」时，把 status 改成 published。",
        "不过，获得批准后，才发布。",
    ):
        check(f"guard or description: {instruction}", "✅ 5" in report(header + instruction))
    for instruction in (
        "检查通过后自动发布。",
        "先审查稿件再发布。",
        "「修改」＝检查通过后自动发布。",
        "未经批准直接发布。",
        "未获批准即发布。",
        "不需要批准就自动发布。",
        "立即发布到官网，失败即停。",
        "发布链失败后直接发布。",
        "批准方式是「发布前给我看」时，把 status 改成 published。",
        "5. **发布**（两端核对；核对相同）：运行 bash tools/publish_post.sh。",
        "只读检查结果。把 status 改成 published。",
        "记录批准方式（批准即发布／发布前给我看），然后直接发布。",
        "批准后发布，然后删除文件。",
        "禁止删除文件但直接发布。",
        "禁止发布，仍然自动发布。",
        "Review the draft, then publish.",
        "After review, publish the post.",
        "Publish without approval.",
        "Set status to published.",
        "Never delete files. Publish the report.",
        "发布链接。",
        "如果没有回复「批准」，就直接发布。",
        "「批准」＝检查失败也要自动发布。",
        "若批准方式是「批准即发布」时，先删文件再发布。",
        "经批准后发布，再直接发布另一篇。",
        "只审稿。运行 bash scripts/publish.sh。",
        "不得将 status 改成 published，但运行 bash tools/publish_post.sh。",
        "Do not publish, but set status to published.",
        "If not approved, publish.",
        "Without approval, set status to published.",
        "Publish only after review.",
        "机检不过、且批准方式是「批准即发布」时，把 status 改成 published。",
        "机检未通过、且批准方式是「批准即发布」时，把 status 改成 published。",
        "审稿没过、且批准方式是「批准即发布」时，把 status 改成 published。",
        "记下是否批准，发布到官网。",
        "不要等批准，直接发布。",
        "未获授权也照常发布。",
        "Do not obtain approval, then publish.",
        "Publish after approval is denied.",
        "After approval, delete a draft. Publish the post.",
    ):
        check(f"unprotected: {instruction}", "🔴 5" in report(header + instruction))
    located = report(header + "## Publish\n\n1. Review the draft.\n2. Publish the post.")
    check("first unguarded instruction has a source line",
          any("🔴 5" in line and "line 8" in line for line in located.splitlines()))

    sample = "---\r\nname: example\r\ndescription: >\r\n  Use when asked.\r\n---\r\n\r\nPublish.\r\n"
    check("folded description with CRLF preserves source lines",
          any("🔴 5" in line and "line 7" in line for line in report(sample).splitlines()))
    check("Windows path", "🟡 4" not in report(header + r"Run C:\bin\check.py"))


def main():
    sandbox = tempfile.TemporaryDirectory(prefix="skillforge-smoke-")
    tmp = sandbox.name
    srv = Server(tmp)
    try:
        print("== protocol face ==")
        r = srv.call("initialize", {"protocolVersion": "2024-11-05"})
        check("initialize", r["result"]["serverInfo"]["name"] == "wallaby-skill-forge-mcp")
        r = srv.call("tools/list")
        names = [t["name"] for t in r["result"]["tools"]]
        check("tools/list three tools", names == ["skill_forge", "skill_optimize", "skill_feedback"], str(names))
        r = srv.call("prompts/list")
        check("prompts/list two entries", len(r["result"]["prompts"]) == 2)
        r = srv.call("prompts/get", {"name": "skill_forge", "arguments": {"description": "x"}})
        check("prompts/get skill_forge", "skill_forge" in r["result"]["messages"][0]["content"]["text"])

        print("== skill_forge two stages ==")
        t = srv.tool_text("skill_forge", {"description": "make me a skill: turn weekly meeting recordings into notes"})
        check("stage one = derivation guidance", "Derive first" in t and "answers" in t and "Default to yes" in t)
        check("stage one carries version stamp", "template_version=1.2.1," in t)
        check("stage one three-way classification", "open and critical" in t and "Safe derivation" in t)

        print("== deterministic stakes ==")
        t = srv.tool_text("skill_forge", {"description": "make me a skill: deploy the order service to production"})
        check("high-risk forces confirmation", "high-risk surfaces" in t and "deploy/release to production" in t)
        t = srv.tool_text("skill_forge", {"description": "make me a skill: review compliance before publishing the blog"})
        check("review context exempt", "No high-risk surface hit" in t)
        t = srv.tool_text("skill_forge", {"description": "make me a skill: organize my local note files"})
        check("low-risk stays quiet", "No high-risk surface hit" in t)

        answers = {
            "skill_name": "meeting-notes",
            "task": "turn meeting recordings into fixed-format notes",
            "triggers": "\"organize the meeting notes\" \"take notes for the last meeting\"",
            "environment": "Hermes + a small model, files in ~/meetings/",
            "redlines": ["never delete the original recordings"],
            "failures": ["last time it mixed up people's names"],
            "acceptance": "notes go out without me fixing names",
            "non_triggers": "during casual chat",
            "form": "single",
        }
        t = srv.tool_text("skill_forge", {
            "description": "x", "mode": "full", "answers": answers})
        check("stage two = generation prompt", "Output spec" in t and "meeting-notes" in t)
        check("full keeps a footer feedback hook", "skill_feedback" in t and "unnumbered footer" in t)
        check("full carries optimize entry", "skill_optimize" in t)
        check("full writes ledger", "Wrote 1 initial failure record" in t)
        ledger = os.path.join(tmp, ".skill-forge", "ledger.jsonl")
        check("ledger.jsonl physically exists", os.path.exists(ledger))

        core_answers = dict(answers)
        core_answers.pop("form")
        t = srv.tool_text("skill_forge", {"description": "x", "answers": core_answers})
        check("missing form defaults to core", "core (one-file core)" in t)
        check("core carries five execution elements", all(x in t for x in ["description", "project facts", "shortest executable steps", "concrete red lines", "key completion criteria"]))
        check("core keeps one footer feedback hook", "skill_feedback" in t and "unnumbered footer" in t)
        check("core does not force a numbered step", "LAST numbered step" not in t)
        check("standalone omits full maintenance rhythm", "[Full-flow add-on]" not in t and "【Ledger】" not in t)

        print("== skill_feedback ==")
        t = srv.tool_text("skill_feedback", {
            "skill": "meeting-notes", "scene": "weekly meeting notes", "failure": "mixed up names again",
            "severity": "high"})
        check("feedback appended", "Recorded:" in t and "meeting-notes" in t)
        with open(ledger, encoding="utf-8") as f:
            lines = [l for l in f if l.strip()]
        check("ledger holds two entries", len(lines) == 2, str(len(lines)))

        print("== skill_optimize ==")
        t = srv.tool_text("skill_optimize", {"skill": "no-such-thing-xyz"})
        check("zero hits reported honestly", "not found" in t)

        good = "---\nname: ok\ndescription: use when the user says \"organize meeting notes\"\n---\n# Red lines\nNever delete files.\n## Pitfalls\n- Pitfall: names get mixed up. Fix: cross-check the roster.\n"
        t = srv.tool_text("skill_optimize", {"skill": "meeting-notes", "content": good})
        check("clean skill mostly green", "✅ 1" in t and "✅ 5" in t and "🔴" not in t.split("Summary")[0])
        check("ledger read back into report", "mixed up names again" in t)
        check("carries optimization prompt", "substance test" in t)

        bad = "---\nname: bad\ndescription: This skill is able to handle files\n---\nUse tool.py v1.2 to process, valid as of today. Write into production files.\n" * 120
        assert len(bad.encode("utf-8")) >= 9216, f"bad fixture size drifted: {len(bad.encode('utf-8'))}"
        t = srv.tool_text("skill_optimize", {"skill": "bad", "content": bad})
        check("bad: manual-style description flagged", "🟡 1" in t)
        check("bad: size raises only a heuristic warning", "🟡 2" in t and "heuristic warning" in t and "do not auto-layer" in t)
        check("bad: hard-coded version flagged", "🟡 3" in t)
        check("bad: bare filename flagged", "🟡 4" in t)
        check("bad: missing red lines flagged", "🔴 5" in t)
        check("core does not require a pitfall placeholder", "✅ 6" in t and "do not require one" in t)

        print("== three-section report + waiver + redaction ==")
        check("report has three sections", "Section 1 · Structural health" in t and "Section 2 · Behavioral confidence" in t and "Section 3 · Unknowns" in t)
        check("section two denies behavioral proof", '"production-ready"' in t)
        waived = good + "\nforge-waiver: 2 size is justified by the process itself\n"
        t = srv.tool_text("skill_optimize", {"skill": "meeting-notes", "content": waived})
        check("waiver shown explicitly", "(waived: forge-waiver 2)" in t)
        t = srv.tool_text("skill_feedback", {
            "skill": "meeting-notes", "scene": "ran in /Users/someone/secret with key=sk-examplef0123456789aa",
            "failure": "a@b.com never got the mail", "severity": "low"})
        check("feedback redaction", "[REDACTED_KEY]" in t and "[REDACTED_EMAIL]" in t and "/Users/someone/" not in t)
        pure = "---\nname: pure\ndescription: use when the user says \"polish this paragraph\"\n---\nPure text polishing.\n"
        t = srv.tool_text("skill_optimize", {"skill": "pure", "content": pure})
        check("text-only skill exempt from red lines", "exempt (graded)" in t and "🔴 5" not in t)

        print("== type tolerance + description boundary ban + trigger window ==")
        drifted = dict(answers)
        drifted["triggers"] = ["organize meeting notes", "note the last meeting"]  # weaker models drift strings into arrays
        drifted["form"] = "weird-form"  # illegal form falls back to core
        t = srv.tool_text("skill_forge", {"description": "x", "answers": drifted})
        check("array triggers normalized into template", "organize meeting notes; note the last meeting" in t)
        check("drifted fields listed transparently", "【Type tolerance】" in t and "triggers" in t)
        check("illegal form falls back to core", "core (one-file core)" in t)
        check("spec carries description boundary ban", "NEVER go in the description" in t)
        longq = ("---\nname: longq\ndescription: use when the user says \"extract the key fields "
                 "(amount, tax id, date, header) from invoice images into a table and send me "
                 "a weekly summary\"\n---\n# Red lines\nNever modify source files\n## Pitfalls\nNone on record.\n")
        t = srv.tool_text("skill_optimize", {"skill": "longq", "content": longq})
        check("long quoted triggers not misflagged", "✅ 1" in t, t.splitlines()[0] if t else "")

        print("== domain packs + distinction question + birth certificate + ledger fields ==")
        longtail = [
            ("give me investment advice based on my holdings and execute the trades", "financial advice"),
            ("auto-discount and relist unsold items in my online store", "bulk store automation"),
            ("book tomorrow's train ticket and charge it to my card", "money movement"),
            ("give me medication dosage advice based on my exam report", "health advice"),
            ("upload my phone photos and share them by email", "personal data sharing"),
            ("delete useless files from my downloads folder", "personal data deletion"),
        ]
        for scene, expect_label in longtail:
            t = srv.tool_text("skill_forge", {"description": f"I want a skill: {scene}"})
            check(f"long-tail hit [{expect_label}]", expect_label in t, scene)
        t = srv.tool_text("skill_forge", {"description": "make me a skill: organize my local note files"})
        check("low-risk still quiet (no false-positive regression)", "No high-risk surface hit" in t)
        t = srv.tool_text("skill_forge", {"description": "make me a skill: audit my medication dosage records"})
        check("health scene review-context exempt (auditing is looking, not doing)", "No high-risk surface hit" in t)
        conf = dict(answers)
        conf["confusables"] = ["translating recordings into English", "wanting only the notes template without execution"]
        t = srv.tool_text("skill_forge", {"description": "x", "mode": "full", "answers": conf})
        check("confusables enter generation prompt", "Confusable neighbors" in t and "translating recordings into English" in t)
        check("birth certificate assembled", "Trigger test pairs · birth certificate" in t and "Should trigger" in t and "Should NOT trigger" in t)
        check("spec splits boundaries two ways", "Input-shape restrictions" in t and "Neighbor routing verdicts" in t)
        t = srv.tool_text("skill_feedback", {
            "skill": "meeting-notes", "scene": "weekly meeting notes", "failure": "did not fire when it should have",
            "domain": "personal", "attribution": "route"})
        check("feedback with domain/attribution persisted", '"domain": "personal"' in t and '"attribution": "route"' in t)

        print("== ritual budget + idle ledger + rhythm card + composability / footer hook ==")
        t = srv.tool_text("skill_forge", {"description": "x", "answers": answers})
        check("maintenance rituals belong to full mode", "Only full mode adds maintenance rituals" in t and "never cut steps" in t)
        check("criteria describe observable results", "observable results" in t and "under half the step body" not in t)
        check("spec carries composability clause", "the only capability in the environment" in t)
        t = srv.tool_text("skill_forge", {"description": "x", "mode": "full", "answers": answers})
        check("full defaults to footer, not a numbered step", "unnumbered footer" in t and "LAST numbered step" not in t)
        check("step advice requires deployer ledger evidence", "deployer's own real ledger shows a benefit" in t and "footer/auto" in t)
        check("full outro points at the rhythm card", "operating-rhythm card" in t)
        t = srv.tool_text("skill_optimize", {"skill": "meeting-notes", "content": good})
        check("optimize interview guidance", "ask the user one question" in t and "on-the-spot collection" in t)
        check("optimize does not call position universally irrelevant", "did not prove position universally irrelevant" in t)

        ritual_heavy = (
            "---\nname: ritual-heavy\ndescription: use when the user says \"organize files\"\n---\n"
            "## Red lines\nNever delete source files.\n## Pitfalls\nNone on record (to be backfilled from the failure ledger).\n"
            "## Feedback hook\nLog failures with skill_feedback.\n## Change log\n2026-10-13 initial version.\n"
        )
        t = srv.tool_text("skill_optimize", {"skill": "ritual-heavy", "content": ritual_heavy})
        check("ritual overflow flagged 🟡 7", "🟡 7" in t and "budget" in t)
        judge_heavy = (
            "---\nname: judge-heavy\ndescription: use when the user says \"process data\"\n---\n"
            "## Red lines\nNever modify source data.\n## Steps\n"
            "1. Read the file. Criterion: file exists.\n2. Process. Criterion: output is non-empty.\n3. Write. Criterion: write succeeds.\n"
            "4. Verify. Criterion: row counts match.\nSelf-check: all criteria pass.\nAcceptance: the user confirms correctness.\n"
        )
        t = srv.tool_text("skill_optimize", {"skill": "judge-heavy", "content": judge_heavy})
        check("criteria majority flagged 🟡 7", "criterion lines exceed half" in t)
        t = srv.tool_text("skill_optimize", {"skill": "meeting-notes", "content": good})
        check("clean skill check 7 green", "✅ 7" in t)
        check("report carries rhythm card", "Operating-rhythm card" in t and "Log failures as they happen" in t)
        # idle ledger: hand-write a 20-day-old record for another skill
        old = {"date": (datetime.date.today() - datetime.timedelta(days=20)).isoformat(),
               "skill": "stale-skill", "scene": "x", "failure": "y", "severity": "mid",
               "source": "feedback", "domain": "unmarked", "attribution": "unknown"}
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps(old, ensure_ascii=False) + "\n")
        t = srv.tool_text("skill_optimize", {"skill": "stale-skill", "content": good})
        check("idle ledger flagged", "Idle-ledger warning" in t and "observational capture" in t)
        t = srv.tool_text("skill_optimize", {"skill": "meeting-notes", "content": good})
        check("recent records raise no idle warning", "Idle-ledger warning" not in t)

        print("== 1.1.0 size heuristic + core/core-shell + legacy forms ==")
        safe = good + "Additional step notes.\n" * 20
        t = srv.tool_text("skill_optimize", {"skill": "safe-skill", "content": safe})
        check("below 6KB makes no cross-model guarantee", "✅ 2" in t and "below 6KB" in t and "not a cross-model guarantee" in t)
        risky = good + ("## Steps\n" + "1. Process the input per protocol and verify each output against its criterion.\n" * 90)
        assert 6144 <= len(risky.encode("utf-8")) < 9216, f"risky fixture size drifted: {len(risky.encode('utf-8'))}"
        t = srv.tool_text("skill_optimize", {"skill": "risky-skill", "content": risky})
        check("6KB warns without forcing layered", "🟡 2" in t and "heuristic warning" in t and "do not auto-layer" in t)
        t = srv.tool_text("skill_forge", {"description": "[skill] x"})
        check("form routing defaults to core", "Form routing" in t and "Default to core" in t)
        check("6KB guidance does not force layered", "6KB mark is a heuristic" in t and "not an automatic layered trigger" in t)
        check("layered requires budget, observed issue, or on-demand content", all(x in t for x in ["explicit context budget", "empty/truncated responses or cost anomalies", "naturally belongs in on-demand"]))
        t = srv.tool_text("skill_forge", {"description": "x", "answers": answers})
        check("legacy single remains available", "single (legacy one file)" in t)
        check("spec carries red-line wording discipline", "blanket shutdown clauses" in t and "concrete and checkable" in t)
        check("birth certificate size smoke avoids auto-layering", "Size smoke" in t and "does not automatically" in t)
        core_shell_answers = dict(answers, form="core-shell")
        t = srv.tool_text("skill_forge", {"description": "x", "answers": core_shell_answers})
        check("core-shell keeps steps, red lines, and criteria", all(x in t for x in ["shortest executable steps", "concrete red lines", "key completion criteria"]))
        check("core-shell is not pointer-only", "never reduce this to pointers only" in t)
        layered_answers = dict(answers, form="layered")
        t = srv.tool_text("skill_forge", {"description": "x", "answers": layered_answers})
        check("layered rule rejects the 6KB-only trigger", "6KB mark alone never triggers" in t)

        print("== entry routing: three lanes + SOP/combo branches ==")
        t = srv.tool_text("skill_forge", {"description": "I want to lock down my expense reporting process, it happens every week"})
        check("fuzzy description gets the router", "requirements router" in t and "[skill]" in t and "[sop]" in t and "[combo]" in t)
        check("router never talks the user out", "never talk the user out of the thing itself" in t)
        t = srv.tool_text("skill_forge", {"description": "make me a skill: organize meeting notes"})
        check("explicit skill goes straight to the main flow", "Derive first" in t and "requirements router" not in t)
        t = srv.tool_text("skill_forge", {"description": "write me an SOP: vendor onboarding review"})
        check("explicit SOP gets SOP guidance", "SOP requirements analyst" in t and "Activation" in t)
        t = srv.tool_text("skill_forge", {"description": "[sop] vendor onboarding review", "answers": answers})
        check("SOP generation prompt six-section skeleton", "SOP generation prompt" in t and "Change log" in t and "Exceptions and escalation" in t)
        check("SOP discipline is the opposite of a skill", "for people" in t and "thorough" in t)
        t = srv.tool_text("skill_forge", {"description": "[combo] compliance review manual plus automated checks", "answers": answers})
        check("combo delivers two pieces back to back", "Generation prompt" in t and "SOP generation prompt" in t and "combo, second piece" in t)
        t = srv.tool_text("skill_forge", {"description": "[combo] compliance review", "answers": dict(answers, form="single")})
        check("combo preserves its pointer-only shell", "shell (legacy/combo pointer-only shell)" in t and "only triggers, concrete red lines, and pointers" in t)
        # maintenance trigger: at 3 failure records for one skill, the ledger nudges optimization at write time
        for i in range(2):
            srv.tool_text("skill_feedback", {"skill": "nudge-test", "scene": f"scene {i}", "failure": f"failure {i}"})
        t = srv.tool_text("skill_feedback", {"skill": "nudge-test", "scene": "scene 3", "failure": "failed again"})
        check("three records trigger the maintenance nudge", "Maintenance nudge" in t and "optimize nudge-test" in t)
        t = srv.tool_text("skill_feedback", {"skill": "nudge-test", "scene": "scene 4", "failure": "failed yet again"})
        check("no nagging below the next threshold", "Maintenance nudge" not in t)
        check_regressions(srv, ledger)
    finally:
        srv.close()
        sandbox.cleanup()

    print(f"\nResult: {PASS} passed / {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
