# LongMemEval-S results

- First pass: **482/500 (96.4%)**
- With retry: **494/500 (98.8%)**. 18 questions judged wrong were answered once more (effort max, no added rules); 12 of them were then judged correct.
- Reader: claude-opus-5-5. Judge: kimi-k3.1-pro.
- Questions answered: 500; judged: 500; answer errors on file: 0.

| Question type | Questions | First pass | With retry |
|---|---|---|---|
| knowledge-update | 78 | 76/78 (97.4%) | 78/78 (100.0%) |
| multi-session | 133 | 121/133 (91.0%) | 128/133 (96.2%) |
| single-session-assistant | 56 | 56/56 (100.0%) | 56/56 (100.0%) |
| single-session-preference | 30 | 29/30 (96.7%) | 30/30 (100.0%) |
| single-session-user | 70 | 70/70 (100.0%) | 70/70 (100.0%) |
| temporal-reasoning | 133 | 130/133 (97.7%) | 132/133 (99.2%) |

Abstention questions: first pass 29/30 (96.7%), with retry 30/30 (100.0%).

Evidence sessions (the dataset's labels): 948; the reader read 898, saw 33 listed but did not read them, and was never shown 17.

Rounds per question: 4.73 on average; 0 questions hit the round limit. Tool calls: memory_locate 1675, memory_section 1409.

Estimated cost at the list prices in run.py and judge.py (your bill is what the provider charges): answers.jsonl $36.90, retry.jsonl $6.61, judge.jsonl $0.48, judge_retry.jsonl $0.02.
