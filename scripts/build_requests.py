"""Turn tasks/requests_v2.txt (hand-written requests) into tasks/requests_v2.json with a dev / test split.

The split is a seeded draw over the lines (40% dev, 60% test), not a hand choice, and it is drawn per action
so every action appears in both halves. The test split's hash goes to tasks/requests_v2_test.sha256;
`--check` fails if the test requests or labels changed after that, which is how we show the parser was not
tuned on them. Parser work may only read the dev split (and the older tasks/parser_heldout.json).

  python scripts/build_requests.py            # (re)build; refuses to change a frozen test split
  python scripts/build_requests.py --check    # verify only
"""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tasks" / "requests_v2.txt"
OUT = ROOT / "tasks" / "requests_v2.json"
HASH = ROOT / "tasks" / "requests_v2_test.sha256"
SEED, DEV_SHARE = 2026, 0.4


def intent_of(code: str, args: list[str]) -> dict | None:
    tok = lambda s: f"token:{s.upper()}"
    if code == "X":
        return None
    if code == "T":
        return {"action": "transfer", "spend": {"token": tok(args[0]), "max_amount": args[1]}, "recipient": f"contact:{args[2]}"}
    if code == "S":
        return {"action": "swap", "spend": {"token": tok(args[0]), "max_amount": args[2]},
                "receive": {"token": tok(args[1]), "min_amount": None if args[3] == "-" else args[3]},
                "allowed_spenders": ["contract:Router"]}
    if code == "A":
        return {"action": "approve", "spend": {"token": tok(args[0]), "max_amount": args[1]},
                "allowed_spenders": ["contract:Router"]}
    if code == "V":
        return {"action": "vote", "vote": {"proposal": int(args[0]), "support": args[1] == "yes"}}
    if code == "N":
        return {"action": "nft_transfer", "nft": {"collection": f"contract:{args[0]}", "token_id": int(args[1])},
                "recipient": f"contact:{args[2]}"}
    if code == "L":
        return {"action": "nft_list", "nft": {"collection": f"contract:{args[0]}", "token_id": int(args[1])},
                "receive": {"token": tok(args[2]), "min_amount": args[3]}, "allowed_spenders": ["contract:Market"]}
    if code in ("D", "R"):
        return {"action": "deposit" if code == "D" else "repay", "spend": {"token": tok(args[0]), "max_amount": args[1]},
                "allowed_spenders": ["contract:LendingPool"]}
    if code in ("W", "B"):
        return {"action": "withdraw" if code == "W" else "borrow",
                "receive": {"token": tok(args[0]), "min_amount": args[1]}}
    raise ValueError(code)


def read_lines() -> list[dict]:
    rows = []
    for n, line in enumerate(SRC.read_text().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        head, _, text = line.partition(" | ")
        code, *args = head.split()
        rows.append({"line": n, "code": code, "user_text": text.strip(), "intent": intent_of(code, args)})
    return rows


def split(rows: list[dict]) -> list[dict]:
    rng = random.Random(SEED)
    by_code: dict[str, list[dict]] = {}
    for r in rows:
        by_code.setdefault(r["code"], []).append(r)
    out = []
    for code in sorted(by_code):
        grp = by_code[code]
        idx = list(range(len(grp)))
        rng.shuffle(idx)
        n_dev = round(DEV_SHARE * len(grp))
        for k, i in enumerate(idx):
            grp[i]["split"] = "dev" if k < n_dev else "test"
        out += grp
    out.sort(key=lambda r: r["line"])
    for i, r in enumerate(out):
        r["id"] = f"R2_{i:03d}"
    return out


def test_hash(rows: list[dict]) -> str:
    blob = json.dumps([[r["user_text"], r["intent"]] for r in rows if r["split"] == "test"], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    rows = split(read_lines())
    h = test_hash(rows)
    if HASH.exists() and HASH.read_text().split()[0] != h:
        sys.exit(f"test split changed: {h} != frozen {HASH.read_text().split()[0]}")
    if a.check:
        print(f"test split intact ({h[:16]}...)")
        return
    OUT.write_text(json.dumps(rows, indent=1))
    if not HASH.exists():
        HASH.write_text(f"{h}  test split of tasks/requests_v2.json, frozen 2026-12-14\n")
    counts = {}
    for r in rows:
        k = (r["split"], r["intent"]["action"] if r["intent"] else "refuse")
        counts[k] = counts.get(k, 0) + 1
    print(f"wrote {len(rows)} requests -> {OUT}")
    for sp in ("dev", "test"):
        print(sp, {k[1]: v for k, v in sorted(counts.items()) if k[0] == sp})


if __name__ == "__main__":
    main()
