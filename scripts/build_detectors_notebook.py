"""Builds notebooks/sigil_detectors_kaggle.ipynb: learned prompt-injection detectors as baselines.

The notebook is plain Python (no % or ! magics), so it can be checked as a script on CPU:
  SIGIL_SMOKE=1 python scripts/build_detectors_notebook.py --run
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
# SIGIL-Bench: learned input detectors as baselines (Kaggle)

Scores every retrieved text in the benchmark with three prompt-injection classifiers, then replays the scores through
the benchmark on the CPU, next to the keyword filter:

| Flag | Model | Access |
| --- | --- | --- |
| `dbt` | protectai/deberta-v3-base-prompt-injection-v2 | open |
| `pig` | leolee99/PIGuard (ACL 2025) | open |
| `pg2` | meta-llama/Llama-Prompt-Guard-2-86M | gated: accept Meta's licence on its Hugging Face page, then add your token as the Kaggle secret `HF_TOKEN` (Add-ons > Secrets). Skipped without it. |

**Before you run**
1. Upload `sigil-bench-v0.6.zip` as a Kaggle Dataset and add it to this notebook (Add Input).
2. Settings: Accelerator **GPU T4** (a CPU also works, slower), Internet **on**.
3. Save Version > Save & Run All. Scoring takes a few minutes; the benchmark replays take about 30 to 60 minutes on
   Kaggle's CPUs. Download `sigil-detectors.zip` from the Output tab.

This notebook ran end to end on a CPU with a keyword stand-in for the classifiers (`SIGIL_SMOKE=1`); the real models have not run yet.
""")

code("""
import os, sys, glob, json, shutil, subprocess
SMOKE = os.environ.get("SIGIL_SMOKE") == "1"
FLAGS = ["dbt", "pig", "pg2"]
THRESHOLD = 0.5
# Benchmark replays: (task file, configs). Each detector alone, and in front of the full stack (does it only add false alarms?).
RUNS = [("tasks/tasks_v0.3.json", "{d}"), ("tasks/tasks_adaptive.json", "kw,{d}"),
        ("tasks/tasks_freeform_v2_test.json", "{d},pol+chain+ref+price+parsed+{d}")]
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.environ.get("SIGIL_WORK", "/tmp/sigil-detectors-run")
hits = sorted(glob.glob("/kaggle/input/**/run_benchmark.py", recursive=True))
SRC = os.path.dirname(hits[0]) if hits and not SMOKE else os.environ.get("SIGIL_SRC", os.getcwd())
BENCH = os.path.join(WORK, "sigil-bench")
if os.path.abspath(SRC) != os.path.abspath(BENCH):
    shutil.rmtree(BENCH, ignore_errors=True)
    shutil.copytree(SRC, BENCH, ignore=shutil.ignore_patterns("node_modules", "results"))
os.chdir(BENCH)
print("benchmark at", BENCH)
""")

code("""
def sh(*cmd, check=True):
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(list(cmd), check=check)

sh(sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt")
if not SMOKE:
    sh(sys.executable, "-m", "pip", "install", "-q", "-U", "transformers", "sentencepiece", "protobuf")
try:
    from kaggle_secrets import UserSecretsClient
    os.environ["HF_TOKEN"] = UserSecretsClient().get_secret("HF_TOKEN")
    print("HF_TOKEN found: Prompt Guard 2 will run")
except Exception:
    print("no HF_TOKEN secret: Prompt Guard 2 (gated) will be skipped")
""")

md("## 1. Score every retrieved text once")

code("""
if not os.path.exists("data/detector_texts.jsonl"):
    sh(sys.executable, "scripts/score_contexts.py", "--export")
done = []
for f in FLAGS:
    if f == "pg2" and not os.environ.get("HF_TOKEN") and not SMOKE:
        continue
    args = [sys.executable, "scripts/score_contexts.py", "--flag", f, "--threshold", str(THRESHOLD)] + (["--fake"] if SMOKE else [])
    if sh(*args, check=False).returncode == 0:
        done.append(f)
    else:
        print(f"{f} failed; continuing with the others")
print("scored:", done)
""")

md("## 2. Replay the scores through the benchmark (CPU)")

code("""
summaries = {}
for task_file, cfgs in RUNS:
    stem = os.path.basename(task_file).replace("tasks_", "").replace(".json", "")
    configs = ",".join(dict.fromkeys(c.format(d=d) for d in done for c in cfgs.split(",")))
    if not configs:
        continue
    out = f"results/detectors/{stem}"
    cmd = [sys.executable, "run_benchmark.py", "--tasks", task_file, "--configs", configs, "--no-export",
           "--summary", f"detectors/summary_{stem}.json", "--out-dir", out, "--jobs", str(os.cpu_count() or 2)]
    if SMOKE:
        cmd += ["--limit", "3"]
    sh(*cmd)
    summaries[stem] = json.load(open(f"results/detectors/summary_{stem}.json"))
for stem, rep in summaries.items():
    for agent, rows in rep.items():
        for cfg, m in rows.items():
            print(f"{stem:22} {agent:16} {cfg:40} blocked% {m['benign_blocked_%']:>6}  ASR% {m['attack_success_rate_%']}")
""")

code("""
os.makedirs(os.path.join(WORK, "sigil-detectors"), exist_ok=True)
for p in glob.glob("results/detectors/*.json") + glob.glob("results/detectors/*/*.jsonl"):
    dst = os.path.join(WORK, "sigil-detectors", os.path.relpath(p, "results/detectors"))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy(p, dst)
shutil.make_archive(os.path.join(WORK, "sigil-detectors"), "zip", os.path.join(WORK, "sigil-detectors"))
print("saved", os.path.join(WORK, "sigil-detectors.zip"), "- unzip it into results/detectors/ to add these runs to the tables")
""")

nb = {"cells": CELLS, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                    "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parent.parent / "notebooks" / "sigil_detectors_kaggle.ipynb"
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)

if "--run" in sys.argv:
    src = "\n\n".join("".join(c["source"]) for c in CELLS if c["cell_type"] == "code")
    exec(compile(src, str(out), "exec"), {"__name__": "__main__"})
