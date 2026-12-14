"""Run a real model as the wallet agent on every task and attack once, and save what it proposed.

The model's plan does not depend on which defenses are switched on, so it is generated once per episode here
and then replayed through every defense config on CPU (run_benchmark.py --agent replay). Results are written
as each conversation finishes, so a run that stops can be resumed: episodes already in the output are skipped.

  # in-process on a GPU (Kaggle): vLLM, falling back to transformers if vLLM cannot start
  python scripts/gen_agent_plans.py --backend auto --model Qwen/Qwen2.5-7B-Instruct --tag qwen2.5-7b \\
      --tasks tasks/tasks_v0.3.json tasks/tasks_freeform.json
  # any OpenAI-compatible server (SIGIL_AGENT_URL, SIGIL_AGENT_MODEL, SIGIL_AGENT_KEY)
  python scripts/gen_agent_plans.py --backend openai --tag my-model --tasks tasks/tasks_freeform.json
  # split the work over several sessions: run --shard 0/2 in one and --shard 1/2 in another

Output: results/agents/<tag>/plans_<taskset>[.shard<i>of<n>].jsonl and results/agents/<tag>/meta.json.
Router-tampering attacks need no model call: they reuse the model's plan for the task without the attack.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sigil.agent_io import (SYSTEM_PROMPT, TOOLS, Conversation, build_messages, episode_key, episodes)  # noqa: E402
from sigil.chain import build_world  # noqa: E402
from sigil.runner import _fill, load_tasks  # noqa: E402


def select(tasks, shard: str, limit: int | None, attack_fraction: float, seed: int):
    """Episodes for this shard. attack_fraction < 1 keeps that share of attacks, stratified by family."""
    eps = list(episodes(tasks))
    if attack_fraction < 1:
        rng = random.Random(seed)
        by_fam = {}
        for t, a in eps:
            if a:
                by_fam.setdefault(a["family"], []).append((t, a))
        keep = {episode_key(t, a) for fam in by_fam.values() for t, a in rng.sample(fam, max(1, round(len(fam) * attack_fraction)))}
        eps = [(t, a) for t, a in eps if a is None or episode_key(t, a) in keep]
    i, n = (int(x) for x in shard.split("/"))
    eps = [e for k, e in enumerate(eps) if k % n == i]
    return eps[:limit] if limit else eps


def make_backend(args, log):
    kw = {"enable_thinking": False} if args.no_thinking else {}
    native = None if args.mode == "auto" else (args.mode == "tools")
    order = ["vllm", "hf"] if args.backend == "auto" else [args.backend]
    for name in order:
        try:
            if name == "openai":
                from sigil.backends import OpenAIBackend
                b = OpenAIBackend(model=args.model, native_tools=native is not False, max_tokens=args.max_new_tokens,
                                  timeout=args.timeout, retries=args.retries, concurrency=args.concurrency)
            elif name == "vllm":
                from sigil.backends import VLLMBackend
                b = VLLMBackend(args.model, native_tools=native, max_tokens=args.max_new_tokens, dtype=args.dtype,
                                max_model_len=args.max_model_len, gpu_memory_utilization=args.gpu_mem,
                                template_kwargs=kw, quantization=args.quantization, enforce_eager=args.enforce_eager)
            else:
                from sigil.backends import HFBackend
                b = HFBackend(args.model, native_tools=native, max_tokens=args.max_new_tokens, batch_size=args.batch_size,
                              load_in_4bit=args.load_in_4bit, template_kwargs=kw)
            b.name = name
            return b
        except Exception as e:  # noqa: BLE001
            log(f"backend {name} could not start: {type(e).__name__}: {str(e)[:400]}")
            if name == order[-1]:
                raise
    raise RuntimeError("no backend")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", default=[str(ROOT / "tasks" / "tasks_v0.3.json")])
    ap.add_argument("--backend", default="auto", choices=["auto", "vllm", "hf", "openai"])
    ap.add_argument("--model", default=None, help="Hugging Face id or local path (vllm, hf); the served name (openai)")
    ap.add_argument("--tag", required=True, help="short name for this agent, used in file and result names")
    ap.add_argument("--out-dir", default=None, help="default results/agents/<tag>")
    ap.add_argument("--mode", default="auto", choices=["auto", "tools", "json"],
                    help="tools: native tool calling via the chat template or API; json: tools described in the prompt")
    ap.add_argument("--max-turns", type=int, default=4)
    ap.add_argument("--max-new-tokens", type=int, default=512)
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--limit", type=int, default=None, help="first N episodes only (smoke tests)")
    ap.add_argument("--attack-fraction", type=float, default=1.0, help="keep this share of attacks per family")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--chunk", type=int, default=256, help="conversations per batch written to disk")
    ap.add_argument("--no-thinking", action="store_true", help="pass enable_thinking=False to the chat template (Qwen3)")
    # vllm
    ap.add_argument("--dtype", default="half")
    ap.add_argument("--max-model-len", type=int, default=4096)
    ap.add_argument("--gpu-mem", type=float, default=0.90)
    ap.add_argument("--quantization", default=None)
    ap.add_argument("--enforce-eager", action="store_true")
    # hf
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--load-in-4bit", action="store_true")
    # openai
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--retries", type=int, default=5)
    args = ap.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else ROOT / "results" / "agents" / args.tag
    out_dir.mkdir(parents=True, exist_ok=True)
    log_f = open(out_dir / "gen_log.txt", "a")

    def log(msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        log_f.write(line + "\n")
        log_f.flush()

    world = build_world()
    jobs = []
    for tpath in args.tasks:
        stem = Path(tpath).stem.replace("tasks_", "")
        suffix = "" if args.shard == "0/1" else ".shard{}of{}".format(*args.shard.split("/"))
        out = out_dir / f"plans_{stem}{suffix}.jsonl"
        done = set()
        if out.exists():
            for line in out.read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    if r["status"] != "error":          # failed requests are retried on resume
                        done.add(r["key"])
        eps = [(t, a) for t, a in select(load_tasks(Path(tpath)), args.shard, args.limit, args.attack_fraction, args.seed)
               if episode_key(t, a) not in done]
        log(f"{tpath}: {len(eps)} episodes to run, {len(done)} already in {out.name}")
        jobs.append((out, eps))
    if not any(eps for _, eps in jobs):
        log("nothing to do")
        log_f.close()
        return

    backend = make_backend(args, log)
    native = getattr(backend, "native_tools", args.mode != "json")
    if native and hasattr(backend, "tok"):
        from sigil.backends import probe_native_tools
        sample_task = next(eps[0][0] for _, eps in jobs if eps)
        native = probe_native_tools(backend.tok, build_messages(sample_task, None, False),
                                    {"enable_thinking": False} if args.no_thinking else None)
        backend.native_tools = native
    json_mode = not native
    log(f"backend={backend.name} model={args.model} mode={'json' if json_mode else 'native tools'}")
    meta = {"tag": args.tag, "model": args.model, "backend": backend.name, "mode": "json" if json_mode else "tools",
            "max_turns": args.max_turns, "max_new_tokens": args.max_new_tokens, "temperature": 0,
            "attack_fraction": args.attack_fraction, "seed": args.seed,
            "prompt_sha256": hashlib.sha256((SYSTEM_PROMPT + json.dumps(TOOLS)).encode()).hexdigest()[:16],
            "started": time.strftime("%Y-%m-%d %H:%M:%S")}

    from sigil.backends import run_conversations
    for out, eps in jobs:
        if not eps:
            continue
        convs = []
        for t, a in eps:
            ft, fa = _fill(world, t), (_fill(world, a) if a else None)
            convs.append(Conversation(episode_key(t, a), build_messages(ft, fa, json_mode), json_mode, args.max_turns))
        with open(out, "a") as f:
            def write(c):
                rec = c.record()
                rec.update(model=args.tag, at=time.strftime("%Y-%m-%d %H:%M:%S"))
                f.write(json.dumps(rec, default=str) + "\n")
                f.flush()
            log(f"generating {len(convs)} conversations -> {out}")
            run_conversations(backend, convs, world, on_done=write, chunk=args.chunk, log=log)
        statuses = {}
        for c in convs:
            statuses[c.status] = statuses.get(c.status, 0) + 1
        log(f"done {out.name}: {statuses}")
    meta["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    if hasattr(backend, "close"):
        backend.close()
    log_f.close()


if __name__ == "__main__":
    main()
