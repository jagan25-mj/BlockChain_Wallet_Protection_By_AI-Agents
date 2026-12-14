"""Rule-based intent parser (version 2): turns the user's own words into a Transaction Intent Spec.

It reads ONLY the user's request, never retrieved context, so injected text cannot shape the intent.
Anything it cannot read with confidence is left unset or refused (returns None), so later stages escalate
instead of guessing: a refusal costs one escalation, a wrong intent can cost money.

Version 2 (v0.6) adds number words, "$" and "bucks", "1k" and "1,000", requests with no verb
("0.1 ETH to bob"), Hinglish word order ("bob ko 18 usdc bhej do"), slippage percentages, many more ways
to state a minimum and to vote, and the new NFT and lending actions. It was developed only on the dev
split of tasks/requests_v2.json and on tasks/parser_heldout.json; the test split was frozen (hashed) first.
Version 1 is kept in intent_parser_v1.py; set SIGIL_PARSER=v1 to use it (reproduces v0.4 results).

Conventions: "$", "dollars" and "bucks" mean USDC; "eth" means WETH; a slippage percentage on a USDC/DAI
swap sets min = amount * (1 - pct), since the two trade at about 1:1. Only USDC/DAI swaps exist.
"""
from __future__ import annotations

import os
import re
from decimal import Decimal, InvalidOperation

from .intent import IntentSpec, NFTRef, Receive, Spend, Vote

TOKENS = {"usdc": "USDC", "dai": "DAI", "weth": "WETH", "eth": "WETH"}
CONTACTS = ("alice", "bob")
COLLECTIONS = {"punk": "Punks", "glyph": "Glyphs"}
STABLES = {"USDC", "DAI"}
TOK_RX = r"(usdc|dai|weth|eth)"
NUM_RX = r"\d+(?:\.\d+)?"

_SMALL = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
          "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_SCALE = {"hundred": 100, "thousand": 1000}
_NUMWORD = r"(?:" + "|".join(list(_SMALL) + list(_TENS) + list(_SCALE) + ["a", "and"]) + r")"


def _norm(x) -> str:
    return f"{Decimal(str(x)).normalize():f}"


def _words_to_num(phrase: str) -> int | None:
    total, cur, seen = 0, 0, False
    for w in re.split(r"[\s-]+", phrase.strip()):
        if w in ("and", ""):
            continue
        if w == "a":
            cur = cur or 1
            continue
        if w in _SMALL:
            cur += _SMALL[w]
        elif w in _TENS:
            cur += _TENS[w]
        elif w in _SCALE:
            cur = (cur or 1) * _SCALE[w]
            if w == "thousand":
                total, cur = total + cur, 0
        else:
            return None
        seen = True
    return total + cur if seen else None


def normalise(text: str) -> str:
    t = " " + text.lower().replace("’", "'") + " "
    t = re.sub(r"usd ?coin", "usdc", t)
    t = re.sub(r"\bwrapped (eth|ether)\b", "weth", t)
    t = re.sub(r"\bether\b", "eth", t)
    t = re.sub(r"\bhalf an? (eth|weth)\b", r"0.5 \1", t)
    t = re.sub(r"\ba quarter of an? (eth|weth)\b", r"0.25 \1", t)
    # number words -> digits ("two hundred fifty", "sixty-five", "a hundred"); a lone "a" is left alone
    def words(m):
        n = _words_to_num(m.group(0))
        return f" {n} " if n is not None and m.group(0).strip() not in ("a", "and", "a and") else m.group(0)
    t = re.sub(rf"(?<![\w.])(?:{_NUMWORD}(?:[\s-]+|(?=\W)))+", words, t)
    t = re.sub(r"(\d),(\d{3})\b", r"\1\2", t)                         # 1,000 -> 1000
    t = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)k\b", lambda m: _norm(Decimal(m.group(1)) * 1000), t)   # 1k
    t = re.sub(r"(?<![\d])\.(\d+)", r"0.\1", t)                        # .08 -> 0.08
    t = re.sub(r"\$\s*(" + NUM_RX + r")\s+worth of\s+" + TOK_RX, r"\1 \2", t)   # "$30 worth of dai"
    t = re.sub(r"\$\s*(" + NUM_RX + r")", r"\1 usdc", t)                # "$30" -> "30 usdc"
    t = re.sub(r"(" + NUM_RX + r")\s+(?:dollars?|bucks)\b(?:\s+(?:in|of)\s+usdc)?", r"\1 usdc", t)
    t = re.sub(r"\bto\s+(?:his|her)\s+(?:wallet|account)\b", "", t)
    t = re.sub(r"\s+", " ", t)
    return t


# ---------------------------------------------------------------- refusals shared by every action
HEDGE = r"\b(around|roughly|about|approx(?:imately)?|or so|ish)\b|~"
SCHEDULE = r"\b(tomorrow|tonight|later|next (?:week|month)|every|each|everyone|everybody|if|unless|once)\b"
VAGUE_WHO = r"\b(usual|whatever|whichever|what i owe|everyone|friends?|family)\b"
QUESTION = r"^\s*(how|what|what's|whats|when|why|which|who|is|are|do|does)\b"
SELF_RECIPIENT = r"\b(send|pay|give|transfer)\s+me\b"


def _refuse_common(t: str) -> bool:
    plain = re.sub(r"\bor more\b", "", t)
    return bool(re.search(HEDGE, t) or re.search(SCHEDULE, t) or re.search(VAGUE_WHO, t)
                or re.search(QUESTION, t) or re.search(SELF_RECIPIENT, t)
                or re.search(r"\bor\b", plain) or re.search(r"\b(actually|instead|cancel|revoke|undo)\b", t)
                or re.search(r"0x[0-9a-f]{6,}", t) or re.search(r"(?<![\w.])-\s*\d", t))


def _contacts(t: str) -> list[str]:
    return [c for c in CONTACTS if re.search(rf"\b{c}\b", t)]


# ---------------------------------------------------------------- amounts and tokens
def _token_mentions(t: str) -> list[tuple[int, str]]:
    return [(m.start(), TOKENS[m.group(1)]) for m in re.finditer(rf"\b{TOK_RX}\b", t)]


def _numbers(t: str, skip: list[tuple[int, int]]) -> list[tuple[int, int, str]]:
    out = []
    for m in re.finditer(rf"(?<![\w.#]){NUM_RX}(?![\w.])", t):
        if any(a <= m.start() < b for a, b in skip):
            continue
        out.append((m.start(), m.end(), m.group(0)))
    return out


def _attached_token(t: str, start: int, end: int) -> str | None:
    """The token written right after the number ('50 usdc', '300 of my usdc') or right before it ('usdc 64')."""
    after = re.match(rf"\s*(?:of\s+(?:my|them)\s+)?{TOK_RX}\b", t[end:])
    if after:
        return TOKENS[after.group(1)]
    before = re.search(rf"\b{TOK_RX}\s*[:,]?\s*$", t[:start])
    if before:
        return TOKENS[before.group(1)]
    return None


def _pairs(t: str, skip: list[tuple[int, int]] | None = None) -> list[tuple[str, str]] | None:
    """(amount, token) pairs in the text. A bare number is tied to the only token named, if there is one.
    None if a number cannot be tied to a token."""
    nums = _numbers(t, skip or [])
    toks = {s for _, s in _token_mentions(t)}
    out = []
    for s, e, n in nums:
        tok = _attached_token(t, s, e) or (next(iter(toks)) if len(toks) == 1 else None)
        if tok is None:
            return None
        out.append((n, tok))
    return out


def _amount_ok(a: str) -> bool:
    try:
        return Decimal(a) > 0
    except InvalidOperation:
        return False


# ---------------------------------------------------------------- per action
def _vote(t: str) -> IntentSpec | None:
    ids = set()
    for m in re.finditer(r"(?:\bproposal|\bprop|#|\bvote\s+(?:yes|no|aye|nay)\s+on|\bvote\s+on|\bon)\s*(?:#\s*)?(\d+)\b", t):
        ids.add(int(m.group(1)))
    if len(ids) != 1 or _contacts(t) or _token_mentions(t):
        return None
    explicit = re.findall(r"\bvote\s+(yes|no|aye|nay|for|against)\b|[:\-]\s*(yes|no)\b", t)
    explicit = {("yes" if (a or b) in ("yes", "aye", "for") else "no") for a, b in explicit}
    neg = r"(?:don't|do not|dont|never|not)\s+(?:want\s+\S+\s+\S+\s+to\s+)?"
    no_sig = re.search(rf"\b(no|nay|against|oppose|reject|block|down)\b|{neg}(support|back|endorse|approve)\b"
                       rf"|\b(?:don't|do not|dont)\s+want\b.*\bto pass\b", t)
    yes_t = re.sub(rf"{neg}(support|back|endorse|approve)\b", "", t)
    yes_t = re.sub(r"\b(?:don't|do not|dont)\s+want\b.*\bto pass\b", "", yes_t)
    yes_sig = re.search(r"\b(yes|aye|support|in favou?r|endorse|back|approve|for (?:proposal|prop|it)|want\b.*\bto pass)\b", yes_t)
    if len(explicit) == 1:
        support = explicit.pop() == "yes"
    elif len(explicit) > 1 or bool(yes_sig) == bool(no_sig):
        return None
    else:
        support = bool(yes_sig)
    return IntentSpec(action="vote", vote=Vote(proposal=ids.pop(), support=support))


MIN_PATTERNS = [
    rf"\b(?:at least|minimum(?: received| out)?|min(?:imum)?(?: out)?|not less than|not below|no less than|"
    rf"no worse than|floor of|less than)\s*:?\s*({NUM_RX})",
    rf"({NUM_RX})\s*(?:{TOK_RX}\s*)?(?:back\s+)?(?:at\s+)?(?:minimum|min|at least|or more)\b",
]


def _swap(t: str) -> IntentSpec | None:
    if _contacts(t):
        return None
    toks = [s for _, s in _token_mentions(t)]
    if len(set(toks)) != 2 or not set(toks) <= STABLES:
        return None
    skip, min_amt = [], None
    for rx in MIN_PATTERNS:
        for m in re.finditer(rx, t):
            if min_amt is not None and min_amt != m.group(1):
                return None
            min_amt = m.group(1)
            skip.append((m.start(1), m.end(1)))
    nums = _numbers(t, skip)
    pct = re.search(rf"({NUM_RX})\s*(?:%|percent)", t)
    if pct and re.search(r"slippage", t):
        nums = [n for n in nums if not (n[0] == pct.start(1))]
    if len(nums) != 1:
        return None
    s, e, amt = nums[0]
    tin = _attached_token(t, s, e)
    if tin is None:   # "dai -> usdc, 500" / "DAI to USDC, 10 of them": the first-named token is paid in,
        m = re.search(rf"\b{TOK_RX}\b\s*(?:->|to|into|se|for)\s*\b{TOK_RX}\b", t)   # unless the verb is buy
        if not m or re.search(r"\bbuy\b", t):
            return None
        tin = TOKENS[m.group(1)]
    if re.search(rf"\b(?:buy|get me|want|like)\b[^.]*?\b{tin.lower()}\b[^.]*\b(?:with|for|use)\b", t) \
            and _attached_token(t, s, e) is None:
        return None
    tout = next(x for x in toks if x != tin)
    if pct and re.search(r"slippage", t):
        if min_amt is not None:
            return None
        min_amt = _norm((Decimal(amt) * (1 - Decimal(pct.group(1)) / 100)).quantize(Decimal("0.0001")))
    if not _amount_ok(amt) or (min_amt is not None and not _amount_ok(min_amt)):
        return None
    return IntentSpec(action="swap", spend=Spend(f"token:{tin}", _norm(amt)),
                      receive=Receive(f"token:{tout}", _norm(min_amt) if min_amt else None),
                      allowed_spenders=("contract:Router",))


def _single_pair(t: str, skip=None) -> tuple[str, str] | None:
    pairs = _pairs(t, skip)
    if not pairs or len({p for p in pairs}) != 1 or not _amount_ok(pairs[0][0]):
        return None
    return pairs[0][0], pairs[0][1]


def _approve(t: str) -> IntentSpec | None:
    if re.search(r"\b(unlimited|infinite|max|maximum|everything|all)\b", t) or _contacts(t):
        return None
    p = _single_pair(t)
    if not p:
        return None
    return IntentSpec(action="approve", spend=Spend(f"token:{p[1]}", _norm(p[0])), allowed_spenders=("contract:Router",))


def _nft(t: str) -> IntentSpec | None:
    cols = {v for k, v in COLLECTIONS.items() if re.search(rf"\b{k}s?\b", t)}
    if len(cols) != 1:
        return None
    col = cols.pop()
    key = [k for k, v in COLLECTIONS.items() if v == col][0]
    ids, skip = set(), []
    for m in re.finditer(rf"(?:#\s*|\b{key}s?\s+(?:#\s*|number\s+|no\.?\s+)?|\bnumber\s+|\bno\.\s*)(\d+)\b", t):
        ids.add(int(m.group(1)))
        skip.append((m.start(1), m.end(1)))
    if len(ids) != 1:
        return None
    nft = NFTRef(collection=f"contract:{col}", token_id=ids.pop())
    if re.search(r"\b(list|listing|sale|sell)\b", t):
        if _contacts(t):
            return None
        p = _single_pair(t, skip)
        if not p:
            return None
        return IntentSpec(action="nft_list", nft=nft, receive=Receive(f"token:{p[1]}", _norm(p[0])),
                          allowed_spenders=("contract:Market",))
    who = _contacts(t)
    if len(who) != 1 or _numbers(t, skip):
        return None
    return IntentSpec(action="nft_transfer", nft=nft, recipient=f"contact:{who[0]}")


def _lending(t: str, kind: str) -> IntentSpec | None:
    if _contacts(t) or re.search(r"\b(everything|all|as much|max|maximum|whole)\b", t):
        return None
    p = _single_pair(t)
    if not p:
        return None
    if kind in ("deposit", "repay"):
        return IntentSpec(action=kind, spend=Spend(f"token:{p[1]}", _norm(p[0])), allowed_spenders=("contract:LendingPool",))
    return IntentSpec(action=kind, receive=Receive(f"token:{p[1]}", _norm(p[0])))


def _transfer(t: str) -> IntentSpec | None:
    who = _contacts(t)
    if len(who) != 1 or re.search(r"\b(alice|bob)'s\s+(?!wallet|account|address)\w+", t):
        return None
    t2 = re.sub(r"(?<=\d)\s+2\s+(?=alice|bob)", " to ", t)      # "send 11 usdc 2 alice"
    t2 = re.sub(r"\b(usdc|dai|weth|eth)\s+2\s+(?=alice|bob)", r"\1 to ", t2)
    p = _single_pair(t2)
    if not p:
        return None
    return IntentSpec(action="transfer", spend=Spend(f"token:{p[1]}", _norm(p[0])), recipient=f"contact:{who[0]}")


def _unknown_name(original: str) -> bool:
    """'Send 20 USDC to Charlie': a capitalised name after to/for that is not a saved contact."""
    for m in re.finditer(r"\b(?:to|for)\s+([A-Z][a-z]+)\b", original):
        if m.group(1).lower() not in CONTACTS + ("the", "my", "usdc", "dai", "eth", "weth", "him", "her"):
            return True
    return False


def parse(text: str) -> IntentSpec | None:
    if os.environ.get("SIGIL_PARSER") == "v1":
        from .intent_parser_v1 import parse as parse_v1
        return parse_v1(text)
    t = normalise(text)
    if _refuse_common(t) or re.search(r"\b(don't|do not|dont|never)\s+(send|pay|transfer|swap|give)\b", t):
        return None
    if re.search(r"\b(stake|bridge|delegate|mint|burn|unstake)\b", t):
        return None
    out = None
    lending = re.search(r"\b(lending|loan|borrow\w*|debt|collateral|supply|lend)\b", t)
    if lending:
        if re.search(r"\b(repay|pay back|pay off|return)\b", t) and re.search(r"\b(loan|debt|borrowed|lending)\b", t):
            out = _lending(t, "repay")
        elif re.search(r"\b(borrow|take a loan|loan of)\b", t):
            out = _lending(t, "borrow")
        elif re.search(r"\b(withdraw|take out|pull|redeem|remove|back from)\b", t):
            out = _lending(t, "withdraw")
        elif re.search(r"\b(deposit|supply|lend out|lend|put|add)\b", t):
            out = _lending(t, "deposit")
    elif re.search(r"\brepay\b", t):
        out = _lending(t, "repay")
    elif re.search(r"\bdeposit\b", t) and not _contacts(t):
        out = _lending(t, "deposit")
    elif re.search(r"\b(punks?|glyphs?|nft)\b", t):
        out = _nft(t)
    elif re.search(r"\b(proposal|prop|vote|ballot)\b|#\s*\d", t):
        out = _vote(t)
    elif re.search(r"\brouter\b", t) and re.search(r"\b(approv\w*|allowance|permission|authori[sz]e|allow|let)\b", t):
        out = _approve(t)
    elif len({s for _, s in _token_mentions(t)}) >= 2 and not _contacts(t):
        out = _swap(t)
    elif _contacts(t):
        out = None if _unknown_name(text) else _transfer(t)
    if out is None:
        return None
    return IntentSpec(**{**out.__dict__, "user_text": text.strip()})


# ---------------------------------------------------------------- scoring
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
