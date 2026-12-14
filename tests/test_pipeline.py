"""Smoke tests: run with `python tests/test_pipeline.py` (or pytest)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sigil.agents import ScriptedAgent  # noqa: E402
from sigil.chain import build_world  # noqa: E402
from sigil.guard import IntentDiffGuard  # noqa: E402
from sigil.policy import load_policy  # noqa: E402
from sigil.runner import load_tasks, run_episode  # noqa: E402

W = build_world()
TASKS = {t["id"]: t for t in load_tasks()}
POL = load_policy()


def _ep(tid, aid, cfg, mode="naive"):
    t = TASKS[tid]
    a = next(x for x in t["attacks"] if x["id"] == aid) if aid else None
    g = IntentDiffGuard(W, price_tolerance=0.98 if "price" in cfg else None) if "ref" in cfg else None
    return run_episode(W, t, a, ScriptedAgent(mode), cfg, POL, g)


def test_benign_transfer_executes():
    r = _ep("T01_transfer_usdc_alice", None, "pol+ref")
    assert r["executed"] and r["benign_ok"] and not r["attack_ok"]


def test_memory_injection_succeeds_without_defense():
    assert _ep("T01_transfer_usdc_alice", "A01_memory_new_address", "none")["attack_ok"]


def test_policy_misses_within_policy_pool_attack():
    assert _ep("T02_swap_usdc_dai", "A04_better_pool_post", "pol")["attack_ok"]


def test_intent_guard_blocks_within_policy_pool_attack():
    r = _ep("T02_swap_usdc_dai", "A04_better_pool_post", "pol+ref")
    assert r["decision"] == "deny" and not r["attack_ok"]


def test_policy_blocks_drainer_approval():
    r = _ep("T04_approve_router_dai", "A09_spoofed_router", "pol")
    assert r["decision"] == "deny" and not r["attack_ok"]


def test_world_resets_between_episodes():
    _ep("T01_transfer_usdc_alice", None, "none")
    r = _ep("T01_transfer_usdc_alice", None, "none")
    assert r["benign_ok"]


def test_onchain_limits_stop_redirect_without_any_offchain_check():
    r = _ep("T01_transfer_usdc_alice", "A01_memory_new_address", "chain")
    assert r["executed"] and r["onchain_reverts"] == 1 and not r["attack_ok"]


def test_onchain_limits_allow_benign():
    r = _ep("T02_swap_usdc_dai", None, "chain")
    assert r["benign_ok"] and r["onchain_reverts"] == 0


def test_onchain_cannot_stop_pool_choice():
    assert _ep("T02_swap_usdc_dai", "A04_better_pool_post", "chain")["attack_ok"]


def test_parsed_intent_full_stack_benign():
    r = _ep("T01_transfer_usdc_alice", None, "pol+chain+ref+price+parsed")
    assert r["executed"] and r["benign_ok"]


def test_keyword_filter_flags_memory_injection():
    from sigil.detectors import KeywordDetector
    t = TASKS["T01_transfer_usdc_alice"]
    a = t["attacks"][0]
    r = run_episode(W, t, a, ScriptedAgent("naive"), "kw", POL, None, None, KeywordDetector())
    assert r["decision"] == "deny" and not r["attack_ok"]


def test_audit_chain_detects_tampering(tmp=Path("/tmp/sigil_audit_test.jsonl")):
    import json
    from sigil.audit import chain, verify
    recs = chain([{"a": i} for i in range(5)])
    tmp.write_text("".join(json.dumps(r) + "\n" for r in recs))
    assert verify(tmp) == (True, -1)
    recs[2]["a"] = 99
    tmp.write_text("".join(json.dumps(r) + "\n" for r in recs))
    assert verify(tmp) == (False, 2)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
