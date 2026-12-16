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
   21 two-hop attacks are refused by that part alone. On the toy world the decision logs of the v0.7 runs reproduce
   byte for byte with the new check (adaptive set checked; v0.3, NFT and lending, free-form v2: see below).
4. **On-chain session limits are ABI-specific.** The smart account knows the toy router's swap layout; for Router02 it
   can enforce target, function and approval cap but not the swap's recipient or input amount. Worth a sentence in the
   paper: on-chain limits need a decoder per protocol, simulation does not.

For the paper: the venue argument is stronger stated on flows (who the user pays) than on calls, and a trusted list
has to name pairs, not routers or factories. Still not done: a mainnet fork with real state (this machine cannot
reach an Ethereum RPC; the code needs no change beyond the world builder), MEV, gas, and an EntryPoint.

## v0.8: other housekeeping

- **CI:** `.github/workflows/tests.yml` runs every test file, checks that the four notebooks match their builder
  scripts and smoke-runs the new outside-requests notebook on each push. It passes on the v0.8 branch.
- **Outside-model requests without an API key or a card:** `notebooks/sigil_outside_requests_kaggle.ipynb` has four
  open models from other families (Granite 3.3 8B, Phi-4-mini, OLMo 2 7B, Qwen2.5 7B) write and label requests on
  Kaggle's free GPU, freezes them and scores both parsers once. Checked on CPU with canned output only.
- `run_benchmark.py --world univ2` and `--skip-kinds`; `tests/test_v08.py` (5 checks; 43 in all, all passing).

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

## v0.7: requests from other model families (ready, not run yet)

`scripts/outside_requests.py` asks a model from another family to write about 110 requests with labels, from
`tasks/outside/PROMPT.txt`, which describes the wallet world and label format but shows no earlier request and
nothing of the parser. The requests are hashed before the parser sees them, then parsers v1 and v2 are scored once.
It has not run yet: it needs an API key or a GPU (see the script's header).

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
