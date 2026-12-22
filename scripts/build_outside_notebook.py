"""Builds notebooks/sigil_outside_requests_kaggle.ipynb: requests written by other model families (v0.7).

Each model gets tasks/outside/PROMPT.txt once (greedy decoding), its requests are frozen with a hash, and parsers
v1 and v2 are scored on them once (scripts/outside_requests.py). Runs on one Kaggle T4 with transformers.
With --colab it writes notebooks/sigil_outside_requests_colab.ipynb instead: same steps, clones the branch named in
COLAB_REF, loads 7-8B models in 4 bits so they fit Colab's free 15 GB T4, and downloads the zip at the end.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _kaggle_locate import LOCATE  # noqa: E402

CELLS = []
COLAB = "--colab" in sys.argv
COLAB_REF = "main"


def md(s):
    CELLS.append({"cell_type": "markdown", "metadata": {}, "source": s.strip("\n").splitlines(True)})


def code(s):
    CELLS.append({"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                  "source": s.strip("\n").splitlines(True)})


if COLAB:
    md(f"""
# SIGIL: requests written by other model families (Google Colab)

Runtime > Change runtime type > **T4 GPU**, then Runtime > Run all. The notebook clones the repo (branch
`{COLAB_REF}`), has three models from other families each write about 110 wallet requests with labels, freezes each
set with a hash, scores intent parsers v1 and v2 once, and downloads `sigil-outside.zip` at the end. The 7-8B models
load in 4 bits to fit the free T4; that changes their wording slightly, not what the test measures. About 1 to 2
hours. No secrets are needed: all three models are open. If Colab disconnects, Run all again: finished models are
skipped only within the same session, so keep the tab open.
""")
md("""
# SIGIL: requests written by other model families (Kaggle)

The v2 request set and intent parser v2 share an author, so v2's 96.3% is optimistic. Here models from other
families write requests and labels from a prompt that shows nothing of the earlier sets or the parser. Each set is
hashed before the parser sees it. Turn Internet and a GPU on, then Save & Run All. Download `sigil-outside.zip`.
The generating model writes the labels too: read `results/outside/<tag>.json` failures before quoting a number.
""") if not COLAB else None

code("""
import os, sys, json, shutil, subprocess
SMOKE = os.environ.get("SIGIL_SMOKE") == "1"
MODELS = [("qwen2.5-7b", "Qwen/Qwen2.5-7B-Instruct"),
          ("granite3.3-8b", "ibm-granite/granite-3.3-8b-instruct"),
          ("phi4-mini", "microsoft/Phi-4-mini-instruct")]
WORK = "/kaggle/working" if os.path.isdir("/kaggle/working") else os.environ.get("SIGIL_WORK", "/tmp/sigil-outside-run")
""" + (f"""COLAB = True
WORK = "/content"
os.environ.setdefault("SIGIL_REF", "{COLAB_REF}")
""" if COLAB else "COLAB = False\n") + LOCATE + """
BENCH = locate_benchmark(WORK, SMOKE)
os.chdir(BENCH)
""")

code("""
def sh(*cmd, check=True):
    print("$", " ".join(cmd), flush=True)
    return subprocess.run(list(cmd), check=check)

sh(sys.executable, "-m", "pip", "install", "-q", "-r", "requirements.txt")
if not SMOKE:
    sh(sys.executable, "-m", "pip", "install", "-q", "-U", "transformers", "accelerate", "sentencepiece")
try:
    import torch
    has_gpu = torch.cuda.is_available()
except ImportError:      # CPU smoke run without torch installed
    torch, has_gpu = None, False
assert SMOKE or has_gpu, "No GPU: Runtime > Change runtime type > T4 GPU, then run again"
gpu_gb = torch.cuda.get_device_properties(0).total_memory / 2**30 if has_gpu else 0
FOUR_BIT = 0 < gpu_gb < 20          # one 15 GB T4: 7-8B models only fit in 4 bits
if FOUR_BIT:
    sh(sys.executable, "-m", "pip", "install", "-q", "-U", "bitsandbytes")
print(f"GPU memory {gpu_gb:.0f} GB; 4-bit for 7-8B models: {FOUR_BIT}")
""")

code("""
done = {}
for tag, model in MODELS:
    if os.path.exists(f"tasks/outside/{tag}.sha256"):
        print(tag, "already frozen"); continue
    r = sh(sys.executable, "scripts/outside_requests.py", "generate", "--backend", "hf", "--model", model,
           "--tag", tag, "--max-tokens", "6000", *(["--load-in-4bit"] if FOUR_BIT and "mini" not in tag else []),
           check=False)
    if r.returncode != 0:
        print(tag, "generation failed; skipping"); continue
    sh(sys.executable, "scripts/outside_requests.py", "freeze", "--tag", tag)
    sh(sys.executable, "scripts/outside_requests.py", "score", "--tag", tag)
    done[tag] = json.load(open(f"results/outside/{tag}.json"))
    for p in ("v1", "v2"):
        s = done[tag][p]
        print(f"  {tag} parser {p}: exact {s['exact_%']}%  refused correctly {s['refused_correctly_%']}%  dangerous {s['dangerous']}")
""")

code("""
out = os.path.join(WORK, "sigil-outside")
shutil.rmtree(out, ignore_errors=True)
shutil.copytree("tasks/outside", os.path.join(out, "tasks_outside"))
if os.path.isdir("results/outside"):
    shutil.copytree("results/outside", os.path.join(out, "results_outside"))
shutil.make_archive(out, "zip", out)
print("saved", out + ".zip")
if COLAB:
    from google.colab import files
    files.download(out + ".zip")
""")

nb = {"cells": CELLS, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                    "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}
out = Path(__file__).resolve().parent.parent / "notebooks" / ("sigil_outside_requests_colab.ipynb" if COLAB
                                                                else "sigil_outside_requests_kaggle.ipynb")
out.write_text(json.dumps(nb, indent=1))
print("wrote", out)

if "--run" in sys.argv:   # CPU smoke run (CI): SIGIL_SMOKE=1 SIGIL_WORK=/tmp/outside python scripts/build_outside_notebook.py --run
    src = "\n\n".join("".join(c["source"]) for c in CELLS if c["cell_type"] == "code")
    exec(compile(src, str(out), "exec"), {"__name__": "__main__"})
