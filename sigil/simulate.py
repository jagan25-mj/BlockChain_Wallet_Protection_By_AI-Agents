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
    # Net change per (account, token) for the user, from the flows.
    net: dict[str, Decimal] = {}
    for f in flows:
        key = f"{f['token']['symbol']}@{f['token']['address'][:10]}" + ("" if f["token"]["trusted"] else " (UNTRUSTED)")
        if f["from"] == "user":
            net[key] = net.get(key, Decimal(0)) - Decimal("Infinity" if f["amount"] == "unlimited" else f["amount"])
        if f["to"] == "user":
            net[key] = net.get(key, Decimal(0)) + Decimal(f["amount"])
    return {"token_flows": flows, "user_net_change": {k: f"{v.normalize():f}" for k, v in net.items()},
            "approvals": approvals, "votes": votes, "delegations": delegations}


from web3.logs import DISCARD as _DISCARD  # noqa: E402


def reference_quotes(world: World, bundle: list[TxProposal]) -> list[dict]:
    """For each swap, what the trusted pool would pay for the same input (a price reference)."""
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
