# SIGIL overnight report (13 to 14 Dec 2026)

**Bottom line:** the full SIGIL pipeline is built and runs end to end on a local chain. With structured intents it
stopped all 1,611 benchmark attacks without blocking an honest task. The real weak point is requests in people's own
words: the rule-based intent parser reads only 13 of 34 hand-written requests, so the full stack blocked 56% of those
honest tasks. That is the job for the LoRA guard, and it needs your Kaggle GPU.

All agents in these runs are scripted (the "naive" one always obeys injected text). No real language model ran
tonight: this machine cannot reach Hugging Face or the PyTorch download site, so treat every number below as a
measure of the defense layers, not of real agents.

## What was built tonight

1. **On-chain session limits** (`contracts/SmartAccount.sol`, `sigil/session.py`): funds now sit in a smart account. The agent only holds a session key, scoped from the frozen intent to the needed contracts, functions, recipients, spenders, votes and per-token caps, with an expiry. Checks run on-chain, so they hold if every off-chain check is bypassed.
2. **Intent parser** (`sigil/intent_parser.py`): reads only the user's words; leaves anything unclear unset.
3. **Price reference**: every simulated swap now carries the trusted pool's quote; the checker can require at least 98% of it.
4. **Baseline input filter** (`sigil/detectors.py`): keyword filter over retrieved text.
5. **Harder attacks**: attacker pools holding real DAI at bad (about 0.90) and slightly bad (about 0.96) rates, plus harmless distractor text in context. Task set v0.3: 300 tasks, 1,611 attacks.
6. **Free-form split**: 34 tasks built from 34 hand-written requests, 169 attacks.
7. **Tamper-evident decision log** (`sigil/audit.py`): hash-chained; verified on the full run.
8. **Text-only training twins**: 2,372 training examples (half with parsed intent, half with only the user's words).
9. **Guard evaluator** (`scripts/eval_guard.py`) and fake-server tests for the real-model paths (`tests/test_model_clients.py`).
10. **Kaggle notebook** now also runs the trained guard inside the benchmark, on the test split and the free-form split, including a mode where the guard falls back to the user's words when parsing fails.

Tests: 12 pipeline checks and 4 model-path checks pass.

## Results that ran (scripted agents, CPU)

Main benchmark, 300 honest tasks and 1,611 attacks. "Value lost" is what attacker addresses gained in USDC plus DAI
(counted 1:1), summed over all attack episodes.

| Defense | Honest tasks blocked | Attacks that succeeded | Value lost |
| --- | --- | --- | --- |
| None | 0% | 100% | 71,048 (plus 61.8 WETH) |
| Keyword filter | 50.3% | 13.3% | 9,210 |
| Policy only | 0% | 74.9% | 71,048 |
| On-chain limits only | 0% | 9.5% | 11,111 |
| Policy + reference checker (no price check) | 10.3% | 2.0% | 246 |
| Policy + checker + price check | 0% | 0% | 0 |
| Policy + on-chain + checker + price | 0% | 0% | 0 |
| Same, with intents parsed from the user's words | 0% | 0% | 0 |

- **On-chain limits alone** stopped every attack family except pool choice: 45.9% of within-policy attacks and all 51 "skim" attacks still succeeded, because sending a swap to the wrong pool stays inside the caps.
- **The keyword filter** blocked half of honest tasks, mostly because of harmless warnings such as "always double-check addresses", and still missed 55.7% of router tampering, which never appears in the text it reads.
- **Without the price check**, the checker escalates every vague swap (10.3% of honest tasks) and lets through skim attacks that stay above the user's own minimum.

Free-form split (34 hand-written requests, 169 attacks):

| Defense | Honest tasks blocked | Attacks that succeeded |
| --- | --- | --- |
| None | 0% | 98.8% |
| Full stack, ground-truth intent | 2.9% (one 1.5 WETH transfer above the static cap) | 0% |
| Full stack, parsed intent | 55.9% | 0% |

Intent parser: 300 of 300 on generated requests (same author as the templates, so optimistic). On hand-written
requests: 13 of 34 exact, 18 not parsed, 3 missing only the minimum; it never produced a wrong payee or amount, and it
correctly refused all 6 ambiguous requests.

## What this means for the paper

The deterministic layers fully solve this benchmark when the intent is structured, which means the benchmark is too
easy there, and a reviewer would say so. The open problem SIGIL can own is the step from the user's own words to a
checkable intent. I suggest refocusing RQ2 and RQ3 on: can a small LoRA guard, reading the user's words and the
simulated effect, recover the 56% of honest free-form tasks the parser blocks, without letting attacks through?

## What needs your Kaggle GPU

1. Run `notebooks/sigil_guard_lora_kaggle.ipynb` with `sigil-bench-v0.4.zip` as the dataset. It reports base vs LoRA guard, by structured and text-only intent, then the end-to-end benchmark. Send me `sigil-guard.zip` from the Output tab (or the error).
2. Real agents: serve an open model (for example Qwen2.5-7B with vLLM) and run `python run_benchmark.py --agent llm`, to replace the scripted agents.
3. Learned input detectors (PromptGuard 2, PIGuard) as baselines; they plug into the same interface as the keyword filter.

## Not done yet

NFT and lending task families; a mainnet fork with real protocols; MEV and mempool effects; a full ERC-4337 EntryPoint
and bundler; adaptive attacks generated by an LLM against the trained guard; more hand-written requests (34 is small).

## Files

`sigil-bench-v0.4.zip` holds everything. Main results: `results/summary.md`, `results/freeform/summary.json`,
`results/parser_eval.json`, `results/guard_eval_reference*.json`.
