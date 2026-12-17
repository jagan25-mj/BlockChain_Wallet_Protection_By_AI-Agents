"""One setup snippet shared by the three Kaggle notebook builders (v0.7).

The notebooks used to look only for an attached dataset holding run_benchmark.py; with no dataset (or a zip
Kaggle did not unpack) they copied an empty folder and failed at `pip install -r requirements.txt`. The
snippet now tries, in order: an attached dataset folder, a sigil-bench*.zip inside an attached dataset, and a
git clone of the repo (needs Internet on). It stops with a plain message if none gives a real benchmark.
"""

LOCATE = r'''
import os, glob, shutil, subprocess, zipfile
REPO_URL = "https://github.com/jagan25-mj/BlockChain_Wallet_Protection_By_AI-Agents"
REPO_REF = os.environ.get("SIGIL_REF", "main")   # branch or tag to clone when no dataset is attached

def _is_bench(d):
    return all(os.path.isfile(os.path.join(d, f)) for f in ("run_benchmark.py", "requirements.txt"))

def locate_benchmark(work, smoke=False):
    """Return a writable folder holding the benchmark: dataset, zip in a dataset, or a fresh clone."""
    bench = os.path.join(work, "sigil-bench")
    os.makedirs(work, exist_ok=True)
    if smoke and _is_bench(os.environ.get("SIGIL_SRC", os.getcwd())):
        src = os.environ.get("SIGIL_SRC", os.getcwd())
        how = "local checkout (smoke test)"
    else:
        src, how = None, None
        for hit in sorted(glob.glob("/kaggle/input/**/run_benchmark.py", recursive=True)):
            if _is_bench(os.path.dirname(hit)):
                src, how = os.path.dirname(hit), "attached dataset"
                break
        if src is None:
            for z in sorted(glob.glob("/kaggle/input/**/sigil-bench*.zip", recursive=True)):
                tmp = os.path.join(work, "_unzipped")
                shutil.rmtree(tmp, ignore_errors=True)
                zipfile.ZipFile(z).extractall(tmp)
                found = [os.path.dirname(h) for h in glob.glob(os.path.join(tmp, "**", "run_benchmark.py"), recursive=True)]
                if found and _is_bench(found[0]):
                    src, how = found[0], f"zip {os.path.basename(z)}"
                    break
        if src is None:
            clone = os.path.join(work, "_clone")
            shutil.rmtree(clone, ignore_errors=True)
            r = subprocess.run(["git", "clone", "--depth", "1", "--branch", REPO_REF, REPO_URL, clone])
            if r.returncode != 0 or not _is_bench(clone):
                raise RuntimeError("No SIGIL benchmark found. Either add the sigil-bench dataset to this notebook "
                                   "(Add Input), or turn Internet on (Settings > Internet) so it can clone "
                                   f"{REPO_URL} ({REPO_REF}).")
            src, how = clone, f"git clone of {REPO_URL} ({REPO_REF})"
    if os.path.abspath(src) != os.path.abspath(bench):
        shutil.copytree(src, bench, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", ".git", "node_modules", "agents-run"))
    assert _is_bench(bench), f"copy failed: {bench} has no run_benchmark.py / requirements.txt"
    for tmp in ("_clone", "_unzipped"):          # keep Kaggle's Output tab to the results
        shutil.rmtree(os.path.join(work, tmp), ignore_errors=True)
    print(f"benchmark at {bench} (from {how})")
    return bench
'''
