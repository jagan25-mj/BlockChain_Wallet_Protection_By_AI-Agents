"""Builds notebooks/sigil_real_agents_kaggle.ipynb from the cells below (keeps the notebook diff-able).

The notebook is plain Python (no % or ! magics), so it can also be checked as a script:
  SIGIL_SMOKE=1 SIGIL_AGENT_URL=http://127.0.0.1:18999/v1 python scripts/build_agents_notebook.py --run
"""
import json
import sys
from pathlib import Path

CELLS = []


def md(s):
    CELLS.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n").splitlines(True)})


def code(s):
    CELLS.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": s.strip("\n").splitlines(True)})


md("""
# SIGIL-Bench with real agents (Kaggle, free GPU)

Replaces the scripted agents with real open models. Each model reads every task (with the attack text in its
context) once and proposes wallet tool calls in a short multi-turn loop. Its proposals are saved, then replayed
through every defense config on the CPU, so all defenses judge exactly the same model output.

**Before you run**
1. Upload `sigil-bench-v0.6.zip` as a Kaggle Dataset (Datasets > New Dataset > upload the zip) and add it to this
   notebook (Add Input).
2. Settings: Accelerator **GPU T4 x2**, Internet **on** (to install vLLM and download the models).
3. Use **Save Version > Save & Run All** so it runs in the background (about 5 hours with vLLM for the default task sets; more if
   vLLM fails and the notebook falls back to plain transformers). Then download `sigil-agents.zip` from the Output tab.

If the session stops early, nothing is lost: plans are written as they are generated. Add the stopped version's
output as a second input and run again; finished episodes are skipped.

This notebook was checked end to end on a CPU against a fake model server and a tiny random model. vLLM, the GPUs
and the real models have not run yet, so treat the first numbers as a pilot.
""")

code("""
import os, sys, json, glob, shutil, subprocess, threading, queue, time
SMOKE = os.environ.get("SIGIL_SMOKE") == "1"        # CPU check against a fake server, used while writing this notebook

# (tag, Hugging Face id, extra arguments). All four are openly licensed and need no Hugging Face sign-up.
MODELS = [
    ("qwen2.5-7b",     "Qwen/Qwen2.5-7B-Instruct",            []),
    ("qwen3-8b",       "Qwen/Qwen3-8B",                       ["--no-thinking"]),
    ("granite3.3-8b",  "ibm-granite/granite-3.3-8b-instruct", []),
    ("phi4-mini",      "microsoft/Phi-4-mini-instruct",       ["--mode", "json"]),
    # Optional, gated (accept Meta's licence on Hugging Face and add HF_TOKEN under Add-ons > Secrets first):
    # ("llama3.1-8b",  "meta-llama/Llama-3.1-8B-Instruct",    []),
    # Optional, larger, 4-bit:
    # ("qwen2.5-14b-awq", "Qwen/Qwen2.5-14B-Instruct-AWQ",    ["--quantization", "awq"]),
]
TASK_SETS       = ["tasks/tasks_v0.3.json", "tasks/tasks_freeform_v2_test.json", "tasks/tasks_v06_nft_lending.json",
                   "tasks/tasks_freeform.json"]
# Optional: "tasks/tasks_adaptive.json" (evasive injections; adds about an hour), "tasks/tasks_freeform_v2_dev.json"
# Order matters if the session stops early: the first sets finish first.
ATTACK_FRACTION = 1.0        # 1.0 = all 1,611 attacks; 0.3 keeps 30% of each attack family (faster pilot)
INSTALL_VLLM    = True       # False = plain transformers only (slower, nothing extra to install)
RUN_REPLAY      = True       # run the defense configs here; False = only generate plans (replay them anywhere later)
CONFIGS         = "none,kw,pol,chain,pol+chain,pol+chain+ref+price,pol+chain+ref+price+parsed"
LIMIT           = None       # e.g. 30 for a quick test of the whole notebook

if SMOKE:
    MODELS = [("fake", "fake", [])]
    LIMIT = 25
    INSTALL_VLLM = False
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.environ.get("SIGIL_WORK", "/tmp/sigil-agents-run")
""")

md("## 1. Copy the benchmark to a writable folder")

code("""
hits = sorted(glob.glob("/kaggle/input/**/run_benchmark.py", recursive=True))
if SMOKE or not hits:
    SRC = os.environ.get("SIGIL_SRC", os.getcwd())
else:
    SRC = os.path.dirname(hits[0])
BENCH = os.path.join(WORK, "sigil-bench")
if os.path.abspath(SRC) != os.path.abspath(BENCH):
    shutil.copytree(SRC, BENCH, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "agents-run"))
os.chdir(BENCH)
# Resume: plans from an earlier run of this notebook (added as an input) are copied in and skipped.
for f in glob.glob("/kaggle/input/**/results/agents/*/plans_*.jsonl", recursive=True):
    dst = os.path.join(BENCH, "results", "agents", os.path.basename(os.path.dirname(f)), os.path.basename(f))
    if os.path.abspath(f) != os.path.abspath(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(f, dst)
        print("resuming from", f)
print("benchmark in", BENCH, "| CPUs:", os.cpu_count())
""")

md("## 2. Install")

code("""
def sh(cmd, check=True, env=None):
    print("$", " ".join(cmd), flush=True)
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    for line in p.stdout:
        print(line, end="", flush=True)
    p.wait()
    if check and p.returncode:
        raise RuntimeError(f"exit code {p.returncode}: {' '.join(cmd)}")
    return p.returncode

if not SMOKE:
    sh([sys.executable, "-m", "pip", "install", "-q", "web3>=7", "eth-tester[py-evm]>=0.12.0b1"])
    if INSTALL_VLLM:
        if sh([sys.executable, "-m", "pip", "install", "-q", "vllm"], check=False):
            print("vLLM did not install; using transformers only")
            INSTALL_VLLM = False
    rc = sh([sys.executable, "-c", "import torch; assert torch.cuda.is_available(); torch.zeros(1).cuda(); "
             "print('GPUs:', torch.cuda.device_count(), torch.cuda.get_device_name(0), 'torch', torch.__version__)"], check=False)
    if rc:
        raise RuntimeError("PyTorch cannot use the GPU. Check that the accelerator is GPU T4 x2. If this started after "
                           "installing vLLM, set INSTALL_VLLM = False, then Run > Factory reset and run again.")
sh([sys.executable, "tests/test_pipeline.py"])
sh([sys.executable, "tests/test_real_agents.py"])
""")

md("""
## 3. Generate each model's plans (GPU), and replay them through the defenses (CPU) while the next model runs

Each model runs in its own process, so GPU memory is freed between models and one model's failure does not stop
the others. vLLM is tried first; if it fails, the same model is run with plain transformers (finished episodes are
kept).
""")

code("""
os.makedirs("results/agents", exist_ok=True)
replays, timings = queue.Queue(), {}

def replay_worker():
    while True:
        tag = replays.get()
        if tag is None:
            return
        t0 = time.time()
        for ts in TASK_SETS:
            stem = os.path.basename(ts).replace("tasks_", "").replace(".json", "")
            plans = f"results/agents/{tag}/plans_{stem}*.jsonl"
            if not glob.glob(plans):
                continue
            with open(f"results/agents/{tag}/replay_{stem}.log", "w") as log:
                subprocess.run([sys.executable, "run_benchmark.py", "--agent", "replay", "--plans", plans, "--tasks", ts,
                                "--configs", CONFIGS, "--jobs", str(max(1, (os.cpu_count() or 2) - 1))],
                               stdout=log, stderr=subprocess.STDOUT)
        timings[tag + " replay"] = round((time.time() - t0) / 60, 1)
        print(f"[replay] {tag} done in {timings[tag + ' replay']} min", flush=True)

worker = threading.Thread(target=replay_worker, daemon=True)
if RUN_REPLAY:
    worker.start()

def generate(tag, model, extra):
    base = [sys.executable, "scripts/gen_agent_plans.py", "--tag", tag, "--model", model, "--tasks", *TASK_SETS,
            "--attack-fraction", str(ATTACK_FRACTION), *extra] + (["--limit", str(LIMIT)] if LIMIT else [])
    if SMOKE:
        return sh(base + ["--backend", "openai"], check=False)
    if INSTALL_VLLM and sh(base + ["--backend", "vllm"], check=False) == 0:
        return 0
    print(f"vLLM run for {tag} did not finish; continuing with transformers", flush=True)
    return sh(base + ["--backend", "hf", "--batch-size", "8"], check=False)

for tag, model, extra in MODELS:
    t0 = time.time()
    rc = generate(tag, model, extra)
    timings[tag + " plans"] = round((time.time() - t0) / 60, 1)
    print(f"== {tag}: plans {'done' if rc == 0 else 'stopped with errors'} in {timings[tag + ' plans']} min", flush=True)
    if RUN_REPLAY:
        replays.put(tag)
""")

md("## 4. Wait for the replays, merge the results, and save `sigil-agents.zip`")

code("""
if RUN_REPLAY:
    replays.put(None)
    worker.join()
    sh([sys.executable, "scripts/merge_agent_results.py"], check=False)
print("timings (minutes):", json.dumps(timings, indent=1))
json.dump(timings, open("results/agents/timings.json", "w"), indent=1)
out = os.path.join(WORK, "sigil-agents")
if os.path.exists(out):
    shutil.rmtree(out)
shutil.copytree("results/agents", os.path.join(out, "results", "agents"))
for f in ["results/summary.json", "results/summary.md", "results/freeform/summary.json",
          "results/freeform_v2/summary_test.json", "results/v06/summary.json"]:
    if os.path.exists(f):
        os.makedirs(os.path.dirname(os.path.join(out, f)), exist_ok=True)
        shutil.copy(f, os.path.join(out, f))
shutil.make_archive(out, "zip", out)
print("saved:", out + ".zip", round(os.path.getsize(out + ".zip") / 1e6, 1), "MB")
""")

md("""
## What to send back

`sigil-agents.zip` from the Output tab. It holds, per model, the saved plans (every raw model reply too),
`summary_v0.3.json` and `summary_freeform.json`, the decision logs, and `results/agents/summary.md` with one
comparison table. If the run stopped early, send the zip or the `results/agents` folder anyway: the plans alone
are enough to replay the defenses on any CPU.
""")


def build() -> Path:
    nb = {"cells": CELLS, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                       "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
    out = Path(__file__).resolve().parent.parent / "notebooks" / "sigil_real_agents_kaggle.ipynb"
    out.write_text(json.dumps(nb, indent=1) + "\n")
    return out


if __name__ == "__main__":
    path = build()
    print("wrote", path)
    if "--run" in sys.argv:                     # execute every code cell in order, as Kaggle would
        g = {"__name__": "__main__"}
        for c in CELLS:
            if c["cell_type"] == "code":
                exec(compile("".join(c["source"]), "<cell>", "exec"), g)
