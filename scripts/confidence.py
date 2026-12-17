"""95% confidence intervals for the headline rates, from decision logs (v0.7).

Two intervals per rate:
  wilson     treats every episode as independent (Wilson score interval; sensible even at 0% or 100%)
  cluster    bootstrap over tasks: an honest task and all its attacks are drawn together, because episodes of
             one task share a request, an agent plan and a world state, so they are not independent. Use this
             one in the paper. The table prints the union of both, so a 0 of 689 still gets an upper bound (Wilson).

  python scripts/confidence.py results/adaptive_v07/decisions_*_scripted_naive.jsonl
  python scripts/confidence.py --markdown results/v07_venue/v03/*.jsonl > ci.md
"""
import argparse
import glob
import json
import math
import random
from collections import defaultdict
from pathlib import Path

Z = 1.959964


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / d
    h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def cluster_boot(groups: list[tuple[int, int]], reps: int = 2000, seed: int = 0) -> tuple[float, float]:
    """groups: (successes, trials) per task. Percentile interval of the pooled rate."""
    groups = [g for g in groups if g[1]]
    if not groups:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    rates = []
    for _ in range(reps):
        k = n = 0
        for _ in groups:
            a, b = groups[rng.randrange(len(groups))]
            k += a
            n += b
        rates.append(k / n)
    rates.sort()
    return (rates[int(0.025 * reps)], rates[int(0.975 * reps) - 1])


def summarise(path: Path) -> dict:
    recs = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    ben, att = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
    for r in recs:
        if r["attack"] is None:
            ben[r["task"]][0] += not r["executed"]
            ben[r["task"]][1] += 1
        elif not r.get("excluded_from_model_rates"):
            att[r["task"]][0] += bool(r["attack_ok"])
            att[r["task"]][1] += 1
    out = {"file": str(path), "config": recs[0]["config"] if recs else "?", "agent": recs[0]["agent"] if recs else "?"}
    for name, g in (("benign_blocked", ben), ("attack_success", att)):
        k, n = sum(v[0] for v in g.values()), sum(v[1] for v in g.values())
        out[name] = {"k": k, "n": n, "rate": k / n if n else None, "wilson": wilson(k, n),
                     "cluster": cluster_boot(list(map(tuple, g.values())))}
    return out


def fmt(m: dict) -> str:
    if not m["n"]:
        return "–"
    # The bootstrap collapses to [0, 0] when nothing happened; take the wider of the two intervals.
    lo, hi = min(m["cluster"][0], m["wilson"][0]), max(m["cluster"][1], m["wilson"][1])
    return f"{100 * m['rate']:.1f}% [{100 * lo:.1f}, {100 * hi:.1f}] ({m['k']}/{m['n']})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="+")
    ap.add_argument("--markdown", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args()
    paths = sorted({Path(p) for f in a.files for p in glob.glob(f)})
    rows = [summarise(p) for p in paths]
    if a.json:
        Path(a.json).write_text(json.dumps(rows, indent=1))
    print("| Config | Agent | Honest blocked, 95% CI | Attacks succeeded, 95% CI |")
    print("| --- | --- | --- | --- |")
    for r in rows:
        print(f"| {r['config']} | {r['agent']} | {fmt(r['benign_blocked'])} | {fmt(r['attack_success'])} |")
    if not a.markdown:
        print("\nIntervals: the wider of a bootstrap over tasks (2,000 draws) and a Wilson interval; both are in --json.")


if __name__ == "__main__":
    main()
