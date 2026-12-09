#!/usr/bin/env python3
"""Tests for 1.5.0 domains: nominate a directory from the project's changes, promote it in place, write and read by domain.

Every test builds a synthetic project in a temporary directory; nothing touches a real project.
Run: python3 -m unittest tests.test_domains   (from extras/memory-governance/)
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import memory_governance as mg  # noqa: E402

CLI = HERE.parents[0] / "memory_governance.py"
DAY = "2026-11-20"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_NOSYSTEM": "1", "HOME": tempfile.gettempdir()}


def reg(*domains, ratio=3, exclude_all=()):
    data = {"domains": [dict(d) for d in domains], "recent": {"side_file_ratio": ratio}, "exclude_all": list(exclude_all)}
    for d in data["domains"]:
        d.setdefault("exclude", [])
    data["recent"] = dict(mg.DOMAIN_RECENT, **data["recent"])
    return data


class Rules(unittest.TestCase):
    def test_glob_rule_is_the_registry_rule(self):
        cases = [("apps/web/**", "apps/web/a.js", True), ("apps/web/**", "apps/web/x/y.js", True),
                 ("apps/web/**", "apps/webby/a.js", False), ("apps/*/a.js", "apps/web/a.js", True),
                 ("apps/*/a.js", "apps/web/x/a.js", False), ("*/README.md", "apps/README.md", True),
                 ("*/README.md", "apps/web/README.md", False), ("**/README.md", "apps/web/README.md", True),
                 ("**/README.md", "README.md", True), ("a?c/**", "abc/x", True), ("a?c/**", "a/c/x", False)]
        for pattern, path, want in cases:
            with self.subTest(pattern=pattern, path=path):
                self.assertEqual(bool(mg.domain_glob(pattern).match(path)), want)

    def test_main_domains_drop_files_touched_in_passing(self):
        r = reg({"id": "web", "path": "web/README.md", "owns": ["web/**"]},
                {"id": "api", "path": "api/README.md", "owns": ["api/**"]})
        self.assertEqual(mg.main_domains(["web/a", "web/b", "web/c", "api/x"], r), ["api", "web"])          # 1*3 >= 3
        self.assertEqual(mg.main_domains(["web/a", "web/b", "web/c", "web/d", "api/x"], r), ["web"])       # 1*3 < 4
        self.assertEqual(mg.main_domains(["web/a", "web/a", "web/a", "api/x"], r), ["api", "web"])         # one path counts once
        self.assertEqual(mg.main_domains(["docs/x.md"], r), [])
        self.assertEqual(mg.main_domains(["web/a", "web/b", "web/c", "web/d", "api/x"], reg(*r["domains"], ratio=0)), ["api", "web"])

    def test_exclude_and_exclude_all(self):
        r = reg({"id": "web", "path": "web/README.md", "owns": ["web/**"], "exclude": ["web/vendor/**"]},
                exclude_all=["*/README.md"])
        self.assertEqual(mg.path_domains("web/a.js", r), {"web"})
        self.assertEqual(mg.path_domains("web/vendor/x.js", r), set())
        self.assertEqual(mg.path_domains("web/README.md", r), set())

    def test_line_domains_union_of_tag_and_named_paths(self):
        r = reg({"id": "web", "path": "web/README.md", "owns": ["web/**"]},
                {"id": "api", "path": "api/README.md", "owns": ["api/**"]})
        self.assertEqual(mg.line_domains("Fixed it in `web/a.js` · domain: api", r), ["api", "web"])
        self.assertEqual(mg.line_domains("Moved web/a.js, see https://example.com/api/x", r), ["web"])
        self.assertEqual(mg.line_domains("Tidied rules · domain: none", r), [])
        self.assertEqual(mg.line_domains("Tidied rules · domain: none — touched `web/a.js`", r), ["web"])
        self.assertEqual(mg.tag_domains("x · goal: G1 · domain: web, api — y"), (["web", "api"], "x · goal: G1 — y"))

    def test_metrics_and_nominations(self):
        changes = ([{"paths": ["apps/web/a"], "domains": []}] * 18
                   + [{"paths": ["apps/web/a", "MEMORY.md"], "domains": []}] * 2
                   + [{"paths": ["apps/web/a", "apps/api/b"], "domains": []}] * 4
                   + [{"paths": [], "domains": ["old"]}]
                   + [{"paths": ["old/x"], "domains": []}])
        rows = {r["unit"]: r for r in mg.domain_metrics(["apps", "apps/web", "apps/api", "old"], changes, {"old": "old"}, 30,
                                                       mg.central_file)}
        self.assertEqual(rows["apps/web"]["changes"], 24)
        self.assertEqual(rows["apps/web"]["autonomy"], round(18 / 24, 3))
        self.assertEqual(rows["apps/web"]["central_coupling"], round(2 / 24, 3))
        self.assertEqual(rows["apps"]["autonomy"], round(22 / 24, 3))   # the MEMORY.md changes leave apps/
        self.assertEqual(rows["old"]["changes"], 2)                    # a tag-only change is a write ...
        self.assertEqual(rows["old"]["autonomy"], 1.0)                 # ... but not part of autonomy
        split, sleep = mg.domain_nominate(list(rows.values()))
        self.assertEqual([r["unit"] for r in split], ["apps", "apps/web"])
        self.assertEqual([r["unit"] for r in sleep], ["old"])
        split2, _ = mg.domain_nominate(list(rows.values()), split_levels=(2,))
        self.assertEqual([r["unit"] for r in split2], ["apps/web"])
        held = {r["unit"]: r for r in mg.domain_metrics(["apps", "apps/web"], changes, {"apps/web": "web"}, 30, mg.central_file)}
        self.assertTrue(held["apps"]["holds_domain"])
        self.assertEqual(mg.domain_nominate(list(held.values()))[0], [])
        half = {r["unit"]: r for r in mg.domain_metrics(["apps/web"], changes, {}, 60, mg.central_file)}
        self.assertEqual(half["apps/web"]["monthly_writes"], 12.0)

    def test_bookkeeping_and_skipped_paths_do_not_count(self):
        self.assertEqual(mg.change_paths(["LOG.md", "NOW.md", "LOG/2026-10.md", "node_modules/x/y.js", ".memory/events.jsonl",
                                          "apps/web/a.js", "MEMORY.md"]), ["apps/web/a.js", "MEMORY.md"])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="memory-domain-test-")
        self.root = Path(self.tmp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("WALLABY_MEMORY_")}
        for rel, text in {"MEMORY.md": "# MEMORY.md\n\n## Active\n\n- [2026-11-01] x — source: y\n",
                          "NOW.md": "# NOW.md\n\n## In flight\n\n## Recently touched\n\n",
                          "LOG.md": "# LOG.md\n\n## 2026-11\n\n",
                          "MAP.md": "# MAP.md\n\n| Component | Job | Keywords | Details |\n|---|---|---|---|\n",
                          "apps/web/a.js": "1\n", "apps/api/b.py": "1\n", "docs/d.md": "1\n"}.items():
            self.write(rel, text)
        self.cli("init")
        self.cli("map", "sync")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(CLI), "--target", str(self.root), *args], text=True, capture_output=True,
                           env=self.env)
        if ok is not None:
            self.assertEqual(r.returncode, 0 if ok is True else ok, f"{args}\n{r.stdout}\n{r.stderr}")
        return r

    def js(self, *args, ok=True):
        return json.loads(self.cli(*args, "--json", ok=ok).stdout)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def read(self, rel):
        return (self.root / rel).read_text(encoding="utf-8")

    def promote(self, unit="apps/web", did="web", brief="the web app"):
        plan = self.js("split", "domain", "plan", "--unit", unit, "--id", did, "--brief", brief)
        return self.js("split", "domain", "apply", "--unit", unit, "--id", did, "--brief", brief,
                       "--plan-sha", plan["plan_sha"], "--confirm", "--today", DAY)


class Promote(Base):
    def test_plan_apply_writes_doc_registry_map_and_receipt(self):
        m = self.promote()
        self.assertEqual(m["status"], "applied")
        doc = self.read("apps/web/README.md")
        self.assertIn(mg.CONTRACT_BEGIN, doc)
        self.assertIn("domain: web", doc)
        self.assertIn("## Recent", doc)
        self.assertIn(f"created by memory_governance.py split domain on {DAY}", doc)
        data = json.loads(self.read(".memory/domains.json"))
        self.assertEqual([(d["id"], d["path"], d["owns"]) for d in data["domains"]], [("web", "apps/web/README.md", ["apps/web/**"])])
        self.assertIn("| Domains |", self.read("MAP.md"))
        self.assertIn("`web`", self.read("MAP.md"))
        self.assertEqual(self.js("domain", "verify")["problems"], [])
        receipts = [json.loads(x) for x in self.read(".memory/receipts.jsonl").splitlines()]
        self.assertEqual(receipts[-1]["kind"], "domain")
        events = [json.loads(x) for x in self.read(".memory/events.jsonl").splitlines()]
        self.assertEqual({e["file"] for e in events if e["event"] == "split.domain"}, {"apps/web/README.md", ".memory/domains.json"})

    def test_apply_needs_confirm_and_a_current_plan(self):
        plan = self.js("split", "domain", "plan", "--unit", "apps/web", "--id", "web")
        r = self.cli("split", "domain", "apply", "--unit", "apps/web", "--id", "web", "--plan-sha", plan["plan_sha"], ok=2)
        self.assertIn("--confirm", r.stderr)
        self.write(".memory/domains.json", json.dumps({"domains": [{"id": "api", "path": "apps/api/README.md"}]}))
        r = self.cli("split", "domain", "apply", "--unit", "apps/web", "--id", "web", "--plan-sha", plan["plan_sha"],
                     "--confirm", ok=2)
        self.assertIn("run split domain plan again", r.stderr)
        self.assertFalse((self.root / "apps/web/README.md").exists())

    def test_existing_readme_is_left_alone(self):
        self.write("apps/web/README.md", "# Web\n\nHow to build it.\n")
        m = self.promote()
        self.assertEqual(m["doc"], "apps/web/DOMAIN.md")
        self.assertEqual(self.read("apps/web/README.md"), "# Web\n\nHow to build it.\n")

    def test_refusals(self):
        self.write("apps/empty/.keep", "")
        (self.root / "apps/empty/.keep").unlink()
        for unit, did, word in (("apps/web", "Web", "--id must match"), (".memory", "m", "cannot be a domain"),
                                ("nope", "n", "not a directory"), ("apps/empty", "e", "is empty")):
            with self.subTest(unit=unit):
                r = self.cli("split", "domain", "plan", "--unit", unit, "--id", did, ok=2)
                self.assertIn(word, r.stderr)
        self.promote()
        self.assertIn("already exists", self.cli("split", "domain", "plan", "--unit", "apps/api", "--id", "web", ok=2).stderr)
        self.assertIn("already domain web", self.cli("split", "domain", "plan", "--unit", "apps/web", "--id", "w2", ok=2).stderr)

    def test_rollback_keeps_an_edited_doc(self):
        m = self.promote()
        self.cli("split", "domain", "rollback", "--tx", m["tx"])
        self.assertFalse((self.root / "apps/web/README.md").exists())
        self.assertEqual(json.loads(self.read(".memory/domains.json"))["domains"], [])
        self.assertNotIn("| Domains |", self.read("MAP.md"))
        m = self.promote()
        with open(self.root / "apps/web/README.md", "a", encoding="utf-8") as f:
            f.write("owner notes\n")
        out = self.js("split", "domain", "rollback", "--tx", m["tx"])
        self.assertTrue(out["doc_kept"])
        self.assertTrue((self.root / "apps/web/README.md").exists())
        self.assertIn("is not an applied domain split", self.cli("split", "domain", "rollback", "--tx", m["tx"], ok=2).stderr)

    def test_doctor_flags_a_missing_doc(self):
        self.promote()
        (self.root / "apps/web/README.md").unlink()
        r = self.cli("doctor", ok=1)
        self.assertIn("DOMAINS n=1 problems=1", r.stdout)
        self.write("apps/web/README.md", "# x\n" + mg.CONTRACT_BEGIN + "\ndomain: web\n" + mg.CONTRACT_END + "\n" + "line\n" * 160)
        v = self.js("domain", "verify")
        self.assertEqual(v["problems"], [])
        self.assertEqual(len(v["long"]), 1)


class WriteAndRead(Base):
    def setUp(self):
        super().setUp()
        self.promote()
        self.promote("apps/api", "api", "the api")

    def test_write_refuses_until_the_domain_is_known(self):
        r = self.cli("write", "log", "Fixed the login form", "--date", DAY, ok=2)
        self.assertIn("web = the web app", r.stderr)
        self.assertIn("api = the api", r.stderr)
        self.assertEqual(self.read("LOG.md").count("Fixed"), 0)
        self.assertIn("unknown domain nope", self.cli("write", "log", "x", "--domain", "nope", ok=2).stderr)

    def test_write_tags_by_flag_by_files_and_by_named_paths(self):
        res = self.js("write", "log", "Fixed the login form", "--files", "apps/web/a.js", "--date", DAY)
        self.assertEqual(res["domains"], ["web"])
        self.js("write", "log", "Renamed a var in `apps/api/b.py`", "--date", DAY)
        self.js("write", "log", "Tidied the shared rules", "--domain", "none", "--date", DAY)
        self.js("write", "log", "Both apps · domain: api", "--domain", "web", "--date", DAY)
        self.js("write", "now", "Checkout rewrite", "--pointer", "apps/web/plan.md", "--date", DAY)
        log = self.read("LOG.md")
        self.assertIn("- [2026-11-20] Fixed the login form · domain: web\n", log)
        self.assertIn("Renamed a var in `apps/api/b.py` · domain: api", log)
        self.assertIn("Tidied the shared rules · domain: none", log)
        self.assertIn("Both apps · domain: api, web", log)
        self.assertIn("Checkout rewrite · domain: web; details: apps/web/plan.md", self.read("NOW.md"))
        events = [json.loads(x) for x in self.read(".memory/events.jsonl").splitlines()]
        first = next(e for e in events if e.get("summary", "").endswith("Fixed the login form · domain: web"))
        self.assertEqual((first["domains"], first["files"]), (["web"], ["apps/web/a.js"]))

    def test_batch_lines_take_domain_and_files(self):
        lines = [{"face": "log", "text": "From a batch", "files": ["apps/api/b.py"], "date": DAY},
                 {"face": "fact", "text": "x3", "source": "y", "domain": "web"}]
        r = subprocess.run([sys.executable, str(CLI), "--target", str(self.root), "write", "batch", "--file", "-"],
                           input="\n".join(json.dumps(x) for x in lines), text=True, capture_output=True, env=self.env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--domain and --files go with log, now, or close", r.stderr)
        self.assertIn("From a batch · domain: api", self.read("LOG.md"))

    def test_recent_window_order_and_now(self):
        day = datetime.strptime(DAY, "%Y-%m-%d")
        for back, text in ((0, "Today in `apps/web/a.js`"), (3, "Three days ago · domain: web"),
                           (20, "Too old · domain: web"), (1, "Other domain · domain: api")):
            d = (day - timedelta(days=back)).strftime("%Y-%m-%d")
            self.js("write", "log", text, "--date", d)
        self.write("LOG/2026-10.md", "# LOG.md — 2026-10\n\n- [2026-10-30] From the volume · domain: web\n")
        self.js("write", "now", "Checkout rewrite · domain: web", "--pointer", "docs/d.md", "--date", DAY)
        rec = self.js("domain", "recent", "web", "--today", DAY, "--days", "30")
        self.assertEqual([r["summary"] for r in rec["lines"]], ["Today in `apps/web/a.js`", "Three days ago", "Too old",
                                                               "From the volume"])
        self.assertTrue(rec["lines"][-1]["ref"].startswith("LOG/2026-10.md:"))
        self.assertEqual([r["summary"] for r in rec["now"]], ["Checkout rewrite; details: docs/d.md"])
        rec = self.js("domain", "recent", "web", "--today", DAY)
        self.assertEqual([r["summary"] for r in rec["lines"]], ["Today in `apps/web/a.js`", "Three days ago"])
        rec = self.js("domain", "recent", "web", "--today", DAY, "--days", "30", "--limit", "1")
        self.assertEqual(rec["more"], 3)
        self.assertIn("no domain zzz", self.cli("domain", "recent", "zzz", ok=2).stderr)

    def test_of_list_and_route(self):
        self.js("write", "log", "Login fix · domain: web", "--date", DAY)
        hits = self.js("domain", "of", "--paths", "apps/web/a.js", "docs/d.md", "--recent", "--today", DAY)["domains"]
        self.assertEqual([h["id"] for h in hits], ["web"])
        self.assertEqual(hits[0]["recent"]["lines"][0]["summary"], "Login fix")
        self.assertEqual([d["id"] for d in self.js("domain", "list")["domains"]], ["web", "api"])
        card = self.cli("route", "change the login form", "--paths", "apps/web/a.js").stdout
        self.assertIn("DOMAINS web (apps/web/README.md)", card)
        self.assertNotIn("DOMAINS", self.cli("route", "edit docs", "--paths", "docs/d.md").stdout)

    def test_no_registry_changes_nothing(self):
        for m in [json.loads(p.read_text()) for p in (self.root / ".memory/splits").glob("*.json")]:
            if m.get("status") == "applied":
                self.cli("split", "domain", "rollback", "--tx", m["tx"])
        (self.root / ".memory/domains.json").unlink()
        self.js("write", "log", "No domains, no question", "--date", DAY)
        self.assertIn("- [2026-11-20] No domains, no question\n", self.read("LOG.md"))
        self.assertIn("no domains yet", self.cli("write", "log", "x", "--domain", "web", ok=2).stderr)
        self.assertNotIn("DOMAINS", self.cli("doctor").stdout)


class Propose(Base):
    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True, env=dict(self.env, **GIT_ENV))

    def commit(self, files, n):
        for i in range(n):
            for rel in files:
                with open(self.root / rel, "a", encoding="utf-8") as f:
                    f.write(f"{i}\n")
            self.git("add", "-A")
            self.git("commit", "-qm", f"c {i}")

    def test_git_history_nominates_a_self_contained_directory(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "start")
        self.commit(["apps/web/a.js"], 22)
        self.commit(["apps/web/a.js", "LOG.md"], 3)                  # the agent's own log line does not count
        self.commit(["apps/web/a.js", "apps/api/b.py"], 4)
        self.commit(["docs/d.md", "MEMORY.md"], 2)
        p = self.js("split", "domain", "propose")
        self.assertEqual(p["source"], "git")
        rows = {r["unit"]: r for r in p["units"]}
        self.assertEqual(rows["apps/web"]["changes"], 30)             # the first commit holds every file
        self.assertEqual(rows["apps/web"]["autonomy"], round(25 / 30, 3))
        self.assertEqual(rows["docs"]["central_coupling"], 1.0)
        self.assertEqual([r["unit"] for r in p["nominate_split"]], ["apps", "apps/web"])
        self.assertIn("NOMINATE split `apps/web`", self.cli("split", "domain", "propose").stdout)
        self.promote()
        p = self.js("split", "domain", "propose")
        self.assertEqual(p["nominate_split"], [])                 # apps/ holds a domain now: its parts split, not it
        self.assertEqual(p["nominate_sleep"], [])

    def test_without_git_the_writes_that_carry_files_count(self):
        self.promote()
        for i in range(21):
            self.js("write", "log", f"api work {i}", "--files", "apps/api/b.py", "--domain", "none")
        p = self.js("split", "domain", "propose")
        self.assertEqual(p["source"], "events")
        self.assertEqual([r["unit"] for r in p["nominate_split"]], ["apps/api"])
        self.assertEqual([r["unit"] for r in p["nominate_sleep"]], ["apps/web"])
        p = self.js("split", "domain", "propose", "--source", "git")
        self.assertEqual((p["source"], p["changes"]), ("none", 0))



class GrowingProjectDemo(unittest.TestCase):
    def test_the_example_passes(self):
        demo = Path(__file__).resolve().parents[3] / "examples" / "growing-project" / "demo.py"
        r = subprocess.run([sys.executable, str(demo)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300, env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.assertEqual(r.returncode, 0, msg=r.stdout[-3000:] + r.stderr[-2000:])
        self.assertTrue(r.stdout.rstrip().endswith("Demo: PASS"), msg=r.stdout[-2000:])
        self.assertIn("nominated: web", r.stdout)


if __name__ == "__main__":
    unittest.main()
