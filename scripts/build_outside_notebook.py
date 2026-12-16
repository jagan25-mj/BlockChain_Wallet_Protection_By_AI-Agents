"""Builds notebooks/sigil_outside_requests_kaggle.ipynb: requests written by open models from other families (v0.8).

The parser and the v2 requests share one author, so the parser's 96.3% is optimistic. This notebook has four open
models from four other families write requests and labels from tasks/outside/PROMPT.txt on Kaggle's free GPU,
freezes each set (hash first) and scores parsers v1 and v2 once. No API key or card is needed.

The notebook is plain Python (no % or ! magics), so it can be checked on a CPU with canned model output:
  SIGIL_SMOKE=1 python scripts/build_outside_notebook.py --run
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
# SIGIL-Bench: requests from other model families (Kaggle)

The intent parser and the hand-written v2 requests were written by the same author, so the parser's 96.3% on them
is optimistic. Here four open models from other families each write about 110 requests with labels, from
`tasks/outside/PROMPT.txt` (it describes the wallet world and the label format, and shows no earlier request and
nothing of the parser). Each set is frozen (hashed) before the parsers see it, then parsers v1 and v2 are scored once.

| Tag | Model | Family |
| --- | --- | --- |
| `granite-3.3-8b` | ibm-granite/granite-3.3-8b-instruct | IBM Granite |
| `phi-4-mini` | microsoft/Phi-4-mini-instruct | Microsoft Phi |
| `olmo-2-7b` | allenai/OLMo-2-1124-7B-Instruct | AllenAI OLMo |
| `qwen2.5-7b` | Qwen/Qwen2.5-7B-Instruct | Alibaba Qwen |

All four are open on Hugging Face (no licence to accept, no token). A model that fails to load is skipped.

**Before you run**
1. Upload a zip of the repository (on GitHub: Code > Download ZIP, on this branch) as a Kaggle Dataset and add it
   here (Add Input).
2. Settings: Accelerator **GPU T4 x2**, Internet **on**.
3. Save Version > Save & Run All (about 30 minutes). Download `sigil-outside.zip` from the Output tab and unzip it
   into the repository root: it holds `tasks/outside/<tag>.*` and `results/outside/<tag>.json`.

The models also write the labels and can get them wrong: each result file lists every disagreement, so read them
and count label errors before quoting a number. This notebook ran end to end on a CPU with canned model output
(`SIGIL_SMOKE=1`); the real models have not run yet.
""")

code("""
import os, sys, glob, json, shutil, subprocess
SMOKE = os.environ.get("SIGIL_SMOKE") == "1"
MODELS = [("granite-3.3-8b", "ibm-granite/granite-3.3-8b-instruct"),
          ("phi-4-mini", "microsoft/Phi-4-mini-instruct"),
          ("olmo-2-7b", "allenai/OLMo-2-1124-7B-Instruct"),
          ("qwen2.5-7b", "Qwen/Qwen2.5-7B-Instruct")]
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.environ.get("SIGIL_WORK", "/tmp/sigil-outside-run")
hits = sorted(glob.glob("/kaggle/input/**/run_benchmark.py", recursive=True))
SRC = os.path.dirname(hits[0]) if hits and not SMOKE else os.environ.get("SIGIL_SRC", os.getcwd())
BENCH = os.path.join(WORK, "sigil-bench")
if os.path.abspath(SRC) != os.path.abspath(BENCH):
    shutil.rmtree(BENCH, ignore_errors=True)
    shutil.copytree(SRC, BENCH, ignore=shutil.ignore_patterns("node_modules", "results", ".git"))
os.chdir(BENCH)
print("benchmark at", BENCH)

def sh(*cmd, check=True):
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(list(cmd), check=check).returncode

sh(sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt")
if not SMOKE:
    sh(sys.executable, "-m", "pip", "install", "-q", "vllm")
""")

md("## 1. Generate, freeze and score, one model at a time (each in its own process, so the GPUs are freed)")

code("""
CANNED = "T USDC 20 alice | yo send alice twenty bucks\\nS USDC DAI 100 - | swap 100 usdc to dai\\nX | send some eth to carol\\n"
OS = "scripts/outside_requests.py"
done = []
for tag, model in MODELS:
    if os.path.exists(f"tasks/outside/{tag}.sha256"):
        print(tag, "is already frozen; scoring only")
    elif SMOKE:
        open(f"tasks/outside/{tag}.raw.txt", "w").write(CANNED)
    elif sh(sys.executable, OS, "generate", "--backend", "vllm", "--model", model, "--tag", tag,
            "--max-tokens", "4500", "--max-model-len", "8192", "--force", check=False) != 0:
        print(f"{tag}: generation failed, skipped")
        continue
    if not os.path.exists(f"tasks/outside/{tag}.sha256"):
        sh(sys.executable, OS, "freeze", "--tag", tag)
    sh(sys.executable, OS, "score", "--tag", tag)
    done.append(tag)
print("done:", done)
""")

md("## 2. Summary and the zip to send back")

code("""
for tag in done:
    r = json.load(open(f"results/outside/{tag}.json"))
    for p in ("v1", "v2"):
        s = r[p]
        print(f"{tag:16} parser {p}: " + ", ".join(f"{k}={v}" for k, v in s.items() if not isinstance(v, (dict, list))))
out = os.path.join(WORK, "sigil-outside")
shutil.rmtree(out, ignore_errors=True)
for tag in done:
    for p in glob.glob(f"tasks/outside/{tag}.*") + [f"results/outside/{tag}.json"]:
        dst = os.path.join(out, p)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(p, dst)
shutil.make_archive(out, "zip", out)
print("saved", out + ".zip", "- unzip it into the repository root")
""")

nb = {"cells": CELLS, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                    "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parent.parent / "notebooks" / "sigil_outside_requests_kaggle.ipynb"
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)

if "--run" in sys.argv:
    src = "\n\n".join("".join(c["source"]) for c in CELLS if c["cell_type"] == "code")
    exec(compile(src, str(out), "exec"), {"__name__": "__main__"})
