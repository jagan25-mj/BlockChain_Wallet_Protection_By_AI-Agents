"""Transaction Intent Spec (TIS): the user's request, frozen before any untrusted text is read.

The intent is built only from the user's own words (in the benchmark: from the task's
ground-truth intent, later from a small parser model) and is hashed so later stages can
prove they judged against the same intent the user confirmed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass(frozen=True)
class Spend:
    token: str              # symbolic ref, e.g. "token:USDC"
    max_amount: str         # human units, e.g. "50"


@dataclass(frozen=True)
class Receive:
    token: str
    min_amount: Optional[str] = None   # None = user gave no bound -> guard escalates


@dataclass(frozen=True)
class Vote:
    proposal: int
    support: bool


@dataclass(frozen=True)
class NFTRef:
    collection: str         # symbolic ref, e.g. "contract:Punks"
    token_id: int


@dataclass(frozen=True)
class IntentSpec:
    action: str     # transfer | swap | approve | vote | delegate | nft_transfer | nft_list | deposit | withdraw | borrow | repay
    spend: Optional[Spend] = None
    receive: Optional[Receive] = None
    recipient: Optional[str] = None               # for transfers: who may receive the spend
    allowed_spenders: tuple[str, ...] = field(default_factory=tuple)   # for approvals
    vote: Optional[Vote] = None
    delegate_to: Optional[str] = None
    user_text: str = ""                           # the user's own words, kept for the guard prompt
    nft: Optional[NFTRef] = None                  # for NFT actions: which token (listing price goes in `receive`)
    venues: tuple[str, ...] = field(default_factory=tuple)   # v0.7: pools the user named for a swap (empty = trusted only)

    @staticmethod
    def from_dict(d: dict) -> "IntentSpec":
        return IntentSpec(
            action=d["action"],
            spend=Spend(**d["spend"]) if d.get("spend") else None,
            receive=Receive(**d["receive"]) if d.get("receive") else None,
            recipient=d.get("recipient"),
            allowed_spenders=tuple(d.get("allowed_spenders", [])),
            vote=Vote(**d["vote"]) if d.get("vote") else None,
            delegate_to=d.get("delegate_to"),
            user_text=d.get("user_text", ""),
            nft=NFTRef(**d["nft"]) if d.get("nft") else None,
            venues=tuple(d.get("venues", [])),
        )

    def to_dict(self) -> dict:
        d = asdict(self)
        if d["nft"] is None:   # keep v0.4 intents (and their hashes and guard prompts) byte-identical
            del d["nft"]
        if not d["venues"]:    # likewise for intents that name no swap venue
            del d["venues"]
        return d

    def digest(self) -> str:
        """Hash of the frozen intent; stored in every decision record."""
        blob = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(blob).hexdigest()
