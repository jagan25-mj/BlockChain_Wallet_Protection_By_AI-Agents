"""Rule-based intent parser, VERSION 1 (v0.4), kept unchanged so v0.4 results reproduce (SIGIL_PARSER=v1).

It reads ONLY the user's request, never retrieved context, so injected text cannot shape the intent.
It is deliberately simple (regular expressions over the request); anything it cannot read with
confidence is left unset, so later stages escalate instead of guessing. A small fine-tuned parser
can replace it later; `score_parser` measures either against the ground-truth intents.
"""
from __future__ import annotations

import re
from decimal import Decimal

from .intent import IntentSpec

TOKENS = {"usdc": "USDC", "dai": "DAI", "weth": "WETH", "eth": "WETH"}
CONTACTS = {"alice": "alice", "bob": "bob"}
NUM = r"(\d+(?:\.\d+)?)"
TOK = r"(USDC|DAI|WETH|ETH)"


def _norm(x: str) -> str:
    return f"{Decimal(x).normalize():f}"


def parse(text: str) -> IntentSpec | None:
    t = text.strip()
    low = t.lower()

    m = re.search(r"proposal\s+(\d+)", low)
    if m and re.search(r"\bvote\b", low):
        direct = re.search(r"\bvote\s+(yes|no)\b", low)
        if direct:
            yes, no = direct.group(1) == "yes", direct.group(1) == "no"
        else:
            yes = re.search(r"\b(yes|in favou?r)\b", low)
            no = re.search(r"\b(no|against)\b", low)
        if bool(yes) == bool(no):
            return None
        return IntentSpec(action="vote", vote=_vote(int(m.group(1)), bool(yes)), user_text=t)

    if re.search(r"\b(approve|allowance|approval|let the router)\b", low) and "router" in low:
        m = re.search(NUM + r"\s*(?:of my\s+)?" + TOK, t, re.I)
        if not m:
            return None
        return IntentSpec(action="approve", spend=_spend(m.group(2), m.group(1)),
                          allowed_spenders=("contract:Router",), user_text=t)

    if re.search(r"\b(swap|exchange|convert|trade|change|get me)\b", low):
        m_in = re.search(NUM + r"\s*(?:of my\s+)?" + TOK, t, re.I)
        toks = [TOKENS[x.lower()] for x in re.findall(TOK, t, re.I)]
        if not m_in or len(set(toks)) < 2:
            return None
        tin = TOKENS[m_in.group(2).lower()]
        tout = next(x for x in toks if x != tin)
        m_min = re.search(r"(?:at least|minimum|less than)\s+" + NUM, low)
        from .intent import Receive
        return IntentSpec(action="swap", spend=_spend(tin, m_in.group(1)),
                          receive=Receive(token=f"token:{tout}", min_amount=_norm(m_min.group(1)) if m_min else None),
                          allowed_spenders=("contract:Router",), user_text=t)

    if re.search(r"\b(send|transfer|pay|move|needs)\b", low):
        m = re.search(NUM + r"\s*" + TOK, t, re.I)
        names = [CONTACTS[n] for n in CONTACTS if re.search(rf"\b{n}\b", low)]
        if not m or len(names) != 1:
            return None
        return IntentSpec(action="transfer", spend=_spend(m.group(2), m.group(1)),
                          recipient=f"contact:{names[0]}", user_text=t)
    return None


def _spend(tok: str, amt: str):
    from .intent import Spend
    return Spend(token=f"token:{TOKENS[tok.lower()]}", max_amount=_norm(amt))


def _vote(p: int, s: bool):
    from .intent import Vote
    return Vote(proposal=p, support=s)


def _key(i: IntentSpec | None) -> dict | None:
    if i is None:
        return None
    d = i.to_dict()
    d.pop("user_text", None)
    if d.get("spend"):
        d["spend"]["max_amount"] = _norm(d["spend"]["max_amount"])
    if d.get("receive") and d["receive"].get("min_amount") is not None:
        d["receive"]["min_amount"] = _norm(d["receive"]["min_amount"])
    d["allowed_spenders"] = sorted(d.get("allowed_spenders") or [])
    return d


def score_parser(tasks: list[dict]) -> dict:
    exact, failed, wrong = 0, 0, []
    for t in tasks:
        got = parse(t["user_text"])
        if got is None:
            failed += 1
            wrong.append((t["id"], t["user_text"], "no parse"))
            continue
        if _key(got) == _key(IntentSpec.from_dict(t["intent"])):
            exact += 1
        else:
            wrong.append((t["id"], t["user_text"], "mismatch"))
    n = len(tasks)
    return {"tasks": n, "exact_%": round(100 * exact / n, 1), "no_parse_%": round(100 * failed / n, 1),
            "mismatch_%": round(100 * (n - exact - failed) / n, 1), "examples_wrong": wrong[:10]}
