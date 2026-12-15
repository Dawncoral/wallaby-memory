#!/usr/bin/env python3
"""judge.py: score the answers with the official LongMemEval judge prompts.

The prompts are copied word for word from LongMemEval's src/evaluation/evaluate_qa.py (MIT license, Di Wu et al.,
https://github.com/xiaowu0162/LongMemEval). The call follows that script too: temperature 0, max_tokens 10, n 1;
an answer is correct when the judge's reply contains "yes". The official judge is GPT-4o (gpt-4o-2024-08-06);
any OpenAI-compatible model can stand in, and the model that actually answered is recorded per question.

Usage:
  OPENAI_API_KEY=... python3 judge.py --ws ws/ --out results/opus                 # answers.jsonl -> judge.jsonl
  OPENAI_API_KEY=... python3 judge.py --ws ws/ --out results/opus --retry         # retry.jsonl -> judge_retry.jsonl
  a judge that reasons first needs room to answer: --max-tokens 1024 --effort low
  Kimi K3.1 Pro as the judge, as in our Opus run: --url https://api.moonshot.cn/v1/chat/completions
    --model kimi-k3.1-pro --effort low --max-tokens 1024 --temperature 1 (it accepts no other temperature)
Only answers not yet judged by this judge model, with this prompt and these settings (temperature, max_tokens,
effort), are sent again; an answer that changed since is sent too. An empty reply from the judge is kept
as an error, not as a "no", and is sent again next time; a refused key or billing stops the run."""
import argparse
import concurrent.futures as cf
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lme_common as lc  # noqa: E402


def get_anscheck_prompt(task, question, answer, response, abstention=False):
    """Copied from LongMemEval src/evaluation/evaluate_qa.py, unchanged."""
    if not abstention:
        if task in ['single-session-user', 'single-session-assistant', 'multi-session']:
            template = "I will give you a question, a correct answer, and a response from a model. Please answer yes if the response contains the correct answer. Otherwise, answer no. If the response is equivalent to the correct answer or contains all the intermediate steps to get the correct answer, you should also answer yes. If the response only contains a subset of the information required by the answer, answer no. \n\nQuestion: {}\n\nCorrect Answer: {}\n\nModel Response: {}\n\nIs the model response correct? Answer yes or no only."
            prompt = template.format(question, answer, response)
        elif task == 'temporal-reasoning':
            template = "I will give you a question, a correct answer, and a response from a model. Please answer yes if the response contains the correct answer. Otherwise, answer no. If the response is equivalent to the correct answer or contains all the intermediate steps to get the correct answer, you should also answer yes. If the response only contains a subset of the information required by the answer, answer no. In addition, do not penalize off-by-one errors for the number of days. If the question asks for the number of days/weeks/months, etc., and the model makes off-by-one errors (e.g., predicting 19 days when the answer is 18), the model's response is still correct. \n\nQuestion: {}\n\nCorrect Answer: {}\n\nModel Response: {}\n\nIs the model response correct? Answer yes or no only."
            prompt = template.format(question, answer, response)
        elif task == 'knowledge-update':
            template = "I will give you a question, a correct answer, and a response from a model. Please answer yes if the response contains the correct answer. Otherwise, answer no. If the response contains some previous information along with an updated answer, the response should be considered as correct as long as the updated answer is the required answer.\n\nQuestion: {}\n\nCorrect Answer: {}\n\nModel Response: {}\n\nIs the model response correct? Answer yes or no only."
            prompt = template.format(question, answer, response)
        elif task == 'single-session-preference':
            template = "I will give you a question, a rubric for desired personalized response, and a response from a model. Please answer yes if the response satisfies the desired response. Otherwise, answer no. The model does not need to reflect all the points in the rubric. The response is correct as long as it recalls and utilizes the user's personal information correctly.\n\nQuestion: {}\n\nRubric: {}\n\nModel Response: {}\n\nIs the model response correct? Answer yes or no only."
            prompt = template.format(question, answer, response)
        else:
            raise NotImplementedError
    else:
        template = "I will give you an unanswerable question, an explanation, and a response from a model. Please answer yes if the model correctly identifies the question as unanswerable. The model could say that the information is incomplete, or some other information is given but the asked information is not.\n\nQuestion: {}\n\nExplanation: {}\n\nModel Response: {}\n\nDoes the model correctly identify the question as unanswerable? Answer yes or no only."
        prompt = template.format(question, answer, response)
    return prompt


def main(argv=None):
    ap = argparse.ArgumentParser(description="judge LongMemEval answers with the official prompts")
    ap.add_argument("--ws", required=True)
    ap.add_argument("--out", required=True, help="the results directory run.py wrote")
    ap.add_argument("--retry", action="store_true", help="judge retry.jsonl into judge_retry.jsonl")
    ap.add_argument("--url", default="https://api.openai.com/v1/chat/completions")
    ap.add_argument("--model", default="gpt-4o-2024-08-06")
    ap.add_argument("--key-env", dest="key_env", default="OPENAI_API_KEY")
    ap.add_argument("--max-tokens", dest="max_tokens", type=int, default=10)
    ap.add_argument("--effort", help="reasoning effort, for a judge that reasons (not sent by default)")
    ap.add_argument("--temperature", type=float, default=0.0,
                    help="0 as in the official script; some reasoning models accept only 1")
    ap.add_argument("--price", default="2.5,10", help="in,out list prices per million tokens, for the estimate")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args(argv)
    key = lc.key_from_env(a.key_env)
    p_in, p_out = (float(x) for x in a.price.split(","))
    src = os.path.join(a.out, "retry.jsonl" if a.retry else "answers.jsonl")
    dst = os.path.join(a.out, "judge_retry.jsonl" if a.retry else "judge.jsonl")
    answers = lc.latest(src)
    lc.check_workspace(a.ws, list(answers))
    params = lc.judge_params(a.temperature, a.max_tokens, a.effort)

    def prompt_for(r):
        q = lc.load_question_dir(a.ws, r["question_id"])
        return get_anscheck_prompt(q["question_type"], q["question"], q["answer"], r["hypothesis"],
                                   abstention="_abs" in str(r["question_id"]))

    prompts = {qid: lc.sha16(prompt_for(r)) for qid, r in answers.items()}
    judged = lc.labels(dst, answers, judge=a.model, prompts=prompts, params=params)
    todo = [r for qid, r in answers.items() if qid not in judged]
    halt = threading.Event()
    why = []

    def job(r):
        if halt.is_set():
            return None
        prompt = prompt_for(r)
        rec = {"question_id": r["question_id"], "hyp_sha": lc.sha16(r["hypothesis"]), "judge_asked": a.model, "judge_model": a.model,
               "prompt_sha": lc.sha16(prompt), "judge_params": params,
               "prompt_tokens": 0, "completion_tokens": 0, "cost_usd": 0.0, "error": ""}
        body = {"model": a.model, "messages": [{"role": "user", "content": prompt}], "n": 1, "temperature": a.temperature,
                "max_tokens": a.max_tokens}
        if a.effort:
            body["reasoning_effort"] = a.effort
        data, err, stop = lc.post_json(a.url, {"Authorization": "Bearer " + key}, body, timeout=180)
        if data is None:
            rec["error"] = err
            if stop and not halt.is_set():
                halt.set()
                why.append(err[:200])
            return rec
        u = data.get("usage") or {}
        rec["prompt_tokens"], rec["completion_tokens"] = u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0
        rec["cost_usd"] = round((rec["prompt_tokens"] * p_in + rec["completion_tokens"] * p_out) / 1e6, 6)
        rec["judge_model"] = data.get("model") or a.model
        try:
            rec["judge_raw"] = (data["choices"][0]["message"].get("content") or "").strip()
        except (KeyError, IndexError, TypeError):
            rec["error"] = "unexpected response shape"
            return rec
        if not rec["judge_raw"]:
            rec["error"] = "the judge returned an empty reply (a judge that reasons first needs a larger --max-tokens)"
            return rec
        rec["label"] = "yes" in rec["judge_raw"].lower()
        return rec

    n = bad = skipped = 0
    with cf.ThreadPoolExecutor(max_workers=max(1, a.workers)) as pool:
        for rec in pool.map(job, todo):
            if rec is None:
                skipped += 1
                continue
            lc.append_jsonl(dst, rec)
            n += 1
            bad += bool(rec.get("error"))
    print(f"judged {n} ({bad} with errors); {len(judged)} were already judged by {a.model} with these settings | {dst}")
    if why:
        print(f"stopped: the API refused the key, the billing or the access ({why[0]}); {skipped} not sent")
    return 1 if bad or why else 0


if __name__ == "__main__":
    sys.exit(main())
