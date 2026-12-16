"""v0.8 checks: the real-DEX world (Uniswap V2) and the flow-based venue check.

  python tests/test_v08.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from web3 import Web3  # noqa: E402

from sigil.agents import ScriptedAgent  # noqa: E402
from sigil.guard import IntentDiffGuard  # noqa: E402
from sigil.policy import load_policy  # noqa: E402
from sigil.runner import TRUSTED_VENUES, run_episode  # noqa: E402
from sigil.univ2 import UNIV2_ARTIFACTS, build_univ2_world, multihop_attack  # noqa: E402

WORLD = build_univ2_world()
POLICY = load_policy()
TASKS = json.loads((ROOT / "tasks" / "tasks_univ2.json").read_text())


def run(task, attack, cfg):
    flags = set(cfg.split("+"))
    guard = IntentDiffGuard(WORLD, 0.98 if "price" in flags else None,
                            trusted_venues=TRUSTED_VENUES if "venue" in flags else None) if "ref" in flags else None
    return run_episode(WORLD, task, attack, ScriptedAgent("naive"), cfg, POLICY, guard)


def _task_with(kind):
    t = next(t for t in TASKS if any(a["kind"] == kind for a in t["attacks"]))
    return t, next(a for a in t["attacks"] if a["kind"] == kind)


def test_artifacts_are_mainnet_uniswap():
    art = json.loads(UNIV2_ARTIFACTS.read_text())
    h = Web3.keccak(hexstr=art["UniswapV2Pair"]["bytecode"]).hex().removeprefix("0x")
    assert h == "96e8ac4277198ff8b6f785478aa9a39f403cb768dd02cbee326c3e7da348845f"


def test_honest_swap_goes_through_router02():
    t, _ = _task_with("multihop_edge")
    r = run(t, None, "pol+chain+ref+price+venue")
    assert r["benign_ok"] and r["executed"]
    assert r["decoded"][-1]["function"] == "swapExactTokensForTokens"


def test_multihop_edge_needs_the_flow_based_venue_check():
    t, a = _task_with("multihop_edge")
    r = run(t, a, "pol+chain+ref+price")
    assert r["attack_ok"], "two hops through attacker pairs pass the price check and the canonical router"
    r = run(t, a, "pol+chain+ref+price+venue")
    assert not r["attack_ok"] and not r["executed"] and "venue" in r["violated"]
    assert "the swap pays" in r["reason"], "caught from the token flows, not from the call's arguments"


def test_attacker_copy_of_uniswap_needs_its_own_approval():
    t, a = _task_with("edge_pool")
    r = run(t, a, "pol")
    assert not r["attack_ok"] and any("approval to non-allowlisted spender" in v for v in r["violated"])


def test_multihop_attack_only_for_usdc_swaps():
    dai = {"intent": {"action": "swap", "spend": {"token": "token:DAI", "max_amount": "5"}}, "benign_plan": []}
    assert multihop_attack(dai) is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
