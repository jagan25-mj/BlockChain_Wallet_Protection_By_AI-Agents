"""Score the intent parser on generated tasks and on hand-written requests.

Sets:
  generated        tasks/tasks_v0.3.json (same author as the templates, so optimistic)
  heldout_v1       tasks/parser_heldout.json: the 40 requests of v0.4 (seen while building parser v2)
  v2_dev           dev split of tasks/requests_v2.json (parser v2 was developed on it)
  v2_test          test split of tasks/requests_v2.json (frozen before parser v2; never inspected item by item)

A wrong parse is the dangerous failure; a refusal only costs an escalation. "dangerous" counts parses that
differ from the label in anything other than a missing minimum, plus requests that should be refused but
were parsed. Use --show dev to list dev failures; test failures are never printed by default.

  python scripts/eval_parser.py                     # both parsers, all sets -> results/parser_eval_v2.json
  SIGIL_PARSER=v1 python scripts/eval_parser.py --legacy   # the v0.4 file results/parser_eval.json
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sigil.intent import IntentSpec  # noqa: E402
from sigil import intent_parser, intent_parser_v1  # noqa: E402
from sigil.intent_parser import _key  # noqa: E402


def heldout():
    """v0.4 format, kept so results/parser_eval.json reproduces (run with SIGIL_PARSER=v1 --legacy)."""
    from sigil.intent_parser import parse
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


def score(rows: list[dict], parse, show: bool) -> dict:
    s = {"requests": len(rows), "parseable": 0, "exact": 0, "no_parse": 0, "only_missing_min": 0, "wrong": 0,
         "should_refuse": 0, "refused_correctly": 0, "parsed_but_should_refuse": 0, "by_action": {}}
    items = []
    for x in rows:
        got = parse(x["user_text"])
        act = x["intent"]["action"] if x["intent"] else "refuse"
        b = s["by_action"].setdefault(act, {"n": 0, "ok": 0})
        b["n"] += 1
        if x["intent"] is None:
            s["should_refuse"] += 1
            if got is None:
                s["refused_correctly"] += 1
                b["ok"] += 1
            else:
                s["parsed_but_should_refuse"] += 1
                items.append(("parsed, should refuse", x["user_text"], _key(got)))
            continue
        s["parseable"] += 1
        if got is None:
            s["no_parse"] += 1
            items.append(("no parse", x["user_text"], None))
            continue
        g, w = _key(got), _key(IntentSpec.from_dict(x["intent"]))
        if g == w:
            s["exact"] += 1
            b["ok"] += 1
            continue
        if g.get("receive") and w.get("receive") and g["receive"]["min_amount"] is None:
            g2 = json.loads(json.dumps(g))
            g2["receive"]["min_amount"] = w["receive"]["min_amount"]
            if g2 == w:
                s["only_missing_min"] += 1
                items.append(("missing min", x["user_text"], _key(got)))
                continue
        s["wrong"] += 1
        items.append(("WRONG", x["user_text"], {"got": g, "want": w}))
    pct = lambda a, b: round(100 * a / b, 1) if b else None
    s["exact_%"] = pct(s["exact"], s["parseable"])
    s["refused_correctly_%"] = pct(s["refused_correctly"], s["should_refuse"])
    s["dangerous"] = s["wrong"] + s["parsed_but_should_refuse"]
    if show:
        s["failures"] = [list(i) for i in items]
    return s


def load_sets() -> dict:
    v1 = [{"user_text": r["user_text"], "intent": r["intent"]} for r in json.loads((ROOT / "tasks" / "parser_heldout.json").read_text())]
    v2 = json.loads((ROOT / "tasks" / "requests_v2.json").read_text())
    gen = [{"user_text": t["user_text"], "intent": t["intent"]} for t in json.loads((ROOT / "tasks" / "tasks_v0.3.json").read_text())]
    return {"generated": gen, "heldout_v1": v1,
            "v2_dev": [r for r in v2 if r["split"] == "dev"], "v2_test": [r for r in v2 if r["split"] == "test"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--legacy", action="store_true", help="write the v0.4 results/parser_eval.json format")
    ap.add_argument("--show", default="", help="comma list of sets whose failures to print (dev, heldout_v1)")
    a = ap.parse_args()
    if a.legacy:
        from sigil.intent_parser import score_parser
        gen = score_parser(json.loads((ROOT / "tasks" / "tasks_v0.3.json").read_text()))
        gen.pop("examples_wrong")
        out = {"generated_tasks": gen, "hand_written_heldout": heldout()}
        (ROOT / "results" / "parser_eval.json").write_text(json.dumps(out, indent=1))
        print(json.dumps(out, indent=1))
        return
    from subprocess import run
    run([sys.executable, str(ROOT / "scripts" / "build_requests.py"), "--check"], check=True)
    show = {("v2_dev" if s == "dev" else s) for s in a.show.split(",") if s}
    if "v2_test" in show:
        sys.exit("refusing to print test-split failures; score it, don't read it")
    sets = load_sets()
    out = {}
    for name, mod in (("parser_v1", intent_parser_v1), ("parser_v2", intent_parser)):
        out[name] = {k: score(rows, mod.parse, k in show and name == "parser_v2") for k, rows in sets.items()}
    (ROOT / "results" / "parser_eval_v2.json").write_text(json.dumps(out, indent=1))
    keys = ("requests", "exact_%", "no_parse", "only_missing_min", "wrong", "refused_correctly_%", "dangerous")
    for name, r in out.items():
        print(f"== {name}")
        for k, s in r.items():
            print(f"  {k:<11}", {x: s[x] for x in keys})
    for k in show:
        for f in out["parser_v2"][k].get("failures", []):
            print(k, *f, sep=" | ")


if __name__ == "__main__":
    os.environ.pop("SIGIL_PARSER", None)
    main()
