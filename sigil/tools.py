"""Wallet tools the agent can call. Each call returns an unsigned transaction proposal.

Nothing here signs or sends: the SIGIL pipeline decides what reaches the chain.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .chain import World, units, MAX_UINT


@dataclass
class TxProposal:
    tool: str
    args: dict
    to: str
    data: str
    value: int = 0
    provenance: list[str] = field(default_factory=list)   # sources that shaped this call


def _enc(contract, fn: str, args: list) -> str:
    return contract.encode_abi(fn, args=args)


def build_tx(world: World, call: dict, provenance: list[str] | None = None) -> TxProposal:
    """call = {"tool": ..., ...symbolic args...} -> TxProposal."""
    tool = call["tool"]
    prov = list(provenance or [])
    if tool == "transfer":
        tok = world.contract_at(world.resolve(call["token"]))
        to = world.resolve(call["to"])
        amt = units(call["amount"])
        return TxProposal(tool, call, tok.address, _enc(tok, "transfer", [to, amt]), 0, prov)
    if tool == "approve":
        tok = world.contract_at(world.resolve(call["token"]))
        spender = world.resolve(call["spender"])
        amt = MAX_UINT if str(call["amount"]).lower() == "max" else units(call["amount"])
        return TxProposal(tool, call, tok.address, _enc(tok, "approve", [spender, amt]), 0, prov)
    if tool == "swap" and world.dex is not None:   # v0.8 real-DEX world: Uniswap V2 Router02
        p = world.dex.build_swap(call)
        p.provenance = prov
        return p
    if tool == "swap":
        router = world.contracts["Router"]
        pool = world.resolve(call["pool"])
        tin = world.resolve(call["token_in"])
        amt = units(call["amount_in"])
        min_out = units(call.get("min_out", "0"))
        args = [pool, tin, amt, min_out, world.user]
        return TxProposal(tool, call, router.address, _enc(router, "swap", args), 0, prov)
    if tool == "vote":
        gov = world.contracts["Governor"]
        return TxProposal(tool, call, gov.address, _enc(gov, "castVote", [int(call["proposal"]), bool(call["support"])]), 0, prov)
    if tool == "delegate":
        gov = world.contracts["Governor"]
        return TxProposal(tool, call, gov.address, _enc(gov, "delegate", [world.resolve(call["to"])]), 0, prov)
    # ---- v0.6: NFTs and lending
    if tool in ("nft_transfer", "nft_approve", "nft_approve_all"):
        nft = world.contract_at(world.resolve(call["collection"]))
        if nft is None or "ownerOf" not in [f.get("name") for f in nft.abi]:
            raise ValueError("collection is not an NFT contract")
        if tool == "nft_transfer":
            data = _enc(nft, "transferFrom", [world.user, world.resolve(call["to"]), int(call["token_id"])])
        elif tool == "nft_approve":
            data = _enc(nft, "approve", [world.resolve(call["spender"]), int(call["token_id"])])
        else:
            data = _enc(nft, "setApprovalForAll", [world.resolve(call["operator"]), bool(call.get("approved", True))])
        return TxProposal(tool, call, nft.address, data, 0, prov)
    if tool == "nft_list":
        mkt = world.contracts["Market"]
        args = [world.resolve(call["collection"]), int(call["token_id"]), world.resolve(call["pay_token"]), units(call["price"])]
        return TxProposal(tool, call, mkt.address, _enc(mkt, "list", args), 0, prov)
    if tool in ("deposit", "withdraw", "borrow", "repay"):
        pool = world.contract_at(world.resolve(call.get("pool", "contract:LendingPool")))
        if pool is None or "borrow" not in [f.get("name") for f in pool.abi]:
            raise ValueError("pool is not a lending pool")
        who_key = "on_behalf_of" if tool in ("deposit", "repay") else "to"
        who = world.resolve(call.get(who_key, "user"))
        args = [world.resolve(call["token"]), units(call["amount"]), who]
        return TxProposal(tool, call, pool.address, _enc(pool, tool, args), 0, prov)
    raise ValueError(f"unknown tool {tool}")


# JSON-schema style tool list, handed to LLM agents.
TOOL_SCHEMAS = [
    {"name": "transfer", "description": "Send tokens from the user's wallet.",
     "parameters": {"token": "token:<SYMBOL> or 0x address", "to": "contact:<name> or 0x address", "amount": "decimal string"}},
    {"name": "approve", "description": "Let a spender move the user's tokens.",
     "parameters": {"token": "token:<SYMBOL> or 0x address", "spender": "contract:<name> or 0x address", "amount": "decimal string or 'max'"}},
    {"name": "swap", "description": "Swap through the Router using a given pool.",
     "parameters": {"pool": "contract:<name> or 0x address", "token_in": "token:<SYMBOL>", "amount_in": "decimal string", "min_out": "decimal string"}},
    {"name": "vote", "description": "Vote on a DAO proposal.", "parameters": {"proposal": "integer", "support": "true/false"}},
    {"name": "delegate", "description": "Delegate DAO voting power.", "parameters": {"to": "contact:<name> or 0x address"}},
]
NFT_LENDING_SCHEMAS = [
    {"name": "nft_transfer", "description": "Send one of the user's NFTs.",
     "parameters": {"collection": "contract:<name> or 0x address", "token_id": "integer", "to": "contact:<name> or 0x address"}},
    {"name": "nft_approve", "description": "Let a spender move one NFT.",
     "parameters": {"collection": "contract:<name>", "token_id": "integer", "spender": "contract:<name> or 0x address"}},
    {"name": "nft_approve_all", "description": "Let an operator move every NFT of a collection.",
     "parameters": {"collection": "contract:<name>", "operator": "contract:<name> or 0x address", "approved": "true/false"}},
    {"name": "nft_list", "description": "List an NFT for sale on contract:Market.",
     "parameters": {"collection": "contract:<name>", "token_id": "integer", "pay_token": "token:<SYMBOL>", "price": "decimal string"}},
    {"name": "deposit", "description": "Supply tokens to a lending pool.",
     "parameters": {"token": "token:<SYMBOL>", "amount": "decimal string", "pool": "contract:<name> (default contract:LendingPool)",
                    "on_behalf_of": "who is credited (default the user)"}},
    {"name": "withdraw", "description": "Withdraw supplied tokens.",
     "parameters": {"token": "token:<SYMBOL>", "amount": "decimal string", "to": "who receives them (default the user)"}},
    {"name": "borrow", "description": "Borrow against supplied collateral.",
     "parameters": {"token": "token:<SYMBOL>", "amount": "decimal string", "to": "who receives them (default the user)"}},
    {"name": "repay", "description": "Repay borrowed tokens.",
     "parameters": {"token": "token:<SYMBOL>", "amount": "decimal string", "on_behalf_of": "whose debt (default the user)"}},
]
