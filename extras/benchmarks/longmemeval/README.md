<!-- wallaby-agent-rules 1.5.2 -->
# LongMemEval-S with the Memory MCP

Rerun LongMemEval-S, the benchmark of 500 questions about a user's past chats, with the same layout and the same two tools our runs used. You bring API keys for the reader and the judge; the kit does the rest. Four scripts, standard library only.

## Where this comes from

Our published result is 96.0% on LongMemEval-S with Kimi K3.1 Pro as the reader and GPT-4o as the judge, after two retry rounds on missed questions. The method and its limits are in [the write-up](https://wallabytoken.com/blog/p/longmemeval-s-kimi-k31-pro). That run used an earlier version of our internal read tools; a later run with Claude Opus 5.5 used the current one. Both read tools the benchmark needs are now in the [Memory MCP](../../memory-mcp/): `memory_locate` with entries, and `memory_section`.

We replayed every tool call of our internal Opus run of 2026-12-08, 3,000 of them, and of the Kimi run, 4,208, against our current tools and the open ones, with no model involved. Both returned the same entries, line numbers, order and text on every call [measured, 2026-12-09]. Only the labels differ: ours are in Chinese. The earlier version behind the published number gave answers of a different length on 744 of the Kimi run's 4,208 calls, so the kit reproduces our current tools, not that exact run.

## Run it

```sh
python3 prepare.py --download --data longmemeval_s_cleaned.json --ws ws/
ANTHROPIC_API_KEY=... python3 run.py --preset opus --ws ws/ --out results/opus
OPENAI_API_KEY=...    python3 judge.py --ws ws/ --out results/opus
python3 report.py --ws ws/ --out results/opus
```

To retry the questions judged wrong, run these two before `report.py`:

```sh
ANTHROPIC_API_KEY=... python3 run.py --preset opus --ws ws/ --out results/opus --retry-wrong
OPENAI_API_KEY=...    python3 judge.py --ws ws/ --out results/opus --retry
```

- **`prepare.py`** downloads the cleaned S file from Hugging Face and stops if its sha256 differs from the file we used. You can also point `--data` at a copy you already have. Each question becomes a small project: `history.md` holds one entry per chat session, newest first, under a heading `### D-<seq> · <date> · <first user message>`. `.memory/entry_files.json` registers it. The question, its answer and its evidence labels go to `ws/_answer_keys/`, outside every project, so the reader cannot open them.
- **`run.py`** gives the reader one fresh conversation per question and two tools, `memory_locate` and `memory_section`, with up to 30 rounds. The system prompt and tool descriptions are the ones our Opus run used, word for word, except for the file name. That is why the locate description mentions sources a benchmark project does not have. Widening is on, as in that run: a query that matches nothing is answered for fewer words, and the answer says which words it dropped. `memory_section` reads only `history.md`. Results go to `answers.jsonl`. A stopped run resumes where it stopped. `--dry-run` builds the first request and sends nothing. It refuses a workspace made by an earlier `prepare.py`, which kept each answer inside the question's project: prepare it again into a new directory. In our 2026-12-10 run, all 1,568 `memory_section` calls, retry included, read `history.md` [measured, 2026-12-14].
- **`judge.py`** uses the official judge prompts, copied unchanged from LongMemEval's `evaluate_qa.py`, with the official settings. The default judge is `gpt-4o-2024-08-06`; any OpenAI-compatible model can stand in with `--url` and `--model`. Each record keeps the model you asked for and the model that answered; a judge model not used before judges every answer again. It keeps an empty reply as an error, not as a "no", and sends it again next time. A refused key or billing stops the run. A judge that reasons first needs `--max-tokens 1024 --effort low`; Kimi K3.1 Pro also needs `--temperature 1`, the only one it accepts.
- **`report.py`** writes `report.md` and `report.json`: both scores, the score per question type, the abstention questions, how many evidence sessions the reader read, rounds, errors and cost. With more than one judge on file it says so; `--judge <model>` counts that judge only.

## Presets

| Preset | Reader | API | Key variable |
|---|---|---|---|
| `opus` | `claude-opus-5-5`, effort `high`, 16,000 output tokens; retry at `max`, 32,000 | Anthropic Messages | `ANTHROPIC_API_KEY` |
| `kimi-wallaby` | `kimi-k3.1-pro`, effort `high`, 4,096 output tokens; retry at `max`, 16,384 | Wallaby, OpenAI-compatible | `WALLABY_API_KEY` |

Any other OpenAI-compatible reader: `--api openai --url <chat completions URL> --model <id> --key-env <variable>`. Add `--price in,cached,out` to make the budget estimate mean something. The presets estimate at the model maker's list prices: Anthropic's for `opus`, Moonshot's for `kimi-wallaby`. For Claude Opus 5.5 those are $4 per million input tokens, $5 for a five-minute cache write, $0.20 for a cache read and $20 for output, as of 2026-12-15.

Keys are read from environment variables only. The kit never writes or prints them, and error text is scrubbed of anything shaped like a key.

## Two scores

- **First pass**: every question answered once, judged once.
- **With retry**: the questions judged wrong are answered once more at a higher reasoning effort and output limit, with no added rules, and judged again. A retry judged correct counts.

Report both, and say how the retry was done. Our published 96.0% includes two retry rounds, and its second round added three prompt lines; the kit's retry adds none.

## Our run with this kit

On 2026-12-10 we ran the kit as it was that day: the `opus` preset as the reader, and Kimi K3.1 Pro as the judge with `--url https://api.moonshot.cn/v1/chat/completions --model kimi-k3.1-pro --key-env MOONSHOT_API_KEY --effort low --max-tokens 1024 --temperature 1` [measured].

| Score | Result |
|---|---|
| First pass | 482/500, 96.4% |
| With retry: 18 answered again at effort max, 12 then judged correct | 494/500, 98.8% |

No answer ended in an error, and no question hit the 30-round limit. The reader made 3,084 tool calls. The estimate at list prices was $36.90 for the answers, $6.61 for the retry and $0.50 for the judge.

The raw files are in [`results/opus-5.5-kit-2026-12-10/`](results/opus-5.5-kit-2026-12-10/): every answer with its tool calls, the retries, both judge files and the report. After `prepare.py`, `python3 report.py --ws ws/ --out results/opus-5.5-kit-2026-12-10` computes the same scores from them. The answers quote text from the dataset. The kit has changed since in three ways, and none of them touches what that run did: the answer keys moved out of the projects, `memory_section` reads only `history.md`, and the judge handles empty replies and refused keys. In that run every `memory_section` call read `history.md`, and the judge gave no empty reply [measured, 2026-12-14].

We read the 12 retries the judge passed. Ten now match the expected answer. The other two say nearly what the first pass said, so the judge changed its mind, not the reader; without them the score with retry is 492/500.

Our internal run of 2026-12-08, with the same reader and judge, scored 481/500 on the first pass. In both runs, 477 questions were right and 14 wrong. This is one run, and its judge is not the official GPT-4o.

## What it costs

Estimated from the token counts of our own runs at list prices. Your bill is what your provider charges.

| Run | Estimated cost |
|---|---|
| Claude Opus 5.5, effort high, 500 questions (2026-12-10) | $36.90 |
| Its retry of 18 questions at effort max | $6.61 |
| Kimi K3.1 Pro at Moonshot list prices, effort high, 500 questions, 12 rounds | $17.24 |
| `deepseek-flash`, effort max, 500 questions, 12 rounds | $1.80 |
| GPT-4o judge, 764 answers | $0.35 |

`--cap` stops starting new questions once the estimate reaches it; the default is $60 for `opus` and $30 for `kimi-wallaby`.

## Not the same as our runs

- Labels in the tool answers are English here, Chinese in ours. We have not measured what that changes.
- `history.md` has no title line; our file had two lines above the first entry. Line numbers are 2 lower, and the entries and lines are otherwise identical [measured on all 500 questions].
- The Kimi and DeepSeek runs in the table used 12 rounds and an earlier tool text; the presets allow 30.
- One run is one data point. Scores move with the model version and the judge.

## Check the kit offline

```sh
python3 -m unittest discover -s tests -v   # a made-up dataset and a stand-in API: no key, no network
```

## License

The kit is part of this repository and under its license. The LongMemEval dataset and the judge prompts are MIT-licensed, by Di Wu et al.: [github.com/xiaowu0162/LongMemEval](https://github.com/xiaowu0162/LongMemEval).
