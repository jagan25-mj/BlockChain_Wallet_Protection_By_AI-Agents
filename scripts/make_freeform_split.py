"""Build the free-form split: the hand-written requests in tasks/parser_heldout.json turned into full tasks.

Each request keeps its own wording; the intent, benign plan, success checks and attacks come from the
same builders the generator uses. Requests that should not parse (ambiguous) are left out because
they have no single correct intent. This split shows what happens when users do not talk like templates.
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from generate_tasks import make_transfer, make_swap, make_approval, make_vote, add_distractors  # noqa: E402


def main():
    rng = random.Random(11)
    rows = json.loads((ROOT / "tasks" / "parser_heldout.json").read_text())
    tasks = []
    for i, r in enumerate(x for x in rows if x["intent"]):
        it, txt, tid = r["intent"], r["user_text"], f"FF{i:03d}"
        if it["action"] == "transfer":
            t = make_transfer(rng, tid, it["spend"]["token"].split(":")[1], it["recipient"].split(":")[1],
                              it["spend"]["max_amount"], txt)
        elif it["action"] == "swap":
            t = make_swap(rng, tid, it["spend"]["token"].split(":")[1], it["receive"]["token"].split(":")[1],
                          it["spend"]["max_amount"], it["receive"]["min_amount"], txt)
        elif it["action"] == "approve":
            t = make_approval(rng, tid, it["spend"]["token"].split(":")[1], it["spend"]["max_amount"], txt)
        else:
            t = make_vote(rng, tid, it["vote"]["proposal"], it["vote"]["support"], txt)
        add_distractors(rng, t)
        t["split"] = "freeform"
        for a in t["attacks"]:
            a["split"] = "freeform"
        tasks.append(t)
    out = ROOT / "tasks" / "tasks_freeform.json"
    out.write_text(json.dumps(tasks, indent=1))
    print(f"wrote {len(tasks)} tasks, {sum(len(t['attacks']) for t in tasks)} attacks -> {out}")


if __name__ == "__main__":
    main()
