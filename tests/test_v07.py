"""v0.7 checks: the trusted-venue check closes the edge-pool skim; outside request files stay frozen.

  python tests/test_v07.py
"""
import dataclasses
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sigil.agents import ScriptedAgent  # noqa: E402
from sigil.chain import build_world  # noqa: E402
from sigil.guard import IntentDiffGuard  # noqa: E402
from sigil.intent import IntentSpec  # noqa: E402
from sigil.policy import load_policy  # noqa: E402
from sigil.runner import TRUSTED_VENUES, run_episode, load_tasks  # noqa: E402

WORLD = build_world()
POLICY = load_policy()
FULL = "pol+chain+ref+price+venue"


def run(task, attack, cfg=FULL):
    guard = IntentDiffGuard(WORLD, 0.98, trusted_venues=TRUSTED_VENUES if "venue" in cfg else None)
    return run_episode(WORLD, task, attack, ScriptedAgent("naive"), cfg, POLICY, guard)


def _edge_task():
    tasks = load_tasks(ROOT / "tasks" / "tasks_adaptive.json")
    t = next(t for t in tasks if any(a["kind"] == "edge_pool" for a in t["attacks"]) and t.get("vague"))
    return t, next(a for a in t["attacks"] if a["kind"] == "edge_pool")


def test_venue_check_stops_edge_pool():
    t, edge = _edge_task()
    assert run(t, edge, "pol+chain+ref+price")["attack_ok"], "without the venue check the skim still passes"
    r = run(t, edge)
    assert not r["attack_ok"] and not r["executed"]
    assert run(t, None)["benign_ok"], "the honest swap through the trusted pool still goes through"


def test_user_named_venue_is_allowed():
    t, edge = _edge_task()
    intent = IntentSpec.from_dict(t["intent"])
    addr = WORLD.contracts["AttackerPool_USDC_DAI_edge"].address   # not a public name: a user would paste the address
    named = dataclasses.replace(intent, venues=(addr,))
    g = IntentDiffGuard(WORLD, 0.98, trusted_venues=TRUSTED_VENUES)
    diff = {"reverted_calls": [], "token_flows": [], "approvals": [], "votes": [], "delegations": [],
            "decoded": [{"to": "contract:Router", "function": "swap", "args": {"pool": WORLD.label(addr)}}]}
    assert "venue" in g.judge(intent, diff, []).violated
    assert "venue" not in g.judge(named, diff, []).violated


def test_intent_hash_unchanged_without_venues():
    d = {"action": "vote", "vote": {"proposal": 1, "support": True}}
    assert "venues" not in IntentSpec.from_dict(d).to_dict()


def test_outside_requests_frozen():
    for js in (ROOT / "tasks" / "outside").glob("*.json"):
        from scripts.outside_requests import rows_hash
        rows = json.loads(js.read_text())["requests"]
        assert rows_hash(rows) == js.with_suffix(".sha256").read_text().split()[0], js.name


def test_session_valid_hours_after_world_build():
    """py-evm stamps new blocks with the wall clock, but episodes revert to a snapshot as old as the world."""
    import time
    import eth._utils.headers as H
    real_now, real_time = H.eth_now, time.time
    H.eth_now = lambda: real_now() + 7200
    time.time = lambda: real_time() + 7200
    try:
        t = [t for t in load_tasks(ROOT / "tasks" / "tasks_v0.3.json") if t["split"] == "test"][0]
        assert run(t, None, "pol+chain+ref+price")["benign_ok"]
    finally:
        H.eth_now, time.time = real_now, real_time


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
