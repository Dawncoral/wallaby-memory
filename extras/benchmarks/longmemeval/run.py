#!/usr/bin/env python3
"""run.py: a reader model answers each question with two tools of the Memory MCP, memory_locate and memory_section.

One fresh conversation per question. The tools are the functions of extras/memory-mcp/wallaby_memory_mcp.py, called
in this process with the question's project as the root and WALLABY_MEMORY_RELAX=1, as in our Opus run. The system
prompt and the tool descriptions are the ones that run used, word for word, except for the history file's name.

Usage:
  ANTHROPIC_API_KEY=... python3 run.py --preset opus --ws ws/ --out results/opus
  WALLABY_API_KEY=...   python3 run.py --preset kimi-wallaby --ws ws/ --out results/kimi
  any OpenAI-compatible endpoint:
  python3 run.py --api openai --url https://api.example.com/v1/chat/completions --model M --key-env EXAMPLE_KEY \\
                 --ws ws/ --out results/m
  then judge.py, then: python3 run.py ... --retry-wrong   (re-answers the questions judged wrong, at the preset's
  retry effort and output limit, with no added rules; written to retry.jsonl, judged by judge.py --retry)

Results: <out>/answers.jsonl, one record per question; a run that stops resumes where it stopped.
Budget: --cap (US dollars, estimated at the preset's list prices, counting what <out> already spent).
Keys come from environment variables only; they are never written or printed."""
import argparse
import collections
import concurrent.futures as cf
import importlib.util
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lme_common as lc  # noqa: E402

MCP_PATH = os.path.normpath(os.path.join(HERE, os.pardir, os.pardir, "memory-mcp", "wallaby_memory_mcp.py"))

# Prices are US dollars per million tokens, list prices used only for the budget estimate; your bill is what the
# provider charges. Anthropic: in / cache write (5-minute) / cache read / out. OpenAI-compatible: in / cached in / out.
# Claude Opus 5.5 at Anthropic's list prices on 2026-12-15: a cache read is 0.05 of input, a five-minute write 1.25.
PRESETS = {
    "opus": {"api": "anthropic", "url": "https://api.anthropic.com/v1/messages", "key_env": "ANTHROPIC_API_KEY",
             "model": "claude-opus-5-5", "effort": "high", "retry_effort": "max", "max_tokens": 16000, "retry_max_tokens": 32000,
             "price": {"in": 4.0, "write": 5.0, "read": 0.20, "out": 20.0}, "cap": 60.0},
    "kimi-wallaby": {"api": "openai", "url": "https://api.wallabytoken.com/v1/chat/completions", "key_env": "WALLABY_API_KEY",
                     "model": "kimi-k3.1-pro", "effort": "high", "retry_effort": "max", "max_tokens": 4096, "retry_max_tokens": 16384,
                     "price": {"in": 2.0, "cached": 0.2, "out": 10.0}, "cap": 30.0},
}
ANTHROPIC_VERSION = "2026-10-21"
ROUNDS = 30

SYSTEM = ("You are a helpful assistant answering a question about the user's past conversations with an assistant. "
          "Today's date is {date}. Answer based only on that history, and answer concisely. "
          "If the history does not contain the information needed to answer, say that the information provided is not enough.")
LAYOUT = ("The history is stored as entries in " + lc.HISTORY + ", one entry per conversation session "
          "(### D-<seq> · <date> · <first user message>; newest first). memory_locate returns matching entries first; "
          "read one entry with memory_section(file, start_line, max_lines).")
TIP = (" Look things up with the tools before answering; you may call them several times. "
       "Queries are literal keywords (1-5 words, space separated), not sentences.")
LAST_CALL = "You have reached the tool limit. Answer the question now based on what you have found."
TOOLS = [
    {"name": "memory_locate",
     "description": "Locate by keywords: first one item each from the decision log, situation, domain status and stream among "
                    "this query's matches (not the latest in the whole store); then the matching D/F entries and their positions. "
                    "Check it before saying 'already live / already done / not yet done'.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "1–5 words; all of them must appear on the same line or in the same entry"},
         "limit": {"type": "integer", "description": "default 8, max 50"}}, "required": ["query"]}},
    {"name": "memory_section",
     "description": "Read by section: with heading, read the section below that title; or with start_line, read a span starting "
                    "at that line. At most 400 lines / 24KB per call; if longer, the reply gives a continuation position.",
     "input_schema": {"type": "object", "properties": {
         "file": {"type": "string", "description": "path relative to the workspace root"},
         "heading": {"type": "string", "description": "heading keyword (must match exactly one)"},
         "start_line": {"type": "integer"}, "max_lines": {"type": "integer"}, "max_bytes": {"type": "integer"}},
      "required": ["file"]}},
]


def load_mcp():
    os.environ["WALLABY_MEMORY_RELAX"] = "1"
    spec = importlib.util.spec_from_file_location("wallaby_memory_mcp", MCP_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.SECTION_ON = True
    return mod


MCP = None


def run_tool(root, name, args):
    mem = MCP.Memory(root)
    try:
        if name == "memory_locate":
            a = {"query": str(args.get("query") or "")}
            if args.get("limit"):
                a["limit"] = args["limit"]
            return MCP.t_locate(mem, a)[0]
        if name == "memory_section":
            if os.path.normpath(str(args.get("file") or "")) != lc.HISTORY:
                return f"memory_section reads only {lc.HISTORY} here"
            return MCP.t_section(mem, {k: args[k] for k in ("file", "heading", "start_line", "max_lines", "max_bytes") if k in args})[0]
        return f"unknown tool: {name}"
    except Exception as e:  # noqa: BLE001 — the model gets the error; the question goes on
        return f"{type(e).__name__}: {e}"


def touched(q, name, text):
    """Sessions this tool answer showed: entries listed by memory_locate, lines it pointed to, lines memory_section read."""
    sids = set()
    by_id = {e[2]: e[3] for e in q["entries"]}
    if name == "memory_locate":
        sids |= {by_id[i] for i in re.findall(r"^([A-Z]{1,2}-\d+[a-z]?) · ", text, re.M) if i in by_id}
        lines = [int(n) for n in re.findall(re.escape(lc.HISTORY) + r":(\d+)", text)]
    else:
        m = re.search(r"\[lines\] (\d+)–(\d+)", text)
        lines = list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else []
    for a, b, _eid, sid in q["entries"]:
        if any(a <= n <= b for n in lines):
            sids.add(sid)
    return sids


class Reader:
    def __init__(self, cfg, effort, rounds, cap, out):
        self.cfg, self.effort, self.rounds, self.cap = cfg, effort, rounds, cap
        self.key = lc.key_from_env(cfg["key_env"])
        self.spent = sum(r.get("cost_usd") or 0 for f in ("answers.jsonl", "retry.jsonl")
                         for r in lc.read_jsonl(os.path.join(out, f)))
        self.halt = ""

    def headers(self):
        if self.cfg["api"] == "anthropic":
            return {"x-api-key": self.key, "anthropic-version": ANTHROPIC_VERSION}
        return {"Authorization": "Bearer " + self.key}

    def charge(self, usage, rec):
        u, p = usage or {}, self.cfg["price"]
        if self.cfg["api"] == "anthropic":
            fresh, write, read, out = (u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                                "cache_read_input_tokens", "output_tokens"))
            usd = (fresh * p["in"] + write * p["write"] + read * p["read"] + out * p["out"]) / 1e6
            prompt, cached = fresh + write + read, read
        else:
            prompt = u.get("prompt_tokens") or 0
            cached = u.get("prompt_cache_hit_tokens")
            if cached is None:
                cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or u.get("cached_tokens") or 0
            out = u.get("completion_tokens") or 0
            usd = ((prompt - cached) * p["in"] + cached * p["cached"] + out * p["out"]) / 1e6
        rec["prompt_tokens"] += prompt
        rec["cached_tokens"] += cached
        rec["completion_tokens"] += out
        rec["cost_usd"] = round(rec["cost_usd"] + usd, 6)
        with lc.LOCK:
            self.spent += usd

    def call(self, body):
        data, err, stop = lc.post_json(self.cfg["url"], self.headers(), body)
        if stop:
            self.halt = "the API refused the key, the billing or the access: " + err[:200]
        return data, err

    def answer(self, q, root):
        rec = {"question_id": q["question_id"], "question_type": q["question_type"], "model": self.cfg["model"],
               "effort": self.effort, "max_rounds": self.rounds, "api": self.cfg["api"], "hypothesis": "", "rounds": 0,
               "tool_calls": [], "prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0, "error": ""}
        started = time.monotonic()
        evidence = set(q.get("answer_session_ids") or [])
        located, read = set(), set()
        system = SYSTEM.format(date=q["question_date"]) + " " + LAYOUT + TIP
        loop = self.loop_anthropic if self.cfg["api"] == "anthropic" else self.loop_openai

        def tool(name, args):
            args = args if isinstance(args, dict) else {}
            text = run_tool(root, name, args)
            hit = touched(q, name, text)
            (located if name == "memory_locate" else read).update(hit)
            rec["tool_calls"].append({"name": name, "args": args, "bytes": len(text.encode("utf-8")),
                                      "evidence_hit": bool(hit & evidence)})
            return text

        loop(q, system, rec, tool)
        rec["evidence"] = len(evidence)
        rec["evidence_located"] = sorted(located & evidence)
        rec["evidence_read"] = sorted(read & evidence)
        rec["latency_s"] = round(time.monotonic() - started, 2)
        return rec

    def loop_anthropic(self, q, system, rec, tool):
        base = {"model": self.cfg["model"], "max_tokens": self.cfg["max_tokens"], "system": system, "tools": TOOLS,
                "thinking": {"type": "adaptive"}, "output_config": {"effort": self.effort}, "cache_control": {"type": "ephemeral"}}
        messages = [{"role": "user", "content": "Question: " + q["question"]}]
        stops = collections.Counter()

        def finish(data):
            content = data.get("content") or []
            rec["hypothesis"] = "".join(b.get("text") or "" for b in content if b.get("type") == "text").strip()
            rec["finish"] = data.get("stop_reason")

        for _ in range(self.rounds):
            data, err = self.call(dict(base, messages=messages))
            if data is None:
                rec["error"] = err
                return
            self.charge(data.get("usage"), rec)
            rec["rounds"] += 1
            rec["served_model"] = data.get("model")
            stops[str(data.get("stop_reason"))] += 1
            content = data.get("content") or []
            uses = [b for b in content if b.get("type") == "tool_use"]
            if data.get("stop_reason") != "tool_use" or not uses:
                finish(data)
                break
            messages.append({"role": "assistant", "content": content})       # as it came, thinking blocks included
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b.get("id"), "content": tool(b.get("name"), b.get("input"))} for b in uses]})
        else:
            messages[-1]["content"].append({"type": "text", "text": LAST_CALL})
            data, err = self.call(dict(base, messages=messages, tool_choice={"type": "none"}))
            if data is None:
                rec["error"] = err
                return
            self.charge(data.get("usage"), rec)
            rec["rounds"] += 1
            rec["hit_round_limit"] = True
            stops[str(data.get("stop_reason"))] += 1
            finish(data)
        rec["stop_reasons"] = dict(stops)

    def loop_openai(self, q, system, rec, tool):
        tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                   "parameters": t["input_schema"]}} for t in TOOLS]
        base = {"model": self.cfg["model"], "max_tokens": self.cfg["max_tokens"], "reasoning_effort": self.effort, "stream": False}
        messages = [{"role": "system", "content": system}, {"role": "user", "content": "Question: " + q["question"]}]
        for _ in range(self.rounds):
            data, err = self.call(dict(base, messages=messages, tools=tools))
            if data is None:
                rec["error"] = err
                return
            self.charge(data.get("usage"), rec)
            rec["rounds"] += 1
            rec["served_model"] = data.get("model")
            try:
                choice = data["choices"][0]
                msg = choice["message"]
            except (KeyError, IndexError, TypeError):
                rec["error"] = "unexpected response shape: " + json.dumps(data, ensure_ascii=False)[:400]
                return
            calls = msg.get("tool_calls") or []
            keep = {"role": "assistant", "content": msg.get("content") or ""}
            if "reasoning_content" in msg:
                keep["reasoning_content"] = msg.get("reasoning_content") or ""   # some APIs want it sent back as it came
            if calls:
                keep["tool_calls"] = calls
            messages.append(keep)
            if not calls:
                rec["hypothesis"] = msg.get("content") or ""
                rec["finish"] = choice.get("finish_reason")
                return
            for c in calls:
                fn = c.get("function") or {}
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except ValueError:
                    args = {}
                messages.append({"role": "tool", "tool_call_id": c.get("id"), "content": tool(fn.get("name"), args)})
        messages.append({"role": "user", "content": LAST_CALL})
        data, err = self.call(dict(base, messages=messages))
        if data is None:
            rec["error"] = err
            return
        self.charge(data.get("usage"), rec)
        rec["rounds"] += 1
        rec["hit_round_limit"] = True
        try:
            rec["hypothesis"] = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError):
            rec["error"] = "unexpected response shape"


def config(a):
    if a.preset:
        cfg = dict(PRESETS[a.preset])
    else:
        if not (a.api and a.url and a.model and a.key_env):
            raise SystemExit("give --preset, or --api, --url, --model and --key-env")
        cfg = {"api": a.api, "url": a.url, "key_env": a.key_env, "model": a.model, "effort": "high", "retry_effort": "max",
               "max_tokens": 8192, "price": {"in": 0.0, "cached": 0.0, "out": 0.0, "write": 0.0, "read": 0.0}, "cap": 20.0}
    for k in ("api", "url", "key_env", "model", "effort", "retry_effort", "max_tokens"):
        if getattr(a, k, None):
            cfg[k] = getattr(a, k)
    if a.price:
        names = ("in", "write", "read", "out") if cfg["api"] == "anthropic" else ("in", "cached", "out")
        vals = [float(x) for x in a.price.split(",")]
        if len(vals) != len(names):
            raise SystemExit(f"--price takes {len(names)} numbers for this API: {','.join(names)}")
        cfg["price"] = dict(zip(names, vals))
    return cfg


def main(argv=None):
    global MCP
    ap = argparse.ArgumentParser(description="answer LongMemEval-S questions with memory_locate and memory_section")
    ap.add_argument("--ws", required=True, help="the directory prepare.py made")
    ap.add_argument("--out", required=True, help="results directory")
    ap.add_argument("--preset", choices=sorted(PRESETS))
    ap.add_argument("--api", choices=["openai", "anthropic"])
    ap.add_argument("--url")
    ap.add_argument("--model")
    ap.add_argument("--key-env", dest="key_env", help="name of the environment variable that holds the key")
    ap.add_argument("--effort", help="reasoning effort (the preset's by default)")
    ap.add_argument("--retry-effort", dest="retry_effort")
    ap.add_argument("--max-tokens", dest="max_tokens", type=int)
    ap.add_argument("--price", help="list prices per million tokens for the estimate: in,write,read,out (anthropic) or in,cached,out")
    ap.add_argument("--rounds", type=int, default=ROUNDS)
    ap.add_argument("--cap", type=float, default=0, help="budget in US dollars; the preset's by default")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--ids", default="", help="only these question IDs, comma separated")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--retry-wrong", dest="retry_wrong", action="store_true",
                    help="re-answer the questions judge.py marked wrong, at the retry effort, into retry.jsonl")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true", help="build the first request and print its size; send nothing")
    a = ap.parse_args(argv)
    cfg = config(a)
    os.makedirs(a.out, exist_ok=True)
    MCP = load_mcp()
    ids = lc.question_ids(a.ws)
    if a.ids:
        want = set(a.ids.split(","))
        ids = [i for i in ids if i in want]
    if a.limit:
        ids = ids[:a.limit]
    lc.check_workspace(a.ws, ids)
    effort, out_name = cfg["effort"], "answers.jsonl"
    if a.retry_wrong:
        answers = lc.latest(os.path.join(a.out, "answers.jsonl"))
        lab = lc.labels(os.path.join(a.out, "judge.jsonl"), answers)
        ids = [i for i in ids if lab.get(i) is False]
        effort, out_name = cfg["retry_effort"], "retry.jsonl"
        if not a.max_tokens:   # thinking at the retry effort runs longer; our retries raised the output limit the same way
            cfg["max_tokens"] = cfg.get("retry_max_tokens", cfg["max_tokens"])
    if a.dry_run:
        q = lc.load_question_dir(a.ws, ids[0])
        probe = run_tool(os.path.join(a.ws, ids[0]), "memory_locate", {"query": "the"})
        body = {"system": SYSTEM.format(date=q["question_date"]) + " " + LAYOUT + TIP, "tools": TOOLS,
                "messages": [{"role": "user", "content": "Question: " + q["question"]}]}
        print(f"{len(ids)} questions; first {ids[0]}: request {len(json.dumps(body, ensure_ascii=False).encode()):,} bytes, "
              f"memory_locate answers {len(probe.encode()):,} bytes; key in ${cfg['key_env']}: "
              f"{'set' if os.environ.get(cfg['key_env']) else 'NOT set'}; nothing sent")
        return 0
    reader = Reader(cfg, effort, a.rounds, a.cap or cfg["cap"], a.out)
    out = os.path.join(a.out, out_name)
    done = set(lc.latest(out))
    todo = [i for i in ids if i not in done]
    print(f"{cfg['model']} ({cfg['api']}, effort {effort}) | {len(todo)} to answer, {len(ids) - len(todo)} done | "
          f"spent so far ~${reader.spent:.2f} of ${reader.cap:.2f}", flush=True)

    def job(qid):
        with lc.LOCK:
            if reader.spent >= reader.cap or reader.halt:
                return None
        return reader.answer(lc.load_question_dir(a.ws, qid), os.path.join(a.ws, qid))

    n = skipped = 0
    with cf.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for rec in pool.map(job, todo):
            if rec is None:
                skipped += 1
                continue
            lc.append_jsonl(out, rec)
            n += 1
            if n % 10 == 0 or rec.get("error"):
                print(f"{n}/{len(todo)} | ~${reader.spent:.2f} | {rec['question_id']} rounds {rec['rounds']}"
                      + (f" | error: {rec['error'][:160]}" if rec.get("error") else ""), flush=True)
    why = reader.halt or ("the budget cap" if skipped else "")
    print(f"answered {n}" + (f"; {skipped} not started because of {why}" if skipped else "") + f" | ~${reader.spent:.2f}", flush=True)
    return 1 if reader.halt else 0


if __name__ == "__main__":
    sys.exit(main())
