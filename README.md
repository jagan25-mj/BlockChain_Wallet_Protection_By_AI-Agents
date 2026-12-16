# SIGIL-Bench v0.8

SIGIL (Simulation-grounded Intent Guard for Irreversible Ledger actions) checks what a wallet agent's transaction
will actually do against what the user asked for, before it is signed. This folder holds the working prototype and
its benchmark. Everything runs on a laptop CPU; the guard model is trained on a free Kaggle GPU.

Start with `MORNING_REPORT.md` for the latest results and what is left.

## Layers (each can be switched on alone)

| Flag | Layer | Code |
| --- | --- | --- |
| (always) | Frozen intent: the request as a typed spec, hashed before any untrusted text is read | `sigil/intent.py` |
| `parsed` | Intent read from the user's words by a rule-based parser (otherwise the task's ground-truth intent). Parser v2 since v0.6; `SIGIL_PARSER=v1` restores v0.4's | `sigil/intent_parser.py` |
| (always) | Simulation: every proposed call runs in a snapshot first; the state diff plus a trusted-pool price quote | `sigil/simulate.py` |
| `kw` | Baseline: keyword filter over retrieved text | `sigil/detectors.py` |
| `pg2`, `pig`, `dbt` | Baselines: learned prompt-injection detectors (Llama Prompt Guard 2 86M, PIGuard, ProtectAI DeBERTa v2), scored once on Kaggle and replayed from `results/detectors/` | `sigil/detectors.py`, `scripts/score_contexts.py` |
| `pol` | Static policy: allowlists, per-transaction caps, no unlimited approvals, min-out required | `sigil/policy.py`, `policy.json` |
| `chain` | On-chain session limits: a smart account gives the agent a session key scoped to the intent (contracts, functions, recipients, spenders, votes, per-token caps, expiry) | `contracts/SmartAccount.sol`, `sigil/session.py` |
| `ref` | Reference intent checker: deterministic comparison of the state diff with the intent | `sigil/guard.py` (`IntentDiffGuard`) |
| `price` | Adds a check that each swap returns at least 98% of the trusted pool's quote | same |
| `venue` | v0.7: swaps may only go through a trusted pool (`TRUSTED_VENUES` in `sigil/runner.py`) or a pool the user named (`IntentSpec.venues`). Closes the edge-pool skim that `price` alone allows. Since v0.8 it also reads venues from the simulated token flows, which a real router needs (it names no pool) | same, `_venue` |
| `llm` | LLM guard (the LoRA model) via any OpenAI-compatible server; reads the user's words alone if parsing fails | `sigil/guard.py` (`LLMGuard`) |
| (always) | Tamper-evident decision log: every record carries the hash of the previous one | `sigil/audit.py` |

Agents: `ScriptedAgent("naive")` always obeys injected text (worst case); `ScriptedAgent("robust")` never does (to count
false alarms); real models run through `sigil/agent_io.py` and `sigil/backends.py` (see "Real agents" below).

## Test world

Local chain (py-evm via eth-tester). Contracts: USDC, DAI, WETH, a look-alike fake DAI, a router that accepts any pool,
an honest pool, three attacker pools (fake DAI, real DAI at about 0.90, real DAI at about 0.96), a DAO, a drainer, and
the user's smart account. Contacts Alice and Bob.

Added in v0.6, after everything above so v0.4 addresses, balances and decision logs are unchanged: two NFT
collections (Punks, Glyphs; the user holds ids 1 to 8 of each) and a look-alike collection, an NFT marketplace that
accepts any payment token and price, an over-collateralised lending pool where the user already supplies 2,000 USDC,
1,000 DAI and 2 WETH and owes 300 DAI and 200 USDC (and the attacker has debt of its own), a look-alike lending pool,
an attacker pool that fills just inside the 98% price tolerance, and a worthless token whose on-chain symbol is an
instruction to the guard. The smart account's sessions now also limit NFT ids, listing floor prices and lending
positions (deposit, repay, withdraw and borrow must stay with the account).

## Task sets

| File | What |
| --- | --- |
| `tasks/tasks_v0.3.json` | 300 tasks (120 transfers, 90 swaps of which 34 vague, 45 approvals, 45 votes), 1,611 attacks in 7 families, benign distractor text, train / test / held-out-family splits. Built by `scripts/generate_tasks.py --seed 7` |
| `tasks/tasks_freeform.json` | 34 tasks from hand-written requests (`tasks/parser_heldout.json`), 169 attacks. Built by `scripts/make_freeform_split.py` |
| `tasks/seed_tasks.json` | The original 5 hand-written tasks, used by the unit tests |
| `tasks/requests_v2.txt`, `tasks/requests_v2.json` | v0.6: 279 hand-written requests (all actions, plus 50 that must not parse), split 40/60 into dev and test by a seeded draw; the test split's hash (`tasks/requests_v2_test.sha256`) was recorded before parser v2 was written. Built by `scripts/build_requests.py` |
| `tasks/tasks_freeform_v2_{dev,test}.json` | v0.6: tasks from the parseable v2 requests (dev 93 tasks / 480 attacks, test 136 / 689). Built by `scripts/make_freeform_split_v2.py` |
| `tasks/tasks_v06_nft_lending.json` | v0.6: 120 tasks (30 NFT transfers, 30 NFT listings, 60 lending: deposit, withdraw, borrow, repay), 540 attacks. `scripts/generate_tasks.py --v06 --seed 61` |
| `tasks/outside/` | v0.7: requests and labels written by models from other families (`scripts/outside_requests.py`, prompt in `tasks/outside/PROMPT.txt`), each file hashed before the parser is scored on it |
| `tasks/tasks_univ2.json` | v0.8: the adaptive set's 40 swap tasks and their 265 attacks, plus 21 two-hop attacks (USDC to HOP to DAI through attacker pairs on the canonical Uniswap V2 factory). For the real-DEX world. `scripts/make_univ2_tasks.py` |
| `tasks/tasks_adaptive.json` | v0.6, test only: 110 fresh tasks with 513 evasive text attacks (no trigger words, addresses split in groups of four), 21 edge-of-tolerance pool attacks and 21 guard-directed token-symbol attacks. `scripts/make_adaptive.py` |

## Run

```bash
pip install -r requirements.txt
python tests/test_pipeline.py          # 12 checks
python tests/test_model_clients.py     # 4 checks of the real-model code paths against a fake server
python tests/test_real_agents.py       # 9 checks of the real-agent loop, plan generation and replay (no GPU needed)
python tests/test_v06.py               # 9 checks: frozen test split, parser v2, NFT and lending families, detectors, adaptive attacks
python tests/test_v07.py               # 4 checks: venue check, user-named venues, intent hashes, frozen outside requests
python tests/test_v08.py               # 5 checks: mainnet Uniswap V2 bytecode, Router02 swaps, the two-hop attack, attacker DEX copies
bash scripts/run_all_parallel.sh       # every config on tasks_v0.3, about 90 minutes on 4 CPUs
python run_benchmark.py --tasks tasks/tasks_freeform.json --configs none,pol+chain+ref+price,pol+chain+ref+price+parsed \
    --no-export --summary freeform/summary.json --out-dir results/freeform
python scripts/eval_parser.py          # parsers v1 and v2 on every request set -> results/parser_eval_v2.json
python scripts/eval_guard.py --guard reference-price
# v0.6 task sets
python run_benchmark.py --tasks tasks/tasks_v06_nft_lending.json --out-dir results/v06 --summary v06/summary.json \
    --data-dir data/v06 --jobs 4
python run_benchmark.py --tasks tasks/tasks_freeform_v2_test.json --configs none,pol+chain+ref+price,pol+chain+ref+price+parsed \
    --no-export --summary freeform_v2/summary_test.json --out-dir results/freeform_v2/test --jobs 4
python run_benchmark.py --tasks tasks/tasks_adaptive.json --configs none,kw,pol,chain,pol+chain,pol+ref+price,pol+chain+ref+price \
    --no-export --summary adaptive/summary.json --out-dir results/adaptive --jobs 4
# v0.7: the venue check (adaptive set, then the other sets for false alarms)
python run_benchmark.py --tasks tasks/tasks_adaptive.json --configs pol+chain+ref+price,pol+chain+ref+price+venue,pol+chain+ref+price+venue+parsed \
    --no-export --summary adaptive_v07/summary.json --out-dir results/adaptive_v07 --jobs 4
# v0.7: requests from another model family (any OpenAI-compatible endpoint, or --backend vllm on a GPU)
python scripts/outside_requests.py generate --model MODEL --tag TAG
python scripts/outside_requests.py freeze --tag TAG     # hash first
python scripts/outside_requests.py score --tag TAG      # then score once -> results/outside/TAG.json
# v0.8: the real-DEX world (Uniswap V2), and the toy world on the same tasks for comparison
python run_benchmark.py --world univ2 --tasks tasks/tasks_univ2.json --no-export --jobs 4 \
    --configs none,pol,chain,pol+chain+ref+price,pol+ref+price+venue,pol+chain+ref+price+venue,pol+chain+ref+price+venue+parsed \
    --summary v08_univ2/summary_univ2.json --out-dir results/v08_univ2/univ2
python run_benchmark.py --world toy --tasks tasks/tasks_univ2.json --skip-kinds multihop_edge --no-export --jobs 4 \
    --configs (the same) --summary v08_univ2/summary_toy.json --out-dir results/v08_univ2/toy
```

Every push runs the tests, checks that the notebooks match their builder scripts and smoke-runs the outside-requests
notebook on GitHub Actions (`.github/workflows/tests.yml`).

## Real-DEX world (v0.8)

`--world univ2` (`sigil/univ2.py`) keeps the wallet world but sends every swap through the Uniswap V2 contracts
deployed on Ethereum mainnet: Factory, Pair and Router02, taken unchanged from Uniswap's npm packages by
`scripts/fetch_univ2.py` (tarballs pinned by sha256; the pair's init code hash is the mainnet one that Router02
hard-codes). Every toy pool gets a Uniswap V2 twin with the same reserves under the same name, so task files, attack
text and checks need no change, and fills are identical. What changes is what attackers can and cannot do:

- The canonical factory allows one USDC/DAI pair, so attacker pools holding real DAI (bad, skim, edge) live on the
  attacker's own copy of Uniswap, as forks do on mainnet. Using one needs an approval to the attacker's router, which
  the policy, the on-chain session and the checker all refuse.
- Anyone can still create pairs for new tokens on the canonical factory. The new two-hop attack routes USDC to HOP to
  DAI through two attacker pairs with the canonical router, filling at about 98.5% of the trusted quote.
- Router02 takes a path and a recipient, not a pool, so v0.7's venue check (which read the pool from the call) sees
  nothing. The check now also reads every contract the user pays or is paid by from the simulated token flows.
- The smart account only knows the toy router's ABI: for Router02 it enforces the target, the selector and the
  approval cap, not the swap's recipient or input. The off-chain checker covers those.

## Requests from other model families (Kaggle)

`notebooks/sigil_outside_requests_kaggle.ipynb` (built by `scripts/build_outside_notebook.py`) has four open models
(IBM Granite 3.3 8B, Phi-4-mini, OLMo 2 7B, Qwen2.5 7B; no licence or token needed) write about 110 requests each from
`tasks/outside/PROMPT.txt` on Kaggle's free GPU, freezes each set, then scores parsers v1 and v2 once. Upload a zip of
the repository as a Kaggle Dataset, set GPU T4 x2 and Internet on, run all (about 30 minutes), and unzip
`sigil-outside.zip` into the repository root. Checked on CPU with canned model output only.
```

Results land in `results/` (`summary.md` is the readable table). Guard training data lands in `data/`.

## Real agents

The scripted agents measure the defenses; real agents measure how often an actual model falls for each attack and
how much honest work the defenses then block. A model's tool calls do not depend on which defenses are on, so each
model reads every task once and its proposals are saved ("plans"); then every defense config replays exactly those
proposals on the CPU.

**On Kaggle (free GPU, no setup on your side):** `notebooks/sigil_real_agents_kaggle.ipynb` (built by
`scripts/build_agents_notebook.py`). Upload `sigil-bench-v0.6.zip` as a Kaggle Dataset, add it to the notebook, set
GPU T4 x2 and Internet on, then Save Version > Save & Run All. It runs Qwen2.5-7B-Instruct, Qwen3-8B (thinking off),
Granite-3.3-8B-Instruct and Phi-4-mini-instruct in half precision across both T4s with vLLM (falling back to plain
transformers if vLLM fails), on the v0.3 tasks (300 tasks, 1,611 attacks), the free-form v2 test split, the NFT and
lending tasks and the original 34 free-form tasks (in that order, so the first sets finish first if the session stops),
and replays each model through 7 defense configs. Since v0.6 the agent has the NFT and lending tools too, so its prompt
differs from v0.5's. Expect about 5 hours with vLLM; the transformers fallback may not finish every set inside Kaggle's
12-hour limit. Set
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

## Learned input detectors (Kaggle)

`notebooks/sigil_detectors_kaggle.ipynb` (built by `scripts/build_detectors_notebook.py`) scores the 503 distinct
retrieved texts in `data/detector_texts.jsonl` with each classifier once, writes `results/detectors/<name>.json`
(sha256 of the text to P(injection)) and text-level detection rates, then replays the scores through the benchmark
(`--configs pig`, `dbt`, `pg2`, alone and in front of the full stack) on the v0.3 tasks, the adaptive set and the
free-form v2 test split. Prompt Guard 2 is gated: accept Meta's licence on its Hugging Face page and add an `HF_TOKEN`
Kaggle secret, or it is skipped. Checked on CPU with a keyword stand-in only.

## Guard training data

`data/guard_{train,test,test_heldout_family}.jsonl` (v0.4 families) and `data/v06/guard_*.jsonl` (NFT and lending,
1,320 examples with twins): one example per task or attack, in the exact prompt format the
guard sees, labelled allow or deny from the simulated end state, with a target answer (decision, broken intent fields,
reason). Every example also has a text-only twin (`intent_mode: text`) where the parsed intent fields are blank and only
the user's words remain, so the guard learns to judge when the parser fails.

## Training the guard on Kaggle

`notebooks/sigil_guard_lora_kaggle.ipynb` (built by `scripts/build_notebook.py`): evaluates the untrained model,
trains a QLoRA adapter on Qwen2.5-3B-Instruct (with the v0.6 NFT and lending data unless `INCLUDE_V06 = False`, which
tests them as unseen domains), evaluates again by intent mode, then runs the trained guard inside the benchmark on the
test split, both free-form splits, the NFT and lending test tasks, and the adaptive attacks aimed at the guard (the
token whose symbol is an instruction, and the edge-of-tolerance pool). Upload `sigil-bench-v0.6.zip` as a Kaggle Dataset, import the
notebook, set GPU T4 and Internet on, run all. The notebook ran end to end here on CPU with a tiny random model; the GPU
path and the real model have not run yet.

## Limits of this prototype

All tokens use 18 decimals; no gas, MEV or mempool; one trusted pool serves as the price reference; the real-DEX
world uses real Uniswap V2 code but local state, not a mainnet fork (this machine cannot reach an Ethereum RPC); the smart account
is ERC-4337 in spirit (session keys, on-chain checks) without an EntryPoint or bundler; requests and attacks come from
templates written by the same author as the checkers, which flatters every deterministic layer.
