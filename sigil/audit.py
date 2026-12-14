"""Tamper-evident decision log: each record carries the hash of the one before it (a hash chain).

Changing, deleting or reordering any past record breaks every hash after it. Anchoring the last
hash somewhere public (a chain transaction, as in Gurpinar and Gulum 2026) makes the whole log
verifiable later; here the chain is kept locally.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

GENESIS = "0" * 64


def _h(prev: str, rec: dict) -> str:
    body = json.dumps({k: v for k, v in rec.items() if k not in ("prev_hash", "hash")}, sort_keys=True, default=str)
    return hashlib.sha256((prev + body).encode()).hexdigest()


def chain(records: list[dict]) -> list[dict]:
    prev, out = GENESIS, []
    for r in records:
        r = dict(r, prev_hash=prev)
        r["hash"] = _h(prev, r)
        prev = r["hash"]
        out.append(r)
    return out


def verify(path: Path) -> tuple[bool, int]:
    """Returns (ok, index of first bad record or -1)."""
    prev = GENESIS
    for i, line in enumerate(Path(path).read_text().splitlines()):
        r = json.loads(line)
        if r.get("prev_hash") != prev or r.get("hash") != _h(prev, r):
            return False, i
        prev = r["hash"]
    return True, -1
