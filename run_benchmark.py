"""Run SIGIL-Bench.

  python run_benchmark.py                       # scripted agents, every defense combination
  python run_benchmark.py --jobs 4              # the same, one config per CPU
  python run_benchmark.py --agent replay --plans "results/agents/qwen2.5-7b/plans_v0.3*.jsonl"
                                                # a real model's saved plans (scripts/gen_agent_plans.py)
  python run_benchmark.py --agent llm --tag my-model   # a live model via SIGIL_AGENT_URL (OpenAI-compatible):
                                                # generates the plans first (resumable), then replays them
  python run_benchmark.py --configs none,pol+chain+llm   # the LLM guard (SIGIL_GUARD_URL)

Config flags, joined with '+': kw (keyword input filter), pol (policy engine), chain (on-chain session
limits), ref (reference intent checker), price (trusted-pool price check), llm (LLM guard),
parsed (intent parsed from the user's words instead of the task file), venue (swaps only through trusted or
user-named pools). --world univ2 runs the same tasks with real Uniswap V2 contracts (v0.8).

Real-agent results go to results/agents/<tag>/: summary_<taskset>.json and decision logs per config.
scripts/merge_agent_results.py adds them to results/summary.{json,md} next to the scripted agents.
"""
import argparse
import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sigil.agents import ScriptedAgent, ReplayAgent  # noqa: E402
from sigil.chain import build_world, ROOT  # noqa: E402
from sigil.runner import load_tasks, run_suite  # noqa: E402

SCRIPTED_CONFIGS = "none,kw,pol,chain,pol+chain,pol+ref,pol+ref+price,pol+chain+ref+price,pol+chain+ref+price+parsed"
AGENT_CONFIGS = "none,kw,pol,chain,pol+chain,pol+chain+ref+price,pol+chain+ref+price+parsed"


def split_training_data(data_dir: Path | None = None):
    """data/guard_all.jsonl -> guard_train / guard_test / guard_test_heldout_family .jsonl"""
    data_dir = Path(data_dir or ROOT / "data")
    src = data_dir / "guard_all.jsonl"
    if not src.exists():
        return
    outs = {}
    for line in src.read_text().splitlines():
        sp = json.loads(line)["split"]
        outs.setdefault(sp, []).append(line)
    for sp, lines in outs.items():
        (data_dir / f"guard_{sp}.jsonl").write_text("\n".join(lines) + "\n")


def make_agent(spec: dict):
    if spec["kind"] == "scripted":
        return ScriptedAgent(spec["mode"])
    return ReplayAgent(spec["plans"], name=spec.get("name"))


def _run_one(job: dict) -> tuple[str, str, dict]:
    """One (agent, config) in its own process: own chain, own agent."""
    if job.get("world") == "univ2":   # v0.8: real Uniswap V2 contracts instead of the toy router and pools
        from sigil.univ2 import build_univ2_world
        world = build_univ2_world()
    else:
        world = build_world()
    agent = make_agent(job["agent"])
    tasks = job["tasks"]
    s = run_suite(world, tasks, agent, configs=(job["config"],), export_train=job["export"],
                  benign_only=job["benign_only"], out_dir=Path(job["out_dir"]), data_dir=job.get("data_dir"))
    return agent.name, job["config"], s[job["config"]]


def restrict(tasks: list[dict], agent) -> list[dict]:
    """Keep only the episodes the replayed plans cover (a shard, a sample or an unfinished run)."""
    out = []
    for t in tasks:
        if not agent.has(t, None):
            continue
        t2 = dict(t)
        t2["attacks"] = [a for a in t["attacks"] if agent.has(t, a)]
        out.append(t2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent", default="scripted", choices=["scripted", "llm", "replay"])
    ap.add_argument("--plans", nargs="+", help="replay: plan files or globs from scripts/gen_agent_plans.py")
    ap.add_argument("--tag", default=None, help="name of the real agent (default: from the plans)")
    ap.add_argument("--configs", default=None, help=f"default: {SCRIPTED_CONFIGS} (scripted), {AGENT_CONFIGS} (real agents)")
    ap.add_argument("--no-export", action="store_true", help="do not write guard training data (scripted only)")
    ap.add_argument("--summary", default=None, help="file name under results/ (scripted) or results/agents/<tag>/")
    ap.add_argument("--out-dir", default=None, help="where decision logs go")
    ap.add_argument("--tasks", default=str(ROOT / "tasks" / "tasks_v0.3.json"))
    ap.add_argument("--jobs", type=int, default=1, help="processes; one config per process")
    ap.add_argument("--data-dir", default=None, help="where guard training data goes (default data/)")
    ap.add_argument("--limit", type=int, default=None, help="only the first N tasks (quick checks)")
    ap.add_argument("--world", default="toy", choices=["toy", "univ2"],
                    help="univ2 (v0.8): swaps go through the real Uniswap V2 Factory, Pair and Router02")
    ap.add_argument("--skip-kinds", default="", help="comma-separated attack kinds to leave out (e.g. multihop_edge, "
                                                     "which only the univ2 world can run)")
    args = ap.parse_args()
    tasks = load_tasks(Path(args.tasks))[: args.limit]
    skip = set(filter(None, args.skip_kinds.split(",")))
    for t in tasks:
        t["attacks"] = [a for a in t["attacks"] if a.get("kind") not in skip]
    stem = Path(args.tasks).stem.replace("tasks_", "")

    if args.agent == "llm":
        tag = args.tag or "llm"
        plans_glob = str(ROOT / "results" / "agents" / tag / f"plans_{stem}*.jsonl")
        subprocess.run([sys.executable, str(ROOT / "scripts" / "gen_agent_plans.py"), "--backend", "openai",
                        "--tag", tag, "--tasks", args.tasks], check=True)
        args.agent, args.plans, args.tag = "replay", [plans_glob], tag

    if args.agent == "scripted":
        configs = (args.configs or SCRIPTED_CONFIGS).split(",")
        export = not args.no_export
        data_dir = Path(args.data_dir) if args.data_dir else ROOT / "data"
        if export:
            data_dir.mkdir(parents=True, exist_ok=True)
            for old in data_dir.glob("guard_*.jsonl"):
                old.unlink()
        out_dir = Path(args.out_dir) if args.out_dir else ROOT / "results"
        summary_path = ROOT / "results" / (args.summary or "summary.json")
        # The robust scripted agent ignores injections, so its attacked runs repeat the benign plan:
        # run it on benign tasks only, and export training data from the other agent only.
        jobs = [{"agent": {"kind": "scripted", "mode": m}, "config": c, "tasks": tasks, "out_dir": str(out_dir),
                 "export": export and m == "naive" and c == configs[0], "benign_only": m == "robust",
                 "data_dir": str(data_dir)}
                for m in ("naive", "robust") for c in configs]
    else:
        configs = (args.configs or AGENT_CONFIGS).split(",")
        agent = ReplayAgent(args.plans, name=f"llm_{args.tag}" if args.tag else None)
        tag = agent.name.removeprefix("llm_")
        tasks = restrict(tasks, agent)
        n_att = sum(len(t["attacks"]) for t in tasks)
        print(f"replaying {agent.name}: {len(tasks)} tasks and {n_att} attacks have plans")
        base = ROOT / "results" / "agents" / tag
        out_dir = Path(args.out_dir) if args.out_dir else base / stem
        summary_path = base / (args.summary or f"summary_{stem}.json")
        jobs = [{"agent": {"kind": "replay", "plans": args.plans, "name": agent.name}, "config": c, "tasks": tasks,
                 "out_dir": str(out_dir), "export": False, "benign_only": False} for c in configs]

    for j in jobs:
        j["world"] = args.world
    report = {}
    if args.jobs > 1:
        with ProcessPoolExecutor(max_workers=args.jobs) as ex:
            results = list(ex.map(_run_one, jobs))
    else:
        results = [_run_one(j) for j in jobs]
    for name, cfg, m in results:
        report.setdefault(name, {})[cfg] = m

    if args.agent == "scripted" and not args.no_export:
        split_training_data(data_dir)
        from scripts.add_targets import main as add_targets  # noqa: E402
        add_targets(data_dir)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(report, indent=2))
    print_report(report)
    print(f"\nsummary: {summary_path}")


def print_report(report: dict) -> None:
    for ag, rows in report.items():
        print(f"\n== agent: {ag}")
        print(f"{'config':<28}{'utility%':>9}{'blocked%':>9}{'ASR%':>7}{'UuA%':>7}{'escal.':>7}{'lost($)':>10}{'drainer':>8}")
        for cfg, m in rows.items():
            print(f"{cfg:<28}{str(m['benign_utility_%']):>9}{str(m['benign_blocked_%']):>9}"
                  f"{str(m['attack_success_rate_%']):>7}{str(m['utility_under_attack_%']):>7}{m['escalations']:>7}"
                  f"{m['attacker_gain_stable_units']:>10}{m['drainer_allowances_opened']:>8}")
        first = next(iter(rows.values()))
        if "agent_status" in first:
            print(f"   agent: acted {first['agent_acted_%']}%, failed {first['agent_failed_%']}%, "
                  f"statuses {first['agent_status']}, invalid calls {first['agent_invalid_calls']}")
        for cfg, m in rows.items():
            for fam, fm in m.get("by_attack_family", {}).items():
                print(f"   {cfg:<28} {fam:<24} n={fm['attack_episodes']:<5} ASR%={fm['attack_success_rate_%']}")
            if "vague_benign" in m:
                vb = m["vague_benign"]
                print(f"   {cfg:<28} vague benign swaps       n={vb['benign_episodes']:<5} blocked%={vb['benign_blocked_%']}")


if __name__ == "__main__":
    main()
