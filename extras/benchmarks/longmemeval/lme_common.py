"""Shared pieces of the LongMemEval kit: the dataset, result files and one HTTP call. Standard library only."""
import gzip
import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

DATA_URL = "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json"
DATA_SHA256 = "d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442"   # the file our runs used
HISTORY = "history.md"
KEYS = "_answer_keys"      # beside the question directories, outside every root the reader can see
USER_AGENT = "longmemeval-kit/1.0"
RETRY_CODES = {408, 409, 425, 429, 500, 502, 503, 504, 529}
LOCK = threading.Lock()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha16(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def load_questions(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(path):
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_jsonl(path, rec):
    with LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def latest(path):
    """The last record without an error, per question."""
    return {r["question_id"]: r for r in read_jsonl(path) if not r.get("error")}


def labels(path, answers, judge=None, prompts=None, params=None):
    """question_id -> True/False, only where the judged text is the answer on file now.
    With judge, only that judge's verdicts count (the model asked for; older records name the model that answered).
    With prompts (question_id -> sha16 of the judge prompt) and params (see judge_params), a verdict given to another
    prompt or with other settings does not count either. Records from before 1.5.2 carry neither and still count."""
    out = {}
    for j in read_jsonl(path):
        q = j.get("question_id")
        if judge and j.get("judge_asked", j.get("judge_model")) != judge:
            continue
        if prompts is not None and j.get("prompt_sha") not in (None, prompts.get(q)):
            continue
        if params is not None and j.get("judge_params") not in (None, params):
            continue
        if not j.get("error") and "label" in j and q in answers and j.get("hyp_sha") == sha16(answers[q].get("hypothesis")):
            out[q] = bool(j["label"])
    return out


def judge_params(temperature, max_tokens, effort):
    """The judge settings a verdict depends on, as one string stored with it."""
    return "temperature=%s max_tokens=%s effort=%s" % (float(temperature), int(max_tokens), effort or "-")


def question_file(ws, qid):
    return os.path.join(ws, KEYS, str(qid) + ".json")


def load_question_dir(ws, qid):
    with open(question_file(ws, qid), encoding="utf-8") as f:
        return json.load(f)


def check_workspace(ws, ids):
    """Stop on a workspace an earlier prepare.py made: it kept each answer inside the project the reader can read."""
    old = [q for q in ids if os.path.exists(os.path.join(ws, q, "question.json"))]
    if old:
        raise SystemExit(f"{ws} keeps the answers inside the question directories ({old[0]}/question.json and "
                         f"{len(old) - 1} more), where the reader can open them; run prepare.py again into a new directory")
    missing = [q for q in ids if not os.path.isfile(question_file(ws, q))]
    if missing:
        raise SystemExit(f"{ws} has no answer key for {missing[0]} ({len(missing)} missing); run prepare.py again")


def question_ids(ws):
    with open(os.path.join(ws, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)["question_ids"]


def key_from_env(name):
    key = os.environ.get(name or "")
    if not key:
        raise SystemExit(f"set the API key in the environment variable {name}; this kit reads keys from nowhere else")
    return key


def scrub(text):
    """Error text goes into result files: drop anything shaped like a key."""
    return re.sub(r"(sk-|ak-)[A-Za-z0-9_\-]{8,}", "<key>", text or "")


def post_json(url, headers, body, timeout=900, tries=6):
    """POST JSON. Returns (response, error text, stop): stop is True when retrying cannot help (key, billing, access)."""
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    err = ""
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method="POST",
                                     headers=dict(headers, **{"Content-Type": "application/json", "User-Agent": USER_AGENT}))
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8", "replace")), "", False
        except urllib.error.HTTPError as exc:
            err = "HTTP %d: %s" % (exc.code, scrub(exc.read().decode("utf-8", "replace")[:400]))
            if exc.code in (401, 402, 403):
                return None, err, True
            if exc.code not in RETRY_CODES:
                return None, err, False
            wait = exc.headers.get("retry-after") if exc.headers else None
            try:
                wait = float(wait)
            except (TypeError, ValueError):
                wait = 3 * 2 ** attempt
            time.sleep(min(120, max(1.0, wait)))
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError) as exc:
            err = f"{type(exc).__name__}: {exc}"
            time.sleep(min(60, 3 * 2 ** attempt))
    return None, err, False
