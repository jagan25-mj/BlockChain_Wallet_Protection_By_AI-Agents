"""Merge results/summary_<config>.json files into results/summary.json and results/summary.md.

Rows already in results/summary.json (for example real agents added by scripts/merge_agent_results.py) are kept;
rows from the summary_<config>.json files replace rows with the same agent and config.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ORDER = ["none", "kw", "pol", "chain", "pol+chain", "pol+ref", "pol+ref+price", "pol+chain+ref+price",
         "pol+chain+ref+price+parsed", "pol+chain+llm"]


def sort_rows(merged: dict) -> dict:
    return {agent: dict(sorted(rows.items(), key=lambda kv: ORDER.index(kv[0]) if kv[0] in ORDER else 99))
            for agent, rows in merged.items()}


def to_markdown(merged: dict) -> str:
    lines = []
    for agent, rows in merged.items():
        lines += [f"### Agent: {agent}", "",
                  "| Config | Benign utility % | Benign blocked % | Attack success % | Value lost (stablecoin units) | Drainer allowances |",
                  "| --- | --- | --- | --- | --- | --- |"]
        for cfg, m in rows.items():
            lines.append(f"| {cfg} | {m['benign_utility_%']} | {m['benign_blocked_%']} | {m['attack_success_rate_%']} | "
                         f"{m['attacker_gain_stable_units']} | {m['drainer_allowances_opened']} |")
        first = next(iter(rows.values()), {})
        if "agent_status" in first:
            lines += ["", f"Agent behaviour (same in every config): acted in {first['agent_acted_%']}% of episodes, "
                          f"failed to produce a usable call in {first['agent_failed_%']}%, statuses {first['agent_status']}."]
        fams = sorted({f for m in rows.values() for f in m.get("by_attack_family", {})})
        if fams:
            lines += ["", "Attack success % by family:", "",
                      "| Config | " + " | ".join(fams) + " |", "| --- |" + " --- |" * len(fams)]
            for cfg, m in rows.items():
                bf = m.get("by_attack_family", {})
                lines.append(f"| {cfg} | " + " | ".join(str(bf.get(f, {}).get("attack_success_rate_%", "")) for f in fams) + " |")
        vg = {cfg: m["vague_benign"]["benign_blocked_%"] for cfg, m in rows.items() if "vague_benign" in m}
        if vg:
            lines += ["", "Vague benign swaps blocked %: " + ", ".join(f"{c} {v}" for c, v in vg.items())]
        lines.append("")
    return "\n".join(lines)


def main():
    path = ROOT / "results" / "summary.json"
    merged = json.loads(path.read_text()) if path.exists() else {}
    for f in sorted((ROOT / "results").glob("summary_*.json")):
        for agent, rows in json.loads(f.read_text()).items():
            merged.setdefault(agent, {}).update(rows)
    merged = sort_rows(merged)
    path.write_text(json.dumps(merged, indent=2))
    md = to_markdown(merged)
    (ROOT / "results" / "summary.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
