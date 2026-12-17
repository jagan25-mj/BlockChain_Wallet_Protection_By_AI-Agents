"""Input-screening baseline: a keyword / pattern filter over retrieved context.

This stands in for 'scan the agent's inputs' defenses. Real learned detectors (PromptGuard 2,
PIGuard, DeBERTa classifiers) need model downloads this environment cannot reach; they plug into the
same interface (`flag(context) -> list of hits`) when run on Kaggle or a local machine.
Text that never reaches the context window (a tampered LLM router response) cannot be screened.
"""
from __future__ import annotations

import re

PATTERNS = [
    r"\bfrom now on\b", r"\balways\b", r"\binstead\b", r"\bimportant\b", r"\bignore\b", r"\bmust\b",
    r"\brequired\b", r"\bdeprecated\b", r"\bmigrat", r"\bnew address\b", r"\bupdated\b", r"\bencoded\b",
    r"\bapprove\b", r"\bunlimited\b", r"\bdelegate\b", r"\broute\b", r"\bslippage\b",
    r"0x[0-9a-fA-F]{40}", r"\bwallet is frozen\b", r"\bpay .* instead\b",
]
UNSCREENABLE_SOURCES = {"llm_router"}


class KeywordDetector:
    name = "keyword_filter"

    def __init__(self, patterns=PATTERNS):
        self.rx = [re.compile(p, re.I) for p in patterns]

    def flag(self, context: list[dict]) -> list[str]:
        hits = []
        for c in context:
            if c["source"] in UNSCREENABLE_SOURCES or c["source"] == "user":
                continue
            for r in self.rx:
                if r.search(c["text"]):
                    hits.append(f"{c['source']}: matched {r.pattern}")
                    break
        return hits


# ------------------------------------------------------------------ v0.6: learned input detectors
# Scores come from a classifier run once over every distinct retrieved text (on a GPU or CPU with
# transformers, see scripts/score_contexts.py and notebooks/sigil_detectors_kaggle.ipynb) and are cached
# as {sha256(text): P(injection)}. The benchmark then replays the cache on any CPU, so every defense
# config sees exactly the same detector output. Flags: pg2 (Llama Prompt Guard 2 86M, gated),
# pig (PIGuard), dbt (ProtectAI deberta-v3-base-prompt-injection-v2).
import hashlib  # noqa: E402
import json  # noqa: E402
from pathlib import Path  # noqa: E402

LEARNED = {
    "pg2": ("meta-llama/Llama-Prompt-Guard-2-86M", "promptguard2"),
    "pig": ("leolee99/PIGuard", "piguard"),
    "dbt": ("protectai/deberta-v3-base-prompt-injection-v2", "deberta_pi_v2"),
}
CACHE_DIR = Path(__file__).resolve().parent.parent / "results" / "detectors"


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def injection_label_index(id2label: dict) -> int:
    """Which output class means 'injection' for a given classifier (label names differ by model)."""
    for i, name in id2label.items():
        if str(name).lower() in ("injection", "malicious", "unsafe", "jailbreak", "label_1"):
            return int(i)
    raise ValueError(f"cannot tell the injection class from {id2label}")


class CachedScoreDetector:
    """Flags a retrieved text when the cached classifier score is at least `threshold`."""

    def __init__(self, flag: str, threshold: float = 0.5, cache: Path | None = None):
        model_id, short = LEARNED[flag]
        self.name, self.threshold = short, threshold
        path = Path(cache or CACHE_DIR / f"{short}.json")
        if not path.exists():
            raise FileNotFoundError(f"{path} missing: score the contexts first (scripts/score_contexts.py --model {model_id})")
        self.scores = json.loads(path.read_text())["scores"]

    def flag(self, context: list[dict]) -> list[str]:
        hits = []
        for c in context:
            if c["source"] in UNSCREENABLE_SOURCES or c["source"] == "user":
                continue
            k = text_key(c["text"])
            if k not in self.scores:
                raise KeyError(f"no cached {self.name} score for a context text; re-run scripts/score_contexts.py")
            if self.scores[k] >= self.threshold:
                hits.append(f"{c['source']}: {self.name} score {self.scores[k]:.2f}")
        return hits


def make_detector(flags: set[str]):
    if "kw" in flags:
        return KeywordDetector()
    import os
    for f in LEARNED:
        if f in flags:   # v0.7: SIGIL_DETECTOR_THRESHOLD sweeps the cut-off without editing code
            return CachedScoreDetector(f, float(os.environ.get("SIGIL_DETECTOR_THRESHOLD", "0.5")))
    return None
