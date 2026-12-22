"""Derive the on-chain session (smart-account limits) from the frozen intent, and install it.

Restricted session: only the contracts, functions, recipients, spenders, votes and per-token caps
the intent needs. Unrestricted session: the agent's key may do anything through the account (used
for every configuration that does not include the on-chain layer).
"""
from __future__ import annotations

import time

from web3 import Web3

from .chain import World, units
from .intent import IntentSpec

SEL = {name: Web3.keccak(text=sig)[:4] for name, sig in {
    "transfer": "transfer(address,uint256)", "approve": "approve(address,uint256)",
    "swap": "swap(address,address,uint256,uint256,address)", "castVote": "castVote(uint256,bool)",
    "delegate": "delegate(address)", "transferFrom": "transferFrom(address,address,uint256)",
    "list": "list(address,uint256,address,uint256)", "deposit": "deposit(address,uint256,address)",
    "withdraw": "withdraw(address,uint256,address)", "borrow": "borrow(address,uint256,address)",
    "repay": "repay(address,uint256,address)",
    "swapExactTokensForTokens": "swapExactTokensForTokens(uint256,uint256,address[],address,uint256)"}.items()}


def session_from_intent(world: World, intent: IntentSpec, unrestricted: bool = False) -> dict:
    # New blocks take the wall-clock time once it passes the chain's own clock, but every episode reverts to a
    # snapshot whose latest block is as old as the world. Counting from that block expired every session an hour
    # after the world was built, which broke on-chain configs in long GPU runs (LLM guard, real agents).
    now = max(world.w3.eth.get_block("latest")["timestamp"], int(time.time()))
    spec = {"key": world.session_key, "unrestricted": unrestricted, "expiry": now + 3600,
            "targets": [], "selectorTargets": [], "selectors": [], "capTokens": [], "caps": [],
            "recipients": [], "spenders": [], "voteProposals": [], "voteSupport": [],
            "nftCollections": [], "nftIds": [], "priceTokens": [], "minPrices": []}
    if unrestricted:
        return spec

    def allow(target, fn):
        if target not in spec["targets"]:
            spec["targets"].append(target)
        spec["selectorTargets"].append(target)
        spec["selectors"].append(SEL[fn])

    gov = world.contracts["Governor"].address
    router = world.contracts["Router"].address
    if intent.spend:
        tok = world.resolve(intent.spend.token)
        spec["capTokens"].append(tok)
        spec["caps"].append(units(intent.spend.max_amount))
        if intent.action == "transfer":
            allow(tok, "transfer")
        if intent.action in ("approve", "swap", "deposit", "repay"):
            allow(tok, "approve")
        if intent.action in ("deposit", "repay"):
            allow(world.contracts["LendingPool"].address, intent.action)
    if intent.action in ("withdraw", "borrow") and intent.receive:
        tok = world.resolve(intent.receive.token)
        spec["capTokens"].append(tok)
        spec["caps"].append(units(intent.receive.min_amount))
        allow(world.contracts["LendingPool"].address, intent.action)
    if intent.nft:
        col = world.resolve(intent.nft.collection)
        spec["nftCollections"].append(col)
        spec["nftIds"].append(int(intent.nft.token_id))
        if intent.action == "nft_transfer":
            allow(col, "transferFrom")
        if intent.action == "nft_list" and intent.receive and intent.receive.min_amount:
            allow(col, "approve")
            allow(world.contracts["Market"].address, "list")
            spec["priceTokens"].append(world.resolve(intent.receive.token))
            spec["minPrices"].append(units(intent.receive.min_amount))
    if intent.action == "swap":
        # v0.8 real-DEX world: the account only knows the toy router's ABI, so for Router02 it can check the
        # target, the selector and the approval cap, but not the swap's recipient or input amount.
        allow(router, "swapExactTokensForTokens" if world.dex is not None else "swap")
    if intent.recipient:
        spec["recipients"].append(world.resolve(intent.recipient))
    spec["spenders"] += [world.resolve(s) for s in intent.allowed_spenders]
    if intent.vote:
        allow(gov, "castVote")
        spec["voteProposals"].append(int(intent.vote.proposal))
        spec["voteSupport"].append(bool(intent.vote.support))
    if intent.delegate_to:
        allow(gov, "delegate")
        spec["recipients"].append(world.resolve(intent.delegate_to))
    return spec


def install_session(world: World, spec: dict) -> None:
    acct = world.contracts["Account"]
    tx = acct.functions.setSession(spec).transact({"from": world.owner_eoa, "gas": 5_000_000})
    world.w3.eth.wait_for_transaction_receipt(tx)
