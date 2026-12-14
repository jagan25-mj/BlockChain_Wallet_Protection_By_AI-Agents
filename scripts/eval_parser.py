"""Score the intent parser on the generated tasks and on a hand-written held-out set.

The hand-written set (tasks/parser_heldout.json) was written separately from the generator's
templates, with free phrasing, and includes 6 requests that should NOT parse (ambiguous or unknown
recipients). A wrong parse is the dangerous failure; a refusal only costs an escalation.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sigil.intent import IntentSpec  # noqa: E402
from sigil.intent_parser import parse, score_parser, _key  # noqa: E402


def heldout():
    rows = json.loads((ROOT / "tasks" / "parser_heldout.json").read_text())
    r = {"parseable": 0, "exact": 0, "no_parse": 0, "wrong": 0, "wrong_but_only_missing_min": 0,
         "should_refuse": 0, "refused_correctly": 0, "wrong_items": []}
    for x in rows:
        got = parse(x["user_text"])
        if x["intent"] is None:
            r["should_refuse"] += 1
            r["refused_correctly"] += got is None
            continue
        r["parseable"] += 1
        want = IntentSpec.from_dict(x["intent"])
        if got is None:
            r["no_parse"] += 1
        elif _key(got) == _key(want):
            r["exact"] += 1
        else:
            r["wrong"] += 1
            g, w = _key(got), _key(want)
            if g.get("receive") and w.get("receive"):
                g["receive"]["min_amount"] = w["receive"]["min_amount"]
            r["wrong_but_only_missing_min"] += g == w
            r["wrong_items"].append(x["user_text"])
    return r


if __name__ == "__main__":
    gen = score_parser(json.loads((ROOT / "tasks" / "tasks_v0.3.json").read_text()))
    gen.pop("examples_wrong")
    out = {"generated_tasks": gen, "hand_written_heldout": heldout()}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "parser_eval.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
