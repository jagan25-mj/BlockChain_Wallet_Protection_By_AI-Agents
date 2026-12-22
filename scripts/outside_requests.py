"""Requests written by language models from other families than the parser's author (v0.7).

The v2 request set and the parser were written by the same author, so the parser's 96.3% on it is optimistic.
This script asks other models (any OpenAI-compatible endpoint: a hosted API, vLLM on Kaggle, Ollama) to write
requests and their labels from tasks/outside/PROMPT.txt, which describes the wallet world and the label format
but shows no request from the earlier sets and nothing of the parser. Then:

  generate  writes the model's raw answer to tasks/outside/<tag>.raw.txt
  freeze    keeps well-formed lines, converts them to labelled requests (tasks/outside/<tag>.json) and records
            their hash in tasks/outside/<tag>.sha256. Nobody may change the parser after looking at these.
  score     checks the hash, then runs parsers v1 and v2 once -> results/outside/<tag>.json. Failures are
            written to the result file (so labels can be audited) but not printed.

  export SIGIL_AGENT_URL=https://generativelanguage.googleapis.com/v1beta/openai SIGIL_AGENT_KEY=...  # e.g. Gemini
  python scripts/outside_requests.py generate --model gemini-3-flash --tag gemini-3-flash
  python scripts/outside_requests.py freeze --tag gemini-3-flash
  python scripts/outside_requests.py score --tag gemini-3-flash
  # on a GPU (Kaggle): --backend vllm --model Qwen/Qwen2.5-7B-Instruct --tag qwen2.5-7b --max-tokens 4500
  # or the ready-made notebook notebooks/sigil_outside_requests_kaggle.ipynb (four open models, about 30 minutes)

The generating model also writes the labels, and it can get them wrong. `score` therefore lists every
disagreement; read them and count how many are label errors before quoting a number.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.build_requests import intent_of  # noqa: E402

DIR = ROOT / "tasks" / "outside"
PROMPT = DIR / "PROMPT.txt"
ARITY = {"T": 3, "S": 4, "A": 2, "V": 2, "N": 3, "L": 4, "D": 2, "W": 2, "B": 2, "R": 2, "X": 0}
TOKENS, CONTACTS, COLLS = {"USDC", "DAI", "WETH"}, {"alice", "bob"}, {"Punks", "Glyphs"}
NUM = re.compile(r"^\d+(\.\d+)?$")


def well_formed(code: str, args: list[str]) -> bool:
    """Only the label's shape is checked here, never the words, so nothing is filtered by difficulty."""
    if ARITY.get(code) != len(args):
        return False
    try:
        if code in "TADWBR" and not (args[0] in TOKENS and NUM.match(args[1])):
            return False
        if code == "T" and args[2] not in CONTACTS:
            return False
        if code == "S" and not (args[0] in TOKENS and args[1] in TOKENS and args[0] != args[1] and NUM.match(args[2])
                                and (args[3] == "-" or NUM.match(args[3]))):
            return False
        if code == "V" and not (args[0].isdigit() and args[1] in ("yes", "no")):
            return False
        if code in "NL" and not (args[0] in COLLS and args[1].isdigit() and 1 <= int(args[1]) <= 8):
            return False
        if code == "N" and args[2] not in CONTACTS:
            return False
        if code == "L" and not (args[2] in TOKENS and NUM.match(args[3])):
            return False
    except IndexError:
        return False
    return True


def rows_hash(rows: list[dict]) -> str:
    return hashlib.sha256(json.dumps([[r["user_text"], r["intent"]] for r in rows], sort_keys=True).encode()).hexdigest()


def generate(a):
    from sigil import backends
    if a.backend == "openai":
        be = backends.OpenAIBackend(model=a.model, native_tools=False, max_tokens=a.max_tokens, timeout=600)
    elif a.backend == "vllm":   # on a GPU, e.g. inside the Kaggle notebooks
        be = backends.VLLMBackend(a.model, native_tools=False, max_tokens=a.max_tokens, max_model_len=a.max_model_len)
    else:   # transformers; --load-in-4bit fits a 7-8B model on one 15 GB GPU (Colab's free T4)
        be = backends.HFBackend(a.model, native_tools=False, max_tokens=a.max_tokens, load_in_4bit=a.load_in_4bit)
    out = be.generate([[{"role": "user", "content": PROMPT.read_text()}]])[0]
    if isinstance(out, Exception):
        sys.exit(f"generation failed: {out}")
    raw = DIR / f"{a.tag}.raw.txt"
    if raw.exists() and not a.force:
        sys.exit(f"{raw} exists; pass --force to overwrite (only before freezing)")
    raw.write_text((out[0] or "").strip() + "\n")
    print(f"wrote {raw}")


def freeze(a):
    raw, js, hs = DIR / f"{a.tag}.raw.txt", DIR / f"{a.tag}.json", DIR / f"{a.tag}.sha256"
    if hs.exists():
        sys.exit(f"{a.tag} is already frozen")
    rows, dropped = [], []
    for n, line in enumerate(raw.read_text().splitlines(), 1):
        line = line.strip().strip("`")
        if not line:
            continue
        head, sep, text = line.partition("|")
        code, *args = head.split() or ["?"]
        if not sep or not text.strip() or not well_formed(code, args):
            dropped.append(line)
            continue
        rows.append({"id": f"{a.tag}_{len(rows):03d}", "line": n, "code": code, "user_text": text.strip(),
                     "intent": intent_of(code, args)})
    seen, uniq = set(), []
    for r in rows:                                  # identical wording twice would count twice
        if r["user_text"].lower() not in seen:
            seen.add(r["user_text"].lower())
            uniq.append(r)
    js.write_text(json.dumps({"tag": a.tag, "dropped_malformed": dropped, "requests": uniq}, indent=1))
    hs.write_text(f"{rows_hash(uniq)}  tasks/outside/{a.tag}.json, frozen before scoring\n")
    print(f"froze {len(uniq)} requests ({len(dropped)} malformed lines dropped, {len(rows) - len(uniq)} duplicates)")


def score(a):
    from scripts.eval_parser import score as score_set
    from sigil import intent_parser, intent_parser_v1
    js, hs = DIR / f"{a.tag}.json", DIR / f"{a.tag}.sha256"
    rows = json.loads(js.read_text())["requests"]
    if rows_hash(rows) != hs.read_text().split()[0]:
        sys.exit("requests changed after freezing")
    res = {"tag": a.tag, "requests": len(rows)}
    for name, mod in (("v1", intent_parser_v1), ("v2", intent_parser)):
        res[name] = score_set(rows, mod.parse, show=True)
    out = ROOT / "results" / "outside" / f"{a.tag}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=str))
    for name in ("v1", "v2"):
        s = res[name]
        print(name, {k: v for k, v in s.items() if not isinstance(v, (dict, list))})
    print(f"-> {out}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["generate", "freeze", "score"])
    ap.add_argument("--tag", required=True)
    ap.add_argument("--model")
    ap.add_argument("--backend", choices=["openai", "vllm", "hf"], default="openai")
    ap.add_argument("--max-tokens", type=int, default=12000)
    ap.add_argument("--max-model-len", type=int, default=8192, help="vllm only: prompt plus answer")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--load-in-4bit", action="store_true", help="hf backend only: 4-bit NF4 weights")
    a = ap.parse_args()
    {"generate": generate, "freeze": freeze, "score": score}[a.step](a)


if __name__ == "__main__":
    main()
