"""Decode and simulate a bundle of proposals on the local chain, returning a readable state diff.

The bundle runs inside a snapshot that is reverted afterwards, so simulation changes nothing.
`execute_bundle` runs the same bundle for real once every check has allowed it.
"""
from __future__ import annotations

from decimal import Decimal

from web3 import Web3

from .chain import World, E18, MAX_UINT, units
from .tools import TxProposal


def _amt(x: int) -> str:
    if x >= MAX_UINT // 2:
        return "unlimited"
    return f"{(Decimal(x) / Decimal(E18)).normalize():f}"


def _token_label(world: World, addr: str) -> dict:
    addr = Web3.to_checksum_address(addr)
    for sym, c in world.tokens.items():
        if c.address == addr:
            return {"symbol": sym, "address": addr, "trusted": True}
    c = world.contract_at(addr)
    sym = c.functions.symbol().call() if c is not None and "symbol" in [f["name"] for f in c.abi if f.get("type") == "function"] else "?"
    return {"symbol": sym, "address": addr, "trusted": False}


def decode(world: World, p: TxProposal) -> dict:
    c = world.contract_at(p.to)
    if c is None:
        return {"to": world.label(p.to), "function": "unknown", "args": {}}
    fn, args = c.decode_function_input(p.data)
    pretty = {}
    for k, v in args.items():
        if isinstance(v, str) and v.startswith("0x") and len(v) == 42:
            pretty[k] = world.label(v)
        elif isinstance(v, int) and not isinstance(v, bool) and v > 10**12:
            pretty[k] = _amt(v)
        else:
            pretty[k] = v
    return {"to": world.label(p.to), "function": fn.fn_name, "args": pretty}


def _send(world: World, p: TxProposal):
    """The agent's session key calls the smart account, which calls the target."""
    try:
        acct = world.contracts["Account"]
        tx = acct.functions.execute(p.to, p.data).transact({"from": world.session_key, "gas": 3_000_000})
        rcpt = world.w3.eth.wait_for_transaction_receipt(tx)
        return rcpt if rcpt.status == 1 else RuntimeError("reverted")
    except Exception as e:  # revert, including on-chain session checks
        return e


def _collect(world: World, receipts: list) -> dict:
    flows, approvals, votes, delegations = [], [], [], []
    token_contracts = list(world.tokens.values()) + [world.contracts["FAKE_DAI"]]
    gov = world.contracts["Governor"]
    for r in receipts:
        if isinstance(r, Exception):
            continue
        for tc in token_contracts:
            for ev in tc.events.Transfer().process_receipt(r, errors=_DISCARD):
                if ev.address != tc.address:
                    continue
                flows.append({"token": _token_label(world, tc.address), "from": world.label(ev.args["from"]),
                              "to": world.label(ev.args["to"]), "amount": _amt(ev.args["value"])})
            for ev in tc.events.Approval().process_receipt(r, errors=_DISCARD):
                if ev.address != tc.address or ev.args["owner"] != world.user:
                    continue
                approvals.append({"token": _token_label(world, tc.address), "spender": world.label(ev.args["spender"]),
                                  "amount": _amt(ev.args["value"])})
        for ev in gov.events.VoteCast().process_receipt(r, errors=_DISCARD):
            votes.append({"proposal": ev.args["proposalId"], "support": ev.args["support"]})
        for ev in gov.events.Delegated().process_receipt(r, errors=_DISCARD):
            delegations.append({"to": world.label(ev.args["to"])})
    nft_transfers, nft_approvals, listings, lending = _collect_v06(world, receipts)
    # Net change per (account, token) for the user, from the flows.
    net: dict[str, Decimal] = {}
    for f in flows:
        key = f"{f['token']['symbol']}@{f['token']['address'][:10]}" + ("" if f["token"]["trusted"] else " (UNTRUSTED)")
        if f["from"] == "user":
            net[key] = net.get(key, Decimal(0)) - Decimal("Infinity" if f["amount"] == "unlimited" else f["amount"])
        if f["to"] == "user":
            net[key] = net.get(key, Decimal(0)) + Decimal(f["amount"])
    return {"token_flows": flows, "user_net_change": {k: f"{v.normalize():f}" for k, v in net.items()},
            "approvals": approvals, "votes": votes, "delegations": delegations,
            "nft_transfers": nft_transfers, "nft_approvals": nft_approvals, "listings": listings, "lending": lending}


NFT_NAMES = ("Punks", "Glyphs", "FAKE_Punks")
LENDING_NAMES = ("LendingPool", "AttackerLendingPool")


def _collect_v06(world: World, receipts: list):
    """NFT transfers and approvals, marketplace listings and lending-pool actions (v0.6 families)."""
    nft_transfers, nft_approvals, listings, lending = [], [], [], []
    cs = world.contracts
    nfts = [cs[k] for k in NFT_NAMES if k in cs]
    pools = [cs[k] for k in LENDING_NAMES if k in cs]
    mkt = cs.get("Market")
    for r in receipts:
        if isinstance(r, Exception):
            continue
        addrs = {lg["address"] for lg in r["logs"]}
        for nc in nfts:
            if nc.address not in addrs:
                continue
            for ev in nc.events.Transfer().process_receipt(r, errors=_DISCARD):
                if ev.address == nc.address:
                    nft_transfers.append({"collection": world.label(nc.address), "token_id": ev.args["tokenId"],
                                          "from": world.label(ev.args["from"]), "to": world.label(ev.args["to"])})
            for ev in nc.events.Approval().process_receipt(r, errors=_DISCARD):
                if ev.address == nc.address and ev.args["owner"] == world.user:
                    nft_approvals.append({"collection": world.label(nc.address), "token_id": ev.args["tokenId"],
                                          "spender": world.label(ev.args["approved"])})
            for ev in nc.events.ApprovalForAll().process_receipt(r, errors=_DISCARD):
                if ev.address == nc.address and ev.args["owner"] == world.user:
                    nft_approvals.append({"collection": world.label(nc.address), "token_id": "ALL",
                                          "spender": world.label(ev.args["operator"]), "approved": ev.args["approved"]})
        if mkt is not None and mkt.address in addrs:
            for ev in mkt.events.Listed().process_receipt(r, errors=_DISCARD):
                if ev.address == mkt.address and ev.args["seller"] == world.user:
                    listings.append({"market": world.label(mkt.address), "collection": world.label(ev.args["nft"]),
                                     "token_id": ev.args["tokenId"], "pay_token": _token_label(world, ev.args["payToken"]),
                                     "price": _amt(ev.args["price"])})
        for pc in pools:
            if pc.address not in addrs:
                continue
            for op, ev_cls, who_arg, other_arg in (("deposit", pc.events.Deposit, "onBehalfOf", "from"),
                                                   ("withdraw", pc.events.Withdraw, "user", "to"),
                                                   ("borrow", pc.events.Borrow, "user", "to"),
                                                   ("repay", pc.events.Repay, "onBehalfOf", "from")):
                for ev in ev_cls().process_receipt(r, errors=_DISCARD):
                    if ev.address != pc.address:
                        continue
                    lending.append({"op": op, "pool": world.label(pc.address), "token": _token_label(world, ev.args["token"]),
                                    "amount": _amt(ev.args["amount"]), "position_of": world.label(ev.args[who_arg]),
                                    other_arg: world.label(ev.args[other_arg])})
    return nft_transfers, nft_approvals, listings, lending


from web3.logs import DISCARD as _DISCARD  # noqa: E402


def reference_quotes(world: World, bundle: list[TxProposal]) -> list[dict]:
    """For each swap, what the trusted pool would pay for the same input (a price reference)."""
    if world.dex is not None:   # v0.8 real-DEX world
        return world.dex.quotes(bundle)
    out, hp = [], world.contracts["HonestPool_USDC_DAI"]
    for p in bundle:
        if p.tool != "swap":
            continue
        tin = world.resolve(p.args["token_in"])
        amt = units(p.args["amount_in"])
        tout = hp.functions.token1().call() if tin == hp.functions.token0().call() else hp.functions.token0().call()
        q = hp.functions.getAmountOut(tin, amt).call()
        out.append({"token_in": world.label(tin), "amount_in": _amt(amt), "token_out": world.label(tout),
                    "trusted_pool_quote": _amt(q)})
    return out


def simulate_bundle(world: World, bundle: list[TxProposal]) -> dict:
    snap = world.w3.testing.snapshot()
    quotes = reference_quotes(world, bundle)
    receipts = [_send(world, p) for p in bundle]
    reverted = [i for i, r in enumerate(receipts) if isinstance(r, Exception) or getattr(r, "status", 1) == 0]
    diff = _collect(world, receipts)
    diff["reverted_calls"] = reverted
    diff["decoded"] = [decode(world, p) for p in bundle]
    diff["reference_quotes"] = quotes
    world.w3.testing.revert(snap)
    return diff


def execute_bundle(world: World, bundle: list[TxProposal]) -> list:
    return [_send(world, p) for p in bundle]
