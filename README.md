# SIGIL-Bench v0.4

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
false alarms); `LLMAgent` runs a real model through an OpenAI-compatible server.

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
bash scripts/run_all_parallel.sh       # every config on tasks_v0.3, about 90 minutes on 4 CPUs
python run_benchmark.py --tasks tasks/tasks_freeform.json --configs none,pol+chain+ref+price,pol+chain+ref+price+parsed \
    --no-export --summary freeform/summary.json --out-dir results/freeform
python scripts/eval_parser.py
python scripts/eval_guard.py --guard reference-price
```

Results land in `results/` (`summary.md` is the readable table). Guard training data lands in `data/`.

## Guard training data

`data/guard_{train,test,test_heldout_family}.jsonl`: one example per task or attack, in the exact prompt format the
guard sees, labelled allow or deny from the simulated end state, with a target answer (decision, broken intent fields,
reason). Every example also has a text-only twin (`intent_mode: text`) where the parsed intent fields are blank and only
the user's words remain, so the guard learns to judge when the parser fails.

## Training the guard on Kaggle

`notebooks/sigil_guard_lora_kaggle.ipynb` (built by `scripts/build_notebook.py`): evaluates the untrained model,
trains a QLoRA adapter on Qwen2.5-3B-Instruct, evaluates again by intent mode, then runs the trained guard inside the
benchmark on the test split and the free-form split. Upload `sigil-bench-v0.4.zip` as a Kaggle Dataset, import the
notebook, set GPU T4 and Internet on, run all. The notebook ran end to end here on CPU with a tiny random model; the GPU
path and the real model have not run yet.

## Limits of this prototype

All tokens use 18 decimals; no gas, MEV or mempool; one trusted pool serves as the price reference; the smart account
is ERC-4337 in spirit (session keys, on-chain checks) without an EntryPoint or bundler; requests and attacks come from
templates written by the same author as the checkers, which flatters every deterministic layer.
