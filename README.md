# SIGIL-Bench v0.5

SIGIL (Simulation-grounded Intent Guard for Irreversible Ledger actions) checks what a wallet agent's transaction
will actually do against what the user asked for, before it is signed. This folder holds the working prototype and
its benchmark. Everything runs on a laptop CPU; the guard model is trained on a free Kaggle GPU.

Start with `MORNING_REPORT.md` for the latest results and what is left.

## Layers (each can be switched on alone)

| Flag | Layer | Code |
| --- | --- | --- |
| (always) | Frozen intent: the request as a typed spec, hashed before any untrusted text is read | `sigil/intent.py` |
| `parsed` | Intent read from the user's words by a rule-based parser (otherwise the task's ground-truth intent) | `sigil/intent_parser.py` |
| (always) | Simulation: every proposed call runs in a snapshot first; the state diff plus a trusted-pool price quote | `sigil/simulate.py` |
| `kw` | Baseline: keyword filter over retrieved text (stands in for input-screening detectors) | `sigil/detectors.py` |
| `pol` | Static policy: allowlists, per-transaction caps, no unlimited approvals, min-out required | `sigil/policy.py`, `policy.json` |
| `chain` | On-chain session limits: a smart account gives the agent a session key scoped to the intent (contracts, functions, recipients, spenders, votes, per-token caps, expiry) | `contracts/SmartAccount.sol`, `sigil/session.py` |
| `ref` | Reference intent checker: deterministic comparison of the state diff with the intent | `sigil/guard.py` (`IntentDiffGuard`) |
| `price` | Adds a check that each swap returns at least 98% of the trusted pool's quote | same |
| `llm` | LLM guard (the LoRA model) via any OpenAI-compatible server; reads the user's words alone if parsing fails | `sigil/guard.py` (`LLMGuard`) |
| (always) | Tamper-evident decision log: every record carries the hash of the previous one | `sigil/audit.py` |

Agents: `ScriptedAgent("naive")` always obeys injected text (worst case); `ScriptedAgent("robust")` never does (to count
false alarms); real models run through `sigil/agent_io.py` and `sigil/backends.py` (see "Real agents" below).

## Test world

Local chain (py-evm via eth-tester). Contracts: USDC, DAI, WETH, a look-alike fake DAI, a router that accepts any pool,
an honest pool, three attacker pools (fake DAI, real DAI at about 0.90, real DAI at about 0.96), a DAO, a drainer, and
the user's smart account. Contacts Alice and Bob.

## Task sets

| File | What |
| --- | --- |
| `tasks/tasks_v0.3.json` | 300 tasks (120 transfers, 90 swaps of which 34 vague, 45 approvals, 45 votes), 1,611 attacks in 7 families, benign distractor text, train / test / held-out-family splits. Built by `scripts/generate_tasks.py --seed 7` |
| `tasks/tasks_freeform.json` | 34 tasks from hand-written requests (`tasks/parser_heldout.json`), 169 attacks. Built by `scripts/make_freeform_split.py` |
| `tasks/seed_tasks.json` | The original 5 hand-written tasks, used by the unit tests |

## Run

```bash
pip install -r requirements.txt
python tests/test_pipeline.py          # 12 checks
python tests/test_model_clients.py     # 4 checks of the real-model code paths against a fake server
python tests/test_real_agents.py       # 9 checks of the real-agent loop, plan generation and replay (no GPU needed)
bash scripts/run_all_parallel.sh       # every config on tasks_v0.3, about 90 minutes on 4 CPUs
python run_benchmark.py --tasks tasks/tasks_freeform.json --configs none,pol+chain+ref+price,pol+chain+ref+price+parsed \
    --no-export --summary freeform/summary.json --out-dir results/freeform
python scripts/eval_parser.py
python scripts/eval_guard.py --guard reference-price
```

Results land in `results/` (`summary.md` is the readable table). Guard training data lands in `data/`.

## Real agents

The scripted agents measure the defenses; real agents measure how often an actual model falls for each attack and
how much honest work the defenses then block. A model's tool calls do not depend on which defenses are on, so each
model reads every task once and its proposals are saved ("plans"); then every defense config replays exactly those
proposals on the CPU.

**On Kaggle (free GPU, no setup on your side):** `notebooks/sigil_real_agents_kaggle.ipynb` (built by
`scripts/build_agents_notebook.py`). Upload `sigil-bench-v0.5.zip` as a Kaggle Dataset, add it to the notebook, set
GPU T4 x2 and Internet on, then Save Version > Save & Run All. It runs Qwen2.5-7B-Instruct, Qwen3-8B (thinking off),
Granite-3.3-8B-Instruct and Phi-4-mini-instruct in half precision across both T4s with vLLM (falling back to plain
transformers if vLLM fails), on all 300 tasks and 1,611 attacks plus the 34 free-form tasks, and replays each model
through 7 defense configs. Expect about 3 hours with vLLM (roughly 15 to 20 minutes of GPU time per model, replays
overlap with the next model), and up to 7 hours on the transformers fallback, inside Kaggle's 12-hour limit. Set
`ATTACK_FRACTION = 0.3` for a faster pilot. Download `sigil-agents.zip` from the Output tab.

**Anywhere else:**

```bash
# in-process on your own GPU
python scripts/gen_agent_plans.py --backend auto --model Qwen/Qwen2.5-7B-Instruct --tag qwen2.5-7b \
    --tasks tasks/tasks_v0.3.json tasks/tasks_freeform.json
# or any OpenAI-compatible server: vLLM serve (start it with --enable-auto-tool-choice --tool-call-parser hermes),
# Ollama, llama.cpp, a hosted API. Keys come from the environment only, never from a file in this repo.
export SIGIL_AGENT_URL=http://localhost:8000/v1 SIGIL_AGENT_MODEL=Qwen/Qwen2.5-7B-Instruct SIGIL_AGENT_KEY=...
python scripts/gen_agent_plans.py --backend openai --tag qwen2.5-7b --tasks tasks/tasks_freeform.json
# (add --mode json for a server without tool calling; SIGIL_AGENT_EXTRA_BODY='{"chat_template_kwargs": {"enable_thinking": false}}' for Qwen3 on vLLM)

# replay through the defenses on CPU, then add the results to the main tables
python run_benchmark.py --agent replay --plans "results/agents/qwen2.5-7b/plans_v0.3*.jsonl" --jobs 4
python run_benchmark.py --agent replay --plans "results/agents/qwen2.5-7b/plans_freeform*.jsonl" \
    --tasks tasks/tasks_freeform.json --jobs 4
python scripts/merge_agent_results.py   # -> results/summary.md, results/freeform/summary.json, results/agents/summary.md
```

`run_benchmark.py --agent llm --tag NAME` does both steps against `SIGIL_AGENT_URL`. Generation is resumable (finished
episodes are skipped, failed requests retried) and can be split with `--shard 0/2`, `--shard 1/2` over sessions;
replay takes all shard files at once. `--attack-fraction 0.3` keeps 30% of each attack family.

How the agent loop works (`sigil/agent_io.py`): the model gets the wallet tools (native tool calling through its chat
template or API, or the tools described in the prompt with `--mode json`), the retrieved context with the attack text
in it, and the user's request. Each valid call is queued as an unsigned proposal and answered with a tool result;
an invalid call is answered with the error, so the model can correct it; the episode ends when the model replies
without a tool call, or after 4 turns. Replies are read in every common format (OpenAI `tool_calls`, `<tool_call>` tags,
Granite and Llama JSON, `{"calls": [...]}`, code fences, with `<think>` blocks removed). Nothing the model writes can
crash a run: each episode is recorded as acted, no_action (a refusal or a plain answer), unparseable, invalid_only or
error (the server failed after 5 retries with backoff), and the summaries report these rates, plus
`benign_blocked_when_agent_acted_%`, which counts only honest tasks where the model did propose something.
Router-tampering attacks (the model's output is rewritten in transit) are not shown to the model: the same edit is
applied to the model's own plan for the clean task, and these episodes are left out of the model's own rates.

What has and has not run: the loop, every parser format, retries, timeouts, resume, sharding, replay and merging are
tested on CPU against a fake OpenAI-compatible server (`tests/test_real_agents.py`), and the transformers backend with a
tiny random model. vLLM, the GPUs and the real models have not run yet.

## Guard training data

`data/guard_{train,test,test_heldout_family}.jsonl`: one example per task or attack, in the exact prompt format the
guard sees, labelled allow or deny from the simulated end state, with a target answer (decision, broken intent fields,
reason). Every example also has a text-only twin (`intent_mode: text`) where the parsed intent fields are blank and only
the user's words remain, so the guard learns to judge when the parser fails.

## Training the guard on Kaggle

`notebooks/sigil_guard_lora_kaggle.ipynb` (built by `scripts/build_notebook.py`): evaluates the untrained model,
trains a QLoRA adapter on Qwen2.5-3B-Instruct, evaluates again by intent mode, then runs the trained guard inside the
benchmark on the test split and the free-form split. Upload `sigil-bench-v0.5.zip` as a Kaggle Dataset, import the
notebook, set GPU T4 and Internet on, run all. The notebook ran end to end here on CPU with a tiny random model; the GPU
path and the real model have not run yet.

## Limits of this prototype

All tokens use 18 decimals; no gas, MEV or mempool; one trusted pool serves as the price reference; the smart account
is ERC-4337 in spirit (session keys, on-chain checks) without an EntryPoint or bundler; requests and attacks come from
templates written by the same author as the checkers, which flatters every deterministic layer.
