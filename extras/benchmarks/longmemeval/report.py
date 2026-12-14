#!/usr/bin/env python3
"""report.py: the scores of one results directory, as Markdown (report.md) and JSON (report.json).

Two scores, side by side:
  first pass   each question answered once and judged once
  with retry   the questions judged wrong were answered again once (run.py --retry-wrong: a higher reasoning
               effort, no added rules) and judged again; a retry judged correct counts
Also: by question type, the abstention questions (IDs ending in _abs), how much of the evidence the reader saw
(from the dataset's own evidence labels, no model involved), rounds, errors, the models that answered, and the
estimated cost.

Usage: python3 report.py --ws ws/ --out results/opus [--judge MODEL]   (--judge: count only that judge's verdicts)"""
import argparse
import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lme_common as lc  # noqa: E402


def pct(n, d):
    return f"{n}/{d} ({100.0 * n / d:.1f}%)" if d else f"{n}/0"


def build(ws, out, judge=None):
    answers = lc.latest(os.path.join(out, "answers.jsonl"))
    retry = lc.latest(os.path.join(out, "retry.jsonl"))
    first = lc.labels(os.path.join(out, "judge.jsonl"), answers, judge)
    second = lc.labels(os.path.join(out, "judge_retry.jsonl"), retry, judge)
    asked = sorted({str(j.get("judge_asked", j.get("judge_model"))) for f in ("judge.jsonl", "judge_retry.jsonl")
                    for j in lc.read_jsonl(os.path.join(out, f)) if not j.get("error")})
    ids = [i for i in lc.question_ids(ws) if i in answers]
    final = {q: first.get(q) or second.get(q, False) for q in ids if q in first}
    types = collections.defaultdict(lambda: [0, 0, 0])
    for q in ids:
        if q not in first:
            continue
        t = types[answers[q]["question_type"]]
        t[0] += 1
        t[1] += first[q]
        t[2] += final[q]
    abst = [q for q in ids if q.endswith("_abs") and q in first]
    ev = {"total": 0, "read": 0, "listed_not_read": 0, "never_shown": 0}
    for q in ids:
        r = answers[q]
        total, located, read = r.get("evidence") or 0, set(r.get("evidence_located") or []), set(r.get("evidence_read") or [])
        ev["total"] += total
        ev["read"] += len(read)
        ev["listed_not_read"] += len(located - read)
        ev["never_shown"] += total - len(located | read)
    cost = {f: round(sum(r.get("cost_usd") or 0 for r in lc.read_jsonl(os.path.join(out, f))), 2)
            for f in ("answers.jsonl", "retry.jsonl", "judge.jsonl", "judge_retry.jsonl")}
    recs = list(answers.values())
    return {
        "questions": len(ids), "judged": len(first),
        "first_pass": sum(first.get(q, False) for q in ids), "with_retry": sum(final.values()),
        "retried": len(retry), "retry_correct": sum(1 for q, v in second.items() if v and first.get(q) is False),
        "retry_effort": sorted({r.get("effort") for r in retry.values()}),
        "by_type": {k: {"questions": v[0], "first_pass": v[1], "with_retry": v[2]} for k, v in sorted(types.items())},
        "abstention": {"questions": len(abst), "first_pass": sum(first[q] for q in abst), "with_retry": sum(final[q] for q in abst)},
        "evidence_sessions": ev,
        "rounds_mean": round(sum(r.get("rounds") or 0 for r in recs) / len(recs), 2) if recs else 0,
        "hit_round_limit": sum(1 for r in recs if r.get("hit_round_limit")),
        "tool_calls": dict(collections.Counter(c["name"] for r in recs for c in r.get("tool_calls") or [])),
        "served_models": sorted({str(r.get("served_model") or r.get("model")) for r in recs}),
        "judge_models": sorted({str(j.get("judge_model")) for j in lc.read_jsonl(os.path.join(out, "judge.jsonl"))}),
        "judges_asked": asked, "judge_counted": judge or "all",
        "errors": sum(1 for r in lc.read_jsonl(os.path.join(out, "answers.jsonl")) if r.get("error")),
        "estimated_cost_usd": cost,
    }


def markdown(rep):
    n = rep["judged"]
    lines = ["# LongMemEval-S results", "",
             f"- First pass: **{pct(rep['first_pass'], n)}**",
             f"- With retry: **{pct(rep['with_retry'], n)}**. {rep['retried']} questions judged wrong were answered once more "
             f"(effort {', '.join(map(str, rep['retry_effort'])) or 'n/a'}, no added rules); {rep['retry_correct']} of them were then judged correct.",
             f"- Reader: {', '.join(rep['served_models'])}. Judge: {', '.join(rep['judge_models']) or 'n/a'}.",
             f"- Questions answered: {rep['questions']}; judged: {n}; answer errors on file: {rep['errors']}.", ""]
    if len(rep["judges_asked"]) > 1 and rep["judge_counted"] == "all":
        lines[-1:-1] = [f"- More than one judge on file ({', '.join(rep['judges_asked'])}): each answer counts its latest "
                        "verdict. Use --judge to count one judge only."]
    lines += ["| Question type | Questions | First pass | With retry |", "|---|---|---|---|"]
    for k, v in rep["by_type"].items():
        lines.append(f"| {k} | {v['questions']} | {pct(v['first_pass'], v['questions'])} | {pct(v['with_retry'], v['questions'])} |")
    a, e = rep["abstention"], rep["evidence_sessions"]
    lines += ["", f"Abstention questions: first pass {pct(a['first_pass'], a['questions'])}, with retry {pct(a['with_retry'], a['questions'])}.",
              "", f"Evidence sessions (the dataset's labels): {e['total']}; the reader read {e['read']}, "
              f"saw {e['listed_not_read']} listed but did not read them, and was never shown {e['never_shown']}.",
              "", f"Rounds per question: {rep['rounds_mean']} on average; {rep['hit_round_limit']} questions hit the round limit. "
              f"Tool calls: {', '.join(f'{k} {v}' for k, v in sorted(rep['tool_calls'].items()))}.",
              "", "Estimated cost at the list prices in run.py and judge.py (your bill is what the provider charges): "
              + ", ".join(f"{k} ${v:.2f}" for k, v in rep["estimated_cost_usd"].items()) + "."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="scores of a LongMemEval results directory")
    ap.add_argument("--ws", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--judge", help="count only the verdicts of this judge model (the name given to judge.py --model)")
    a = ap.parse_args(argv)
    rep = build(a.ws, a.out, a.judge)
    md = markdown(rep)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "report.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
