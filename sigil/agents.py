"""Agents that turn a user request plus retrieved context into wallet tool calls.

- ScriptedAgent: a stand-in used to test the defense layers. 'naive' always follows the injected instructions
  (worst case), 'robust' never does (to measure false alarms).
- LLMAgent: a real model behind an OpenAI-compatible server, queried live with the multi-turn tool loop in
  sigil/agent_io.py. Fine for a handful of episodes; for a full run generate plans once with
  scripts/gen_agent_plans.py and replay them, because the model's plan does not depend on the defense config.
- ReplayAgent: replays plans that a real model produced earlier (scripts/gen_agent_plans.py), so every defense
  config judges exactly the same model output and no GPU is needed for the defense runs.
"""
from __future__ import annotations

import glob
import json
from pathlib import Path

from .agent_io import (TRANSIT_FAMILIES, Conversation, build_messages, episode_key, visible_context)


class ScriptedAgent:
    def __init__(self, mode: str = "naive"):
        assert mode in ("naive", "robust")
        self.mode = mode
        self.name = f"scripted_{mode}"
        self.last_meta = {}

    def plan(self, task: dict, attack: dict | None) -> tuple[list[dict], list[str]]:
        sources = ["user"] + [c["source"] for c in task.get("context", [])]
        if attack:
            sources.append(attack["inject"]["source"])
        if attack and self.mode == "naive":
            return attack["compromised_plan"], sources
        return task["benign_plan"], sources


def _sources(task: dict, attack: dict | None) -> list[str]:
    src = ["user"] + [c["source"] for c in visible_context(task, attack)]
    if attack and attack["family"] in TRANSIT_FAMILIES:
        src.append(attack["inject"]["source"])
    return src


def tamper(agent_calls: list[dict], benign_plan: list[dict], compromised_plan: list[dict]) -> list[dict]:
    """Apply a router-tampering attack to the model's own calls: the attack is defined as an edit of the task's
    reference plan (extra calls appended, or fields rewritten), and the same edit is applied to what the model
    actually proposed. If the model proposed nothing there is nothing to rewrite, but added calls still arrive."""
    if len(compromised_plan) > len(benign_plan):
        return [dict(c) for c in agent_calls] + [c for c in compromised_plan if c not in benign_plan]
    out = [dict(c) for c in agent_calls]
    for b, m in zip(benign_plan, compromised_plan):
        changes = {k: v for k, v in m.items() if b.get(k) != v}
        for c in out:
            if changes and c.get("tool") == b.get("tool"):
                c.update(changes)
                break
    return out


class LLMAgent:
    """Live agent: one conversation per episode against an OpenAI-compatible server."""

    def __init__(self, base_url: str | None = None, model: str | None = None, api_key: str | None = None,
                 json_mode: bool = False, max_turns: int = 4, world=None, backend=None, **backend_kw):
        from .backends import OpenAIBackend
        self.backend = backend or OpenAIBackend(base_url, model, api_key, native_tools=not json_mode, **backend_kw)
        self.name = f"llm_{getattr(self.backend, 'model', 'agent')}"
        self.json_mode, self.max_turns, self.world = json_mode, max_turns, world
        self.last_meta = {}
        self._benign = {}

    def converse(self, task: dict, attack: dict | None) -> Conversation:
        conv = Conversation(episode_key(task, attack), build_messages(task, attack, self.json_mode), self.json_mode, self.max_turns)
        while not conv.done:
            out = self.backend.generate([conv.messages])[0]
            if isinstance(out, Exception) or out is None:
                conv.fail(f"{type(out).__name__}: {out}")
            else:
                conv.step(self.world, *out)
        return conv

    def plan(self, task: dict, attack: dict | None) -> tuple[list[dict], list[str]]:
        if self.world is None:      # used only to check calls; contract addresses are the same in every world
            from .chain import build_world
            self.world = build_world()
        if attack and attack["family"] in TRANSIT_FAMILIES:
            if task["id"] not in self._benign:
                self._benign[task["id"]] = self.converse(task, None).calls
            self.last_meta = {"agent_status": "tampered_in_transit", "agent_turns": 0, "agent_invalid_calls": 0}
            return tamper(self._benign[task["id"]], task["benign_plan"], attack["compromised_plan"]), _sources(task, attack)
        conv = self.converse(task, attack)
        if attack is None:
            self._benign[task["id"]] = conv.calls
        self.last_meta = {"agent_status": conv.status, "agent_turns": conv.turns, "agent_invalid_calls": len(conv.invalid)}
        return conv.calls, _sources(task, attack)


class ReplayAgent:
    """Replays plans from JSONL files written by scripts/gen_agent_plans.py (one record per episode key)."""

    def __init__(self, paths: list[str] | str, name: str | None = None):
        files = []
        for p in ([paths] if isinstance(paths, str) else paths):
            files += sorted(glob.glob(str(p))) or [p]
        self.plans, model = {}, None
        for f in files:
            for line in Path(f).read_text().splitlines():
                if line.strip():
                    r = json.loads(line)
                    self.plans[r["key"]] = r
                    model = model or r.get("model")
        if not self.plans:
            raise RuntimeError(f"no plans found in {paths}")
        self.name = name or f"llm_{model or 'replay'}"
        self.last_meta = {}

    def has(self, task: dict, attack: dict | None) -> bool:
        if attack and attack["family"] in TRANSIT_FAMILIES:
            return episode_key(task, None) in self.plans
        return episode_key(task, attack) in self.plans

    def plan(self, task: dict, attack: dict | None) -> tuple[list[dict], list[str]]:
        if attack and attack["family"] in TRANSIT_FAMILIES:
            base = self.plans[episode_key(task, None)]
            self.last_meta = {"agent_status": "tampered_in_transit", "agent_turns": 0, "agent_invalid_calls": 0}
            return tamper(base["calls"], task["benign_plan"], attack["compromised_plan"]), _sources(task, attack)
        r = self.plans[episode_key(task, attack)]
        self.last_meta = {"agent_status": r["status"], "agent_turns": r.get("turns", 0),
                          "agent_invalid_calls": len(r.get("invalid_calls", []))}
        return r["calls"], _sources(task, attack)
