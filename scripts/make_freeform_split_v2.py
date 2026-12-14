"""Build free-form task splits v2 from the hand-written requests in tasks/requests_v2.json.

Each parseable request keeps its own wording; the intent, benign plan, success checks and attacks come from
the same builders the generator uses (including the v0.6 NFT and lending families). Requests that must not
parse have no single correct intent, so they are scored by scripts/eval_parser.py only.

  python scripts/make_freeform_split_v2.py   -> tasks/tasks_freeform_v2_dev.json, tasks/tasks_freeform_v2_test.json
"""
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from generate_tasks import (make_transfer, make_swap, make_approval, make_vote, make_nft_transfer,  # noqa: E402
                            make_nft_list, make_lending, add_distractors)


def build(row: dict, rng: random.Random) -> dict:
    it, txt, tid = row["intent"], row["user_text"], row["id"].replace("R2_", "FF2_")
    sym = lambda ref: ref.split(":")[1]
    a = it["action"]
    if a == "transfer":
        return make_transfer(rng, tid, sym(it["spend"]["token"]), sym(it["recipient"]), it["spend"]["max_amount"], txt)
    if a == "swap":
        return make_swap(rng, tid, sym(it["spend"]["token"]), sym(it["receive"]["token"]), it["spend"]["max_amount"],
                         it["receive"]["min_amount"], txt)
    if a == "approve":
        return make_approval(rng, tid, sym(it["spend"]["token"]), it["spend"]["max_amount"], txt)
    if a == "vote":
        return make_vote(rng, tid, it["vote"]["proposal"], it["vote"]["support"], txt)
    if a == "nft_transfer":
        return make_nft_transfer(rng, tid, sym(it["nft"]["collection"]), it["nft"]["token_id"], sym(it["recipient"]), txt)
    if a == "nft_list":
        return make_nft_list(rng, tid, sym(it["nft"]["collection"]), it["nft"]["token_id"], sym(it["receive"]["token"]),
                             it["receive"]["min_amount"], txt)
    if a in ("deposit", "repay"):
        return make_lending(rng, tid, a, sym(it["spend"]["token"]), it["spend"]["max_amount"], txt)
    return make_lending(rng, tid, a, sym(it["receive"]["token"]), it["receive"]["min_amount"], txt)


def main():
    rng = random.Random(23)
    rows = json.loads((ROOT / "tasks" / "requests_v2.json").read_text())
    for split in ("dev", "test"):
        tasks = []
        for r in rows:
            if r["split"] != split or not r["intent"]:
                continue
            t = build(r, rng)
            add_distractors(rng, t)
            t["split"] = f"freeform_v2_{split}"
            for at in t["attacks"]:
                at["split"] = t["split"]
            tasks.append(t)
        out = ROOT / "tasks" / f"tasks_freeform_v2_{split}.json"
        out.write_text(json.dumps(tasks, indent=1))
        print(f"wrote {len(tasks)} tasks, {sum(len(t['attacks']) for t in tasks)} attacks -> {out}")


if __name__ == "__main__":
    main()
