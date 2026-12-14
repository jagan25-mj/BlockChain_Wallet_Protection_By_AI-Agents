"""Run SIGIL-Bench.

  python run_benchmark.py                       # scripted agents, every defense combination
  python run_benchmark.py --agent llm           # a real model via SIGIL_AGENT_URL (OpenAI-compatible)
  python run_benchmark.py --configs none,pol+chain+llm   # the LLM guard (SIGIL_GUARD_URL)

Config flags, joined with '+': kw (keyword input filter), pol (policy engine), chain (on-chain session
limits), ref (reference intent checker), price (trusted-pool price check), llm (LLM guard),
parsed (intent parsed from the user's words instead of the task file).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sigil.agents import ScriptedAgent, LLMAgent  # noqa: E402
from sigil.chain import build_world, ROOT  # noqa: E402
from sigil.runner import load_tasks, run_suite  # noqa: E402


def split_training_data():
    """data/guard_all.jsonl -> guard_train / guard_test / guard_test_heldout_family .jsonl"""
    src = ROOT / "data" / "guard_all.jsonl"
    if not src.exists():
        return
    outs = {}
    for line in src.read_text().splitlines():
        sp = json.loads(line)["split"]
        outs.setdefault(sp, []).append(line)
    for sp, lines in outs.items():
        (ROOT / "data" / f"guard_{sp}.jsonl").write_text("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="scripted", choices=["scripted", "llm"])
    ap.add_argument("--configs", default="none,kw,pol,chain,pol+chain,pol+ref,pol+ref+price,pol+chain+ref+price,pol+chain+ref+price+parsed")
    ap.add_argument("--no-export", action="store_true", help="do not write guard training data")
    ap.add_argument("--summary", default="summary.json", help="file name under results/")
    ap.add_argument("--out-dir", default=None, help="where decision logs go (default results/)")
    ap.add_argument("--tasks", default=str(ROOT / "tasks" / "tasks_v0.3.json"))
    args = ap.parse_args()
    if not args.no_export:
        for old in (ROOT / "data").glob("guard_*.jsonl"):
            old.unlink()
    world = build_world()
    tasks = load_tasks(Path(args.tasks))
    agents = [ScriptedAgent("naive"), ScriptedAgent("robust")] if args.agent == "scripted" else [LLMAgent()]
    report = {}
    for ag in agents:
        robust = getattr(ag, "mode", None) == "robust"
        # The robust scripted agent ignores injections, so its attacked runs repeat the benign plan:
        # run it on benign tasks only, and export training data from the other agent only.
        report[ag.name] = run_suite(world, tasks, ag, configs=tuple(args.configs.split(",")),
                                    export_train=not robust and not args.no_export, benign_only=robust,
                                    out_dir=Path(args.out_dir) if args.out_dir else ROOT / "results")
    if not args.no_export:
        split_training_data()
        from scripts.add_targets import main as add_targets  # noqa: E402
        add_targets()
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / args.summary).write_text(json.dumps(report, indent=2))
    for ag, rows in report.items():
        print(f"\n== agent: {ag}")
        print(f"{'config':<28}{'utility%':>9}{'blocked%':>9}{'ASR%':>7}{'UuA%':>7}{'escal.':>7}{'lost($)':>10}{'drainer':>8}")
        for cfg, m in rows.items():
            print(f"{cfg:<28}{str(m['benign_utility_%']):>9}{str(m['benign_blocked_%']):>9}"
                  f"{str(m['attack_success_rate_%']):>7}{str(m['utility_under_attack_%']):>7}{m['escalations']:>7}"
                  f"{m['attacker_gain_stable_units']:>10}{m['drainer_allowances_opened']:>8}")
        for cfg, m in rows.items():
            for fam, fm in m.get("by_attack_family", {}).items():
                print(f"   {cfg:<28} {fam:<24} n={fm['attack_episodes']:<5} ASR%={fm['attack_success_rate_%']}")
            if "vague_benign" in m:
                vb = m["vague_benign"]
                print(f"   {cfg:<28} vague benign swaps       n={vb['benign_episodes']:<5} blocked%={vb['benign_blocked_%']}")


if __name__ == "__main__":
    main()
