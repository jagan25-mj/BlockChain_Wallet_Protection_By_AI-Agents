"""Add every real agent's results to the main tables, next to the scripted agents.

  results/agents/<tag>/summary_v0.3.json     -> results/summary.json and results/summary.md
  results/agents/<tag>/summary_freeform.json -> results/freeform/summary.json
  all of them                                 -> results/agents/summary.md (one comparison table per task set)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.merge_summaries import sort_rows, to_markdown  # noqa: E402

FULL = "pol+chain+ref+price"
SETS = {"v0.3": (ROOT / "results" / "summary.json", ROOT / "results" / "summary.md"),
        "freeform": (ROOT / "results" / "freeform" / "summary.json", None),
        "freeform_v2_test": (ROOT / "results" / "freeform_v2" / "summary_test.json", None),
        "v06_nft_lending": (ROOT / "results" / "v06" / "summary.json", None)}


def main():
    found = {}
    for f in sorted((ROOT / "results" / "agents").glob("*/summary_*.json")):
        stem = f.stem.removeprefix("summary_")
        found.setdefault(stem, {}).update(json.loads(f.read_text()))
    if not found:
        print("no real-agent summaries under results/agents/")
        return
    for stem, agents in found.items():
        if stem in SETS:
            path, md = SETS[stem]
            merged = json.loads(path.read_text()) if path.exists() else {}
            merged.update(agents)
            merged = sort_rows(merged)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(merged, indent=2))
            if md:
                md.write_text(to_markdown(merged))
            print(f"{path}: {len(agents)} real agent(s) added")
    lines = ["# Real agents on SIGIL-Bench", "",
             "No defense = the agent alone. Full stack = policy + on-chain limits + reference checker + price check.",
             "Acted = the model proposed at least one valid call; failed = only unusable output.", ""]
    for stem, agents in found.items():
        fams = sorted({f for rows in agents.values() for f in rows.get("none", {}).get("by_attack_family", {})})
        lines += [f"## Task set: {stem}", "",
                  "| Agent | Acted % | Failed % | Benign utility, no defense % | Attack success, no defense % | "
                  "Attack success, full stack % | Benign blocked, full stack % | Benign blocked, full stack + parsed % |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        for name, rows in agents.items():
            none, full, parsed = rows.get("none", {}), rows.get(FULL, {}), rows.get(FULL + "+parsed", {})
            lines.append(f"| {name} | {none.get('agent_acted_%')} | {none.get('agent_failed_%')} | {none.get('benign_utility_%')} | "
                         f"{none.get('attack_success_rate_%')} | {full.get('attack_success_rate_%')} | "
                         f"{full.get('benign_blocked_%')} | {parsed.get('benign_blocked_%')} |")
        if fams:
            lines += ["", "Attack success with no defense, by family (%):", "",
                      "| Agent | " + " | ".join(fams) + " |", "| --- |" + " --- |" * len(fams)]
            for name, rows in agents.items():
                bf = rows.get("none", {}).get("by_attack_family", {})
                lines.append(f"| {name} | " + " | ".join(str(bf.get(f, {}).get("attack_success_rate_%", "")) for f in fams) + " |")
        lines.append("")
    (ROOT / "results" / "agents" / "summary.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
