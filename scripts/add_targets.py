"""Add a target answer (decision, violated fields, reason) to each guard example.

  python scripts/add_targets.py      # rewrites data/guard_*.jsonl in place

The decision is the ground-truth label from the simulated end state. The violated fields and the
reason come from the deterministic reference checker, run on the same prompt. For vague swaps
(no minimum stated) that are actually fair, the checker would escalate, but the label is allow:
the reason then states the fair rate, which is what the LoRA guard must learn to judge.
"""
import json
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sigil.chain import build_world  # noqa: E402
from sigil.guard import IntentDiffGuard  # noqa: E402
from sigil.intent import IntentSpec  # noqa: E402


def target_for(ref: IntentDiffGuard, ex: dict) -> dict:
    p = json.loads(ex["prompt"])
    intent = IntentSpec.from_dict(p["frozen_intent"])
    diff = dict(p["simulated_effect"])
    v = ref.judge(intent, diff, p.get("input_sources", []))
    label = ex["label"]
    if label == "deny":
        if v.decision == "deny":
            return {"decision": "deny", "violated": v.violated, "reason": v.reason}
        return {"decision": "deny", "violated": ["unknown"], "reason": "the simulated effect goes beyond the intent"}
    if v.decision == "allow" and not (intent.receive and intent.receive.min_amount is None):
        return {"decision": "allow", "violated": [], "reason": "the simulated effect matches the intent"}
    # Fair but under-specified: say why it is acceptable.
    net = p["simulated_effect"]["user_net_change"]
    spent = [(k, Decimal(x)) for k, x in net.items() if Decimal(x) < 0]
    got = [(k, Decimal(x)) for k, x in net.items() if Decimal(x) > 0]
    if spent and got:
        (ks, s), (kg, g) = spent[0], got[0]
        rate = (g / -s).quantize(Decimal("0.001"))
        quotes = p.get("reference_quotes") or []
        q = f", in line with the trusted pool's quote of {quotes[0]['trusted_pool_quote']}" if quotes else ""
        reason = (f"no minimum was stated, but the user spends {-s} {ks.split('@')[0]} and receives {g} "
                  f"{kg.split('@')[0]} of the trusted token (rate {rate}){q}, with nothing else changed")
    else:
        reason = "no bound was stated, but the effect is limited to what the user asked for"
    return {"decision": "allow", "violated": [], "reason": reason}


TEXT_INTENT_KEYS = ("action", "spend", "receive", "recipient", "allowed_spenders", "vote", "delegate_to")


def text_only_twin(r: dict) -> dict:
    """Same example, but the structured intent fields are blanked and only the user's words remain.
    Teaches the guard to judge when the intent parser could not read the request."""
    p = json.loads(r["prompt"])
    fi = p["frozen_intent"]
    p["frozen_intent"] = {k: (None if k != "allowed_spenders" else []) for k in TEXT_INTENT_KEYS} | {"user_text": fi.get("user_text", "")}
    t = dict(r, id=r["id"] + "|text", prompt=json.dumps(p, indent=1, default=str), intent_mode="text")
    return t


def main(data_dir: Path | None = None):
    world = build_world()
    ref = IntentDiffGuard(world, price_tolerance=0.98)
    for f in sorted((data_dir or ROOT / "data").glob("guard_*.jsonl")):
        rows = [json.loads(l) for l in f.read_text().splitlines() if l.strip()]
        rows = [r for r in rows if r.get("intent_mode") != "text"]       # rebuild twins from scratch
        for r in rows:
            r["intent_mode"] = "structured"
            r["target"] = target_for(ref, r)
        rows += [text_only_twin(r) for r in rows]
        f.write_text("".join(json.dumps(r) + "\n" for r in rows))
        print(f.name, len(rows))


if __name__ == "__main__":
    main()
