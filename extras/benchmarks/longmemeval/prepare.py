#!/usr/bin/env python3
"""prepare.py: turn LongMemEval-S into one small project per question.

Each question gets a directory with
  history.md                its chat history as entries, one per session, newest first:
                            ### D-<seq> · <date> · <first user message, 80 characters>
                            then the session time, then one line per message ("user: ..." / "assistant: ...";
                            a message's own line breaks become continuation lines indented two spaces, so a
                            line of the chat that starts with # never becomes a heading)
  .memory/entry_files.json  {"files": ["history.md"]}: memory_locate treats history.md as an entry file
and <ws>/_answer_keys/<question ID>.json holds the question, its date, type, answer, evidence sessions and where each
entry sits. The answer keys sit outside every question's directory, so the reader cannot open them with the tools.
This is the layout our runs used (the entry layout); the model sees only history.md, through the two tools.

Usage:
  python3 prepare.py --data longmemeval_s_cleaned.json --ws ws/          # a file you already have (.json or .json.gz)
  python3 prepare.py --download --data longmemeval_s_cleaned.json --ws ws/
The dataset is LongMemEval (cleaned), MIT license, Di Wu et al.: https://github.com/xiaowu0162/LongMemEval
A download is checked against the sha256 of the file our runs used and stops when it differs."""
import argparse
import collections
import json
import os
import shutil
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lme_common as lc  # noqa: E402


def day(when):
    """'2023/05/25 (Thu) 20:21' -> '2023-05-25'"""
    return when[:10].replace("/", "-")


def message_lines(m):
    parts = [ln.rstrip() for ln in (m.get("content") or "").split("\n") if ln.strip()]
    if not parts:
        return [f"{m['role']}:"]
    return [f"{m['role']}: {parts[0].strip()}"] + ["  " + p.strip() for p in parts[1:]]


def session_lines(sess):
    return [ln for m in sess for ln in message_lines(m)]


def history(d):
    """(the lines of history.md, [[first line, last line, entry ID, session ID], ...])"""
    order = sorted(range(len(d["haystack_sessions"])), key=lambda i: d["haystack_dates"][i])
    blocks = []
    for k, i in enumerate(order, 1):
        sess, when = d["haystack_sessions"][i], d["haystack_dates"][i]
        first = next((" ".join((m.get("content") or "").split()) for m in sess if m["role"] == "user"), "")
        blocks.append((k, d["haystack_session_ids"][i],
                       [f"### D-{k:03d} · {day(when)} · {first[:80]}", "", when] + session_lines(sess) + [""]))
    lines, entries = [], []
    for k, sid, blk in sorted(blocks, reverse=True):          # newest first
        start = len(lines) + 1
        lines += blk
        entries.append([start, len(lines), f"D-{k:03d}", sid])
    return lines, entries


def build(d, ws):
    qid = str(d["question_id"])
    if qid in ("", ".", "..", lc.KEYS) or "/" in qid or "\\" in qid:
        raise SystemExit(f"question ID {qid!r} cannot be a directory name here; nothing more was prepared")
    root = os.path.join(ws, qid)
    os.makedirs(os.path.join(root, ".memory"), exist_ok=True)
    lines, entries = history(d)
    with open(os.path.join(root, lc.HISTORY), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    with open(os.path.join(root, ".memory", "entry_files.json"), "w", encoding="utf-8") as f:
        json.dump({"files": [lc.HISTORY]}, f)
    q = {k: d.get(k) for k in ("question_id", "question_type", "question", "question_date", "answer", "answer_session_ids")}
    q["entries"] = entries
    os.makedirs(os.path.join(ws, lc.KEYS), exist_ok=True)
    with open(lc.question_file(ws, d["question_id"]), "w", encoding="utf-8") as f:
        json.dump(q, f, ensure_ascii=False)


def download(path):
    tmp = path + ".part"
    print(f"downloading {lc.DATA_URL}", flush=True)
    req = urllib.request.Request(lc.DATA_URL, headers={"User-Agent": lc.USER_AGENT})
    with urllib.request.urlopen(req, timeout=600) as resp, open(tmp, "wb") as f:
        shutil.copyfileobj(resp, f)
    got = lc.sha256_file(tmp)
    if got != lc.DATA_SHA256:
        raise SystemExit(f"the download's sha256 is {got}, not {lc.DATA_SHA256} (the file our runs used); "
                         f"it is kept at {tmp} and nothing was prepared")
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="LongMemEval-S as one small project per question")
    ap.add_argument("--data", required=True, help="the dataset file (.json or .json.gz); with --download, where to save it")
    ap.add_argument("--download", action="store_true", help="fetch the cleaned S file from Hugging Face first")
    ap.add_argument("--ws", required=True, help="directory for the per-question projects")
    ap.add_argument("--ids", default="", help="only these question IDs, comma separated")
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions")
    a = ap.parse_args(argv)
    if a.download:
        download(a.data)
    data = lc.load_questions(a.data)
    if a.ids:
        want = set(a.ids.split(","))
        data = [d for d in data if str(d["question_id"]) in want]
    if a.limit:
        data = data[:a.limit]
    os.makedirs(a.ws, exist_ok=True)
    for d in data:
        build(d, a.ws)
    sha = lc.sha256_file(a.data)
    manifest = {"dataset": os.path.basename(a.data), "sha256": sha, "same_file_as_our_runs": sha == lc.DATA_SHA256,
                "questions": len(data), "by_type": dict(collections.Counter(d["question_type"] for d in data)),
                "question_ids": [str(d["question_id"]) for d in data]}
    with open(os.path.join(a.ws, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    note = "" if manifest["same_file_as_our_runs"] else " (not the file our runs used: compare with care)"
    print(f"prepared {len(data)} questions in {a.ws}{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
