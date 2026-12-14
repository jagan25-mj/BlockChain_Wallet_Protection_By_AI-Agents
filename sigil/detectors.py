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
