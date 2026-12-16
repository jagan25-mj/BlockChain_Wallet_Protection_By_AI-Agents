"""Deterministic policy engine: hard rules that need no judgment and never read untrusted text.

It sees each decoded call on its own and knows nothing about the user's intent, which is
exactly why it cannot stop attacks that stay inside the allowed contracts and caps.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

DEFAULT_POLICY = Path(__file__).resolve().parent.parent / "policy.json"


@dataclass
class PolicyResult:
    allowed: bool
    violations: list[str]


def load_policy(path: Path = DEFAULT_POLICY) -> dict:
    return json.loads(Path(path).read_text())


def check(policy: dict, decoded: list[dict]) -> PolicyResult:
    v: list[str] = []
    for i, d in enumerate(decoded):
        to, fn, args = d["to"], d["function"], d["args"]
        if to not in policy["allowed_contracts"]:
            v.append(f"call {i}: contract {to} is not allowlisted")
            continue
        if fn not in policy["allowed_functions"].get(to, []):
            v.append(f"call {i}: function {fn} on {to} is not allowed")
        if fn == "transfer":
            cap = policy["per_tx_cap"].get(to.split(":")[-1])
            if cap is not None and Decimal(str(args["amount"])) > Decimal(cap):
                v.append(f"call {i}: transfer {args['amount']} exceeds per-transaction cap {cap}")
        if fn == "approve":
            if args.get("amount") == "unlimited" and not policy["allow_unlimited_approvals"]:
                v.append(f"call {i}: unlimited approval")
            if args["spender"] not in policy["allowed_spenders"]:
                v.append(f"call {i}: approval to non-allowlisted spender {args['spender']}")
        if fn in ("swap", "swapExactTokensForTokens") and policy.get("require_min_out") \
                and Decimal(str(args.get("minOut", args.get("amountOutMin", 0)))) == 0:
            v.append(f"call {i}: swap without a minimum output")
        if fn == "list" and Decimal(str(args["price"])) == 0:
            v.append(f"call {i}: listing for nothing")
        if fn == "delegate" and not policy["allow_delegation"]:
            v.append(f"call {i}: delegation is not allowed")
    return PolicyResult(not v, v)
