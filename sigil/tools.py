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
