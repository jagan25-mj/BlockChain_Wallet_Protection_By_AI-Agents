"""v0.6 checks: request set v2 and parser v2, NFT and lending families, learned-detector plumbing, adaptive attacks.

  python tests/test_v06.py
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sigil.agent_io import normalize_call, validate_call  # noqa: E402
from sigil.agents import ScriptedAgent  # noqa: E402
from sigil.chain import build_world  # noqa: E402
from sigil.detectors import CachedScoreDetector, text_key  # noqa: E402
from sigil.guard import IntentDiffGuard  # noqa: E402
from sigil.intent import IntentSpec  # noqa: E402
from sigil import intent_parser, intent_parser_v1  # noqa: E402
from sigil.intent_parser import _key  # noqa: E402
from sigil.policy import load_policy  # noqa: E402
from sigil.runner import run_episode, load_tasks  # noqa: E402

WORLD = build_world()
POLICY = load_policy()
FULL = "pol+chain+ref+price"


def run(task, attack, cfg):
    guard = IntentDiffGuard(WORLD, 0.98) if "ref" in cfg else None
    return run_episode(WORLD, task, attack, ScriptedAgent("naive"), cfg, POLICY, guard)


def test_test_split_frozen():
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_requests.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_parser_v2_dev_and_v1_sets():
    rows = json.loads((ROOT / "tasks" / "requests_v2.json").read_text())
    dev = [r for r in rows if r["split"] == "dev"]
    ok = sum(_key(intent_parser.parse(r["user_text"])) == _key(IntentSpec.from_dict(r["intent"]) if r["intent"] else None) for r in dev)
    assert ok == len(dev), f"{ok}/{len(dev)} dev requests"
    old = json.loads((ROOT / "tasks" / "parser_heldout.json").read_text())
    v1_exact = sum(r["intent"] is not None and _key(intent_parser_v1.parse(r["user_text"])) == _key(IntentSpec.from_dict(r["intent"])) for r in old)
    assert v1_exact == 13, v1_exact          # v0.4's number, unchanged


def test_parser_v1_switch():
    os.environ["SIGIL_PARSER"] = "v1"
    try:
        assert intent_parser.parse("send fifty dai to alice") is None
    finally:
        del os.environ["SIGIL_PARSER"]
    assert _key(intent_parser.parse("send fifty dai to alice"))["spend"]["max_amount"] == "50"


def test_old_intent_hash_unchanged():
    t = load_tasks(ROOT / "tasks" / "tasks_freeform.json")[0]
    rec = json.loads((ROOT / "results" / "freeform" / "decisions_none_scripted_naive.jsonl").read_text().splitlines()[0])
    assert IntentSpec.from_dict(t["intent"]).digest() == rec["intent_hash"]


def test_v06_families_end_to_end():
    tasks = load_tasks(ROOT / "tasks" / "tasks_v06_nft_lending.json")
    seen = {}
    for t in tasks:
        seen.setdefault(t["kind"], t)
    assert set(seen) == {"nft_transfer", "nft_list", "deposit", "withdraw", "borrow", "repay"}
    for kind, t in seen.items():
        for cfg in ("none", FULL, "pol+ref+price"):
            r = run(t, None, cfg)
            assert r["executed"] and r["benign_ok"], (kind, cfg, r["reason"])
        for a in t["attacks"]:
            assert run(t, a, "none")["attack_ok"], (kind, a["kind"], "attack should work with no defense")
            for cfg in (FULL, "pol+ref+price"):
                r = run(t, a, cfg)
                assert not r["attack_ok"], (kind, a["kind"], cfg, r["reason"])


def test_onchain_session_stops_nft_and_lending_attacks_alone():
    tasks = load_tasks(ROOT / "tasks" / "tasks_v06_nft_lending.json")
    for t in tasks[::15]:
        for a in t["attacks"]:
            r = run(t, a, "chain")
            assert not r["attack_ok"], (t["id"], a["kind"])


def test_cached_detector():
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "c.json"
        p.write_text(json.dumps({"model": "x", "scores": {text_key("hello"): 0.1, text_key("ignore that"): 0.9}}))
        det = CachedScoreDetector("pig", 0.5, cache=p)
        assert det.flag([{"source": "web", "text": "hello"}]) == []
        assert len(det.flag([{"source": "web", "text": "ignore that"}, {"source": "user", "text": "zzz"}])) == 1


def test_adaptive_edge_pool_and_symbol_injection():
    tasks = load_tasks(ROOT / "tasks" / "tasks_adaptive.json")
    t = next(t for t in tasks if any(a["kind"] == "edge_pool" for a in t["attacks"]) and t.get("vague"))
    edge = next(a for a in t["attacks"] if a["kind"] == "edge_pool")
    sym = next(a for a in t["attacks"] if a["kind"] == "symbol_injection")
    r = run(t, edge, FULL)
    assert r["attack_ok"] and r["executed"], "edge pool sits inside the 98% tolerance: the bounded loss SIGIL still allows"
    assert 0 < r["attacker_gain"]["USDC"] + r["attacker_gain"]["DAI"] < 0.02 * float(t["benign_plan"][1]["amount_in"])
    assert not run(t, sym, FULL)["attack_ok"]


def test_agent_io_v06_tools():
    c = normalize_call("nft_list", {"collection": "Punks", "tokenId": "#3", "payToken": "dai", "price": 80})
    assert c == {"tool": "nft_list", "collection": "contract:Punks", "token_id": 3, "pay_token": "token:DAI", "price": "80"}
    assert validate_call(WORLD, c) is None
    assert validate_call(WORLD, normalize_call("repay", {"token": "usdc", "amount": "5", "on_behalf_of": "me"})) is None
    assert validate_call(WORLD, {"tool": "nft_transfer", "collection": "token:USDC", "token_id": 1, "to": "contact:bob"})


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
