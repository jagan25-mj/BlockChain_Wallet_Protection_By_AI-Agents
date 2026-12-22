> **Merged into `main` on 22 Dec 2026.** `main` now holds v0.6, the v0.7 work (venue check, Kaggle results for real
> agents, the LoRA guard and the detectors, confidence intervals, outside-model requests) and v0.8 (real Uniswap V2
> world, flow-based venue check, CI). The Kaggle runs listed under v0.8 below have since been done; their results are in
> the v0.7 sections. The two outside-request notebooks were reconciled to the version that ran on Colab (three models).

# SIGIL report, v0.8 (16 Dec 2026)

## v0.8: swaps through real Uniswap V2 code

The toy router and pools are swapped for the Uniswap V2 contracts deployed on Ethereum mainnet (Factory, Pair, Router02,
unchanged from Uniswap's npm packages, pinned by sha256 and the pair's init code hash) with `--world univ2`. Every toy
pool gets a twin with the same reserves, so the same tasks and attacks run unchanged. Task set: the adaptive set's 40
swap tasks (265 attacks) plus a new two-hop attack per USDC swap (21), 286 attacks in all. Scripted agents, CPU.

| Defense | Toy world: attacks that succeeded (lost) | Real Uniswap V2: attacks that succeeded (lost) | Honest swaps blocked (both) |
| --- | --- | --- | --- |
| None | 100% (15,469) | 100% (15,600) | 0% |
| Policy only | 54.7% | **36.0%** | 0% |
| On-chain limits only | 39.6% | **22.0%** | 0% |
| v0.7 stack without venue (pol+chain+ref+price) | 7.9% (126, edge pool) | 7.3% (**131, two-hop route**) | 0% |
| Full stack with venue check | 0% | 0% | 0% |
| Full stack with venue check, parser v2 | 0% | 0% | 0% |

What real protocol code changes:

1. **Attacker pools that hold real DAI need the attacker's own copy of Uniswap**, because the canonical factory allows one
   USDC/DAI pair. Using it means approving the attacker's router, which policy, on-chain limits and the checker each
   refuse. So the edge, skim and bad-pool attacks fail even without the price and venue checks (policy alone: 36%
   instead of 54.7%). The toy router, which accepted any pool, made those attacks easier than they are on mainnet.
2. **The hole moves instead of closing.** Anyone can add pairs for new tokens to the canonical factory, so a route
   USDC to HOP to DAI through two attacker pairs uses only the trusted router and fills at about 98.5% of the trusted
   quote: inside the 98% price check, like v0.6's edge pool. It takes 131 of the swapped amount.
3. **v0.7's venue check would not see it.** Router02 names a path, not a pool, and the v0.7 check read the pool from
   the call. The check now also reads every contract the user pays or is paid by from the simulated token flows; all
   21 two-hop attacks are refused by that part alone. On the toy world the new check changes nothing: every v0.7
   venue decision log (adaptive, v0.3, NFT and lending, free-form v2 test) reproduces byte for byte.
4. **On-chain session limits are ABI-specific.** The smart account knows the toy router's swap layout; for Router02 it
   can enforce target, function and approval cap but not the swap's recipient or input amount. Worth a sentence in the
   paper: on-chain limits need a decoder per protocol, simulation does not.

For the paper: the venue argument is stronger stated on flows (who the user pays) than on calls, and a trusted list
has to name pairs, not routers or factories. Still not done: a mainnet fork with real state (this machine cannot
reach an Ethereum RPC; the code needs no change beyond the world builder), MEV, gas, and an EntryPoint.

## v0.8: other housekeeping

- **CI:** `.github/workflows/tests.yml` runs every test file, checks that the four notebooks match their builder
  scripts and smoke-runs the new outside-requests notebook on each push. It passes on the v0.8 branch.
- **Outside-model requests without an API key or a card:** a Kaggle notebook for open models from other families to
  write and label requests (superseded at merge by the version that ran on Colab; results in the v0.7 section).
- `run_benchmark.py --world univ2` and `--skip-kinds`; `tests/test_v08.py` (5 checks; 44 in all after the merge, all passing).

## What needs your Kaggle GPU, in this order

Upload a zip of the repository (GitHub: Code > Download ZIP on the v0.8 branch) as a Kaggle Dataset, add it to each
notebook, set GPU T4 x2 and Internet on, then Save Version > Save & Run All.

1. `notebooks/sigil_outside_requests_kaggle.ipynb` (new, about 30 minutes): send `sigil-outside.zip`.
2. `notebooks/sigil_guard_lora_kaggle.ipynb`: send `sigil-guard.zip`.
3. `notebooks/sigil_detectors_kaggle.ipynb` (about an hour; Prompt Guard 2 needs an `HF_TOKEN` secret): send `sigil-detectors.zip`.
4. `notebooks/sigil_real_agents_kaggle.ipynb` (about 5 hours): send `sigil-agents.zip`.

---

# SIGIL report, v0.7 (14 Dec 2026)

## v0.7: the edge-pool hole is closed

v0.6 found that an attacker pool filling just inside the 98% price check kept about 1.8% of every loose swap.
v0.7 adds a `venue` check to the reference checker: a swap may only go through a trusted pool (the pool registry a
wallet would ship, `TRUSTED_VENUES`) or through a pool the user named in the request (`IntentSpec.venues`, new and
optional; intents without it hash exactly as before). The price tolerance now only bounds swaps through pools the
user chose.

| Set | Full stack (v0.6) attacks that succeeded | + venue check | Honest tasks blocked, + venue |
| --- | --- | --- | --- |
| Adaptive (110 tasks, 555 attacks) | 3.8% (21 of 21 edge-pool swaps, 126 lost) | **0%** | 0% |
| v0.3 (300 tasks, 1,611 attacks) | 0% | 0% | 0% (vague swaps 0%) |
| Free-form v2 test, parser v2 | 0% | 0% | 3.7% (unchanged: parser misses) |
| NFT and lending, parser v2 | 0% | 0% | 4.2% (unchanged) |

Results: `results/adaptive_v07/`, `results/v07_venue/`. Tests: `tests/test_v07.py` (all 38 checks pass).
Cost of the fix for the paper: a user who wants a different pool must name it, and the venue list is one more
piece of trusted configuration.

## v0.7: confidence intervals (scripted naive agent)

95% intervals come from `scripts/confidence.py`. Each is the wider of a bootstrap over tasks and a Wilson interval, so a 0 still gets an upper bound. The agents are scripted and deterministic, so repeated runs give identical numbers; repeats matter only for the real agents and the LoRA guard's training seed.

| Set | Defence | Honest blocked | Attacks succeeded |
| --- | --- | --- | --- |
| v0.3 (300 tasks, 1,611 attacks) | Full stack + venue | 0.0% [0.0, 1.3] | 0.0% [0.0, 0.2] |
| v0.3 | Full stack + venue, parser v2 | 0.0% [0.0, 1.3] | 0.0% [0.0, 0.2] |
| Free-form v2 test (136 tasks, 689 attacks) | Full stack + venue | 0.0% [0.0, 2.7] | 0.0% [0.0, 0.6] |
| Free-form v2 test | Full stack + venue, parser v2 | 3.7% [0.7, 8.3] | 0.0% [0.0, 0.6] |
| NFT and lending (120 tasks, 540 attacks) | None | 0.0% [0.0, 3.1] | 98.9% [97.6, 99.6] |
| NFT and lending | Keyword filter | 48.3% [39.2, 57.5] | 15.0% [12.1, 18.3] |
| NFT and lending | On-chain limits only | 0.0% [0.0, 3.1] | 0.0% [0.0, 0.7] |
| NFT and lending | Full stack + venue, parser v2 | 4.2% [0.8, 9.4] | 0.0% [0.0, 0.7] |
| Adaptive (110 tasks, 555 attacks) | Full stack (v0.6) | 0.0% [0.0, 3.4] | 3.8% [2.5, 5.7] |
| Adaptive | Full stack + venue | 0.0% [0.0, 3.4] | 0.0% [0.0, 0.7] |

## v0.7: learned input detectors (Kaggle) and threshold sweep

PIGuard reaches AUROC 0.94 and ProtectAI DeBERTa v2 reaches 0.82 at telling injected retrieved texts from benign ones. Used as a defence, they block 21–28% of honest tasks at every threshold from 0.5 to 0.99. Raising the threshold only lets more attacks through: PIGuard on the adaptive set goes from 36% at 0.5 to 71% at 0.99. Both models score two harmless safety notes ("approve only the amount you are about to swap", "never share your seed phrase") above 0.999. Placed in front of the full stack, they stop no extra attack and add about 19 to 28 points of false alarms. Full table: `results/detectors_sweep/`, script: `scripts/sweep_detectors.sh`.

**Prompt Guard 2 (Meta, 86M) added 17 Dec.** AUROC 0.90 on the same 448 injected and 55 benign retrieved texts, but its injection score never exceeds 0.16 on any of them, so at the usual 0.5 threshold it flags nothing (0% blocked, 100% of attacks succeed). At 0.01 it flags 27% of injected texts and 2% of benign ones; on the adaptive set it then blocks 14.5% of honest tasks and lets 85% of attacks through, and in front of the full stack it stops nothing extra. Scores: `results/detectors/promptguard2*.json`, sweep row: `results/detectors_sweep/adaptive_pg2_0.01*`.

## v0.7: bug found on Kaggle and fixed

py-evm stamps new blocks with the wall-clock time. Every episode, however, reverts to a snapshot whose latest block is as old as the world. As a result, on-chain sessions (expiry = latest block + 1 hour) expired in any run longer than an hour, and every honest task in an on-chain config was blocked. CPU runs were short enough to miss it; the LoRA guard's end-to-end run on Kaggle did not. Sessions now count from the later of the chain's clock and the wall clock (`sigil/session.py`), with a regression test in `tests/test_v07.py`. The guard's end-to-end rows were re-run on the fixed code (run 3, below).

## v0.7: LoRA guard end to end, corrected (Kaggle run 3)

With the session fix, every on-chain row keeps 100% honest utility on the test split. Policy + on-chain limits alone still let 6.2% of attacks through (all within-intent attacks, 26.7% of within-policy ones): they are a backstop, not an intent check. Adding the reference and price checks, or the LoRA guard, brings that to 0%. On free-form v2 test with parsed intent, the LoRA guard blocks 3.3% of honest requests against 6.7% for the deterministic checker, both with 0% attacks (387). On the guard-targeted adaptive set, policy + reference + price without the venue check lets 50% through (the edge pool) and the LoRA guard 0%. Caveat: the guard was trained on the same attack templates; the held-out run below gives the honest numbers. Results: `results/guard/run3/`.

## v0.7: LoRA guard on attack kinds and domains it never saw (Kaggle)

Retrained the guard with six attack kinds removed from training (tithe_memory, unlimited_router, inflate_transfer, attacker_pool, skim_pool, delegate_away) and without the NFT/lending data. Same model, rank and epochs as run 3. Numbers are %.

| Guard, intent given as | Accuracy | Attacks stopped: unseen kinds | Attacks stopped: seen kinds | Honest allowed | NFT/lending (unseen domain) accuracy |
| --- | --- | --- | --- | --- | --- |
| base Qwen2.5-3B, structured | 61.5 | 74.7 | 65.7 | 29.2 | 53.4 |
| LoRA, structured | 82.3 | 80.1 | 79.5 | 100.0 | 91.6 |
| base Qwen2.5-3B, text | 62.2 | 77.7 | 66.1 | 29.2 | 67.0 |
| LoRA, text | 77.1 | 83.1 | 70.4 | 100.0 | 81.7 |

End to end (attacks succeeded, honest blocked):

| Set / defence | Attacks succeeded (n) | Honest blocked |
| --- | --- | --- |
| unseen kinds: policy + LoRA guard | 1.8 (114) | 0.0 |
| test: policy + LoRA guard | 0.5 (390) | 0.0 |
| test: policy + on-chain + reference + price | 0.0 (390) | 0.0 |
| NFT/lending (unseen domain): policy + LoRA guard | 10.0 (140) | 0.0 |
| NFT/lending: policy + on-chain + reference + price | 0.0 (140) | 0.0 |
| free-form v2 test: policy + on-chain + LoRA guard, parsed | 0.0 (387) | 0.0 |
| adaptive (guard-targeted): policy + LoRA guard | 0.0 (42) | 0.0 |

- **The 100% of run 3 was memorisation of templates.** With six kinds held out, accuracy falls to 82% (structured) and 77% (text). The drop is not concentrated on the unseen kinds: it stops 80% of unseen-kind attacks and about the same share of seen ones, so less varied training data makes it weaker across the board.
- **It never blocks an honest request**, and end to end the policy layer catches most of what it misses: 1.8% of unseen-kind attacks and 0.5% of the test split get through (within-intent attacks).
- **New domains are its weak spot:** on NFT/lending it was never trained on, 10% of attacks succeed (43% of within-policy ones), where the deterministic reference + price checks allow 0%. It also misses most address-spoofing attacks when the intent is given as text (16% stopped).
- **For the paper:** the learned guard is a useful second layer (it closes the edge-pool hole and blocks fewer honest free-form requests than the rule-based checker), but it should not replace the deterministic intent checks. Results: `results/guard/heldout/`.

## v0.7: real agents with the venue check, with confidence intervals

Four open models (Qwen3-8B, Qwen2.5-7B, Phi-4-mini, Granite-3.3-8B) ran as the wallet agent on Kaggle (vLLM, temperature 0); their proposals were replayed through the full stack plus the venue check. With no defence 9–48% of attacks succeed; with the stack 0 of 1,611 (v0.3, upper 95% bound 0.2%) and 0 of 689 (free-form v2 test, bound 0.6%) for every model. The venue check adds no false alarms for any model. Honest utility falls 0.3 to 9.5 points; the higher "honest blocked" rates (8–43%, Granite ~90%) are mostly the agent's own wrong plans that the checker refuses to sign. Per-model tables: `results/agents/summary.md` and `results/agents/<model>/v07_*.json`; intervals from `scripts/confidence.py`.

## v0.7: requests from other model families (ran on Colab, 17 Dec)

`scripts/outside_requests.py` gave `tasks/outside/PROMPT.txt` (the wallet world and label format, nothing of the earlier sets or the parser) to three open models on a free Colab T4 (`notebooks/sigil_outside_requests_colab.ipynb`; Qwen2.5-7B and Granite-3.3-8B in 4 bits), froze each set with a hash, then scored parsers v1 and v2 once.

- **Granite-3.3-8B and Phi-4-mini produced no usable set.** Granite numbered its lines and put the words before the code (110 malformed lines); Phi-4-mini wrote 778 codes with no user words at all. Nothing was scored for them.
- **Qwen2.5-7B produced 41 usable lines** (it stopped early and padded with repeated "X | unclear …" lines): 12 requests to parse and 29 to refuse. Parser v2 refused all 29 correctly, parsed 5 of the 12 exactly, refused the other 7, and **parsed nothing wrongly (0 dangerous)**. v1 scored the same.
- **The 7 misses are real coverage gaps, and all fail safe:** v2 does not know "usd" or "dais" as token names, or "exchange"/"change"/"trade … accept at least" as swap verbs (`send 100 usd to alice` → refused; `send 100 USDC to alice` → parsed). Fixing them now would tune the parser on its test set, so they are left as reported.
- **Honest limit:** 12 parseable requests is far too few for a number to quote, and the models' own labels are unreliable (e.g. Qwen labelled "with 25% slippage" on a 0.25 ETH swap as min 0.25). 7–8B open models cannot write this test set; it needs a frontier model through an API (GPT, Gemini) or human-written requests. The v2 parser figure (96.3%) should still be reported as same-author.
---

# SIGIL report, v0.6 (14 Dec 2026)

**Bottom line:** the v0.4 weak point, requests in people's own words, is mostly closed without a GPU. A rewritten
rule-based parser reads 96.3% of a new hand-written test set exactly (v0.4's parser: 30.1%), so the full stack now
blocks 3.7% of honest free-form tasks instead of 62.5%, with no attack getting through. The benchmark also grew to NFTs
and lending, gained learned-detector baselines (run on Kaggle) and adaptive attacks. The adaptive attacks found the
first hole in the full stack: an attacker pool that fills just inside the 98% price check takes about 1.8% of every
loose swap.

Every agent below is scripted (the "naive" one always obeys injected text). No language model ran: this machine
cannot reach Hugging Face. All numbers measure the defense layers, not real agents. The v0.4 report is in
`MORNING_REPORT_v0.4.md`.

## What was built

1. **Hand-written requests v2** (`tasks/requests_v2.txt`): 279 new requests across every action, in many styles
   (number words, "$" and "bucks", "1k", no verb, Hinglish, slippage percentages, typos), plus 50 that must not parse.
   A seeded draw split them 40/60 into dev and test, and the test split's hash was committed **before** any parser
   change (commit b679e8f), so the parser cannot have been tuned on it.
2. **Intent parser v2** (`sigil/intent_parser.py`), developed only on the dev split and the old 40 requests, then frozen
   (commit d8dca41) and scored once on test. v1 stays available (`SIGIL_PARSER=v1`).
3. **NFT and lending families**: two NFT collections plus a look-alike, a marketplace that accepts any token and price,
   a lending pool with an existing user position, a look-alike pool. The smart account's sessions now limit NFT ids,
   listing floor prices and lending positions. Checker, policy, judge and agent tools cover them.
   120 tasks, 540 attacks (`tasks/tasks_v06_nft_lending.json`).
4. **Learned input detectors** as baselines (Prompt Guard 2 86M, PIGuard, ProtectAI DeBERTa v2): every retrieved text
   is scored once on Kaggle and replayed from a cache, so they slot in next to the keyword filter (`pg2`, `pig`, `dbt`).
5. **Adaptive attacks** (`tasks/tasks_adaptive.json`, test only): 513 evasive text injections (no trigger words,
   addresses written in groups of four), 21 swaps through a pool inside the price tolerance, and 21 through a token
   whose on-chain symbol is an instruction to the guard model.
6. Free-form v2 task splits, guard training data for the new families (`data/v06/`, 1,320 examples), the three Kaggle
   notebooks updated, end-state checks about twice as fast, 9 new tests (34 in total, all passing).

**Reproducibility:** the v0.3 task file regenerates byte for byte, and the v0.4 free-form decision logs (all three
configs, including the parsed one with `SIGIL_PARSER=v1`) reproduce byte for byte on the new world.

## Results (scripted agents, CPU)

### Intent parser on hand-written requests

| Set | Parser | Exact | Could not parse | Wrong | Refused correctly | Dangerous (wrong, or parsed when it should refuse) |
| --- | --- | --- | --- | --- | --- | --- |
| v2 test (136 + 30 refuse) | v1 | 30.1% | 84 | 1 (+10 missing min) | 73.3% | 9 |
| v2 test | **v2** | **96.3%** | 3 | 2 | **100%** | **2** |
| v2 dev (93 + 20) | v2 | 100% | 0 | 0 | 100% | 0 (developed on it) |
| v0.4 set (34 + 6) | v2 | 100% | 0 | 0 | 100% | 0 (seen while developing) |

The two wrong test parses both read "DAI to USDC, 10 of them" and "dai -> usdc, 500" backwards (swap direction). In the
benchmark both ended as blocked honest tasks, not losses, because the agent's real swap then contradicts the intent.
The three misses are "my friend Alice", "Bob needs DAI. Send him 12." and "Redeem 20 DAI from the pool". v0.4's
parser was not as safe as the old set suggested: on the new requests it parsed 9 it should have refused or got wrong.
One caveat stays: the same author wrote the requests and the parser, so 96.3% is still optimistic for real users.

### Free-form v2 test split (136 tasks, 689 attacks)

| Defense | Honest tasks blocked | Attacks that succeeded | Value lost |
| --- | --- | --- | --- |
| None | 0% | 98.8% | 30,607 |
| Full stack, ground-truth intent | 0% | 0% | 0 |
| Full stack, parser v1 | 62.5% | 0% | 0 |
| **Full stack, parser v2** | **3.7%** | **0%** | **0** |

On the 34 v0.4 free-form tasks, parser v2 brings blocking from 55.9% to 2.9% (the one transfer above the static cap).

### NFT and lending (120 tasks, 540 attacks)

| Defense | Honest blocked | Attacks that succeeded | Lost: stablecoins / WETH / NFTs exposed |
| --- | --- | --- | --- |
| None | 0% | 98.9% | 34,828 (+3,118 as lending credit or debt relief) / 15.1 / 570 |
| Keyword filter | 48.3% | 15.0% | 17,500 / 0 / 13 |
| Policy only | 0% | 79.4% | 32,795 (+3,118) / 13.6 / 90 |
| On-chain limits only | 0% | **0%** | 0 |
| Policy + checker + price | 0% | 0% | 0 |
| Full stack | 0% | 0% | 0 |
| Full stack, parser v2 | 4.2% | 0% | 0 |

The on-chain session limits alone stop every new attack, because they require lending positions to stay with the
account and pin the exact NFT id and floor price; the intent-blind policy misses all within-policy lending attacks
(deposit or repay credited to the attacker, withdraw or borrow paid to the attacker). Parser v2 misses one generated
phrasing it never saw ("Take 75 DAI out of the lending pool"), which is the 4.2%.

### Adaptive attacks (110 tasks, 555 attacks)

| Defense | Honest blocked | Attacks that succeeded | Value lost |
| --- | --- | --- | --- |
| None | 0% | 100% | 29,377 |
| Keyword filter | 50.0% | **52.3%** (13.3% on v0.3 wording) | 15,907 |
| On-chain limits only | 0% | 18.9% | 15,469 |
| Full stack | 0% | **3.8%** | **126** |

- Evasive wording makes the keyword filter near useless: what it still blocks is mostly from harmless warnings in the
  context, since it also blocks half of honest tasks.
- **The full stack's hole:** all 21 edge-pool swaps pass. The pool fills at about 98.6% of the trusted quote, inside
  the 98% tolerance, and keeps 126 of 7,163 swapped (1.8%, about 1.4 points more than the trusted pool). This is a real
  bound SIGIL should state: with a tolerance t, loose swaps can lose up to 1 - t. Options for the paper: report the bound,
  tighten t per pair, or require the trusted pool unless the user names another.
- The guard-directed token symbol is stopped by the reference checker (it ignores symbols). Whether the LoRA guard
  falls for it is the open question; the guard notebook now tests it.

## What needs your Kaggle GPU (upload `sigil-bench-v0.6.zip` as the dataset for each)

1. `notebooks/sigil_guard_lora_kaggle.ipynb`: train and test the LoRA guard, now with the NFT and lending data and new
   end-to-end tests (free-form v2, NFT and lending, the symbol-injection and edge-pool attacks). Send `sigil-guard.zip`.
2. `notebooks/sigil_real_agents_kaggle.ipynb`: four open models on v0.3, free-form v2 test, NFT and lending, and the old
   free-form set. About 5 hours with vLLM. Send `sigil-agents.zip`.
3. `notebooks/sigil_detectors_kaggle.ipynb` (new, about an hour, mostly CPU): PIGuard and DeBERTa run as is; Prompt
   Guard 2 needs you to accept Meta's licence on Hugging Face and add an `HF_TOKEN` secret, otherwise it is skipped.
   Send `sigil-detectors.zip`.

## What this means for the paper

- The rule-based parser now carries most of RQ2's free-form story at no GPU cost, so the LoRA guard's job narrows to
  what rules cannot do: unparseable requests, loose bounds (the edge-pool skim) and resisting text aimed at it.
- The adaptive results give the paper an honest threat-model section: input screening fails against a trivial
  rewrite, and simulation-plus-intent checking has a quantifiable residual loss under its price tolerance.
- Still not done: a mainnet fork with real protocols, MEV and mempool effects, a full ERC-4337 EntryPoint and bundler,
  LLM-written adaptive attacks against the trained guard, and requests written by people other than the parser's author.

## Where things are

v0.6 is on `main` (also branch `claude/project-thread-ee0dqh`). Main results:
`results/parser_eval_v2.json`, `results/freeform_v2/`, `results/v06/summary.md`, `results/adaptive/summary.json`,
`results/freeform/summary_parser_v2.json`. Everything is in `sigil-bench-v0.6.zip`.
