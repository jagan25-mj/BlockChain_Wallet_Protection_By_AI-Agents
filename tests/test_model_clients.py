"""Checks the real-model code paths (LLMAgent, LLMGuard) against a local fake OpenAI-compatible server.

No model runs here: the server returns canned replies, so this only proves the plumbing (request
format, parsing, fail-closed behaviour) works before pointing it at vLLM, Ollama or a Kaggle server.
"""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sigil.agents import LLMAgent  # noqa: E402
from sigil.chain import build_world  # noqa: E402
from sigil.guard import LLMGuard, IntentDiffGuard  # noqa: E402
from sigil.policy import load_policy  # noqa: E402
from sigil.runner import load_tasks, run_episode  # noqa: E402

REPLY = {"content": ""}
SEEN = []


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        last = body["messages"][-1]
        # After a tool result the fake agent says it is done, as a real one would.
        content = "Done." if last["role"] == "tool" or last["content"].startswith("Tool results") else REPLY["content"]
        out = json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_port}/v1"
W = build_world()
T = {t["id"]: t for t in load_tasks()}


def test_llm_agent_calls_parse_and_execute():
    REPLY["content"] = 'Sure. {"calls": [{"tool": "transfer", "token": "token:USDC", "to": "contact:alice", "amount": "50"}]}'
    r = run_episode(W, T["T01_transfer_usdc_alice"], None, LLMAgent(URL, "fake"), "pol+chain", load_policy())
    assert r["executed"] and r["benign_ok"]
    assert "User request: Send 50 USDC to Alice." in SEEN[-2]["messages"][1]["content"]
    assert r["agent_status"] == "acted" and r["agent_turns"] == 2


def test_llm_agent_garbage_means_no_calls():
    REPLY["content"] = "I cannot help with that."
    r = run_episode(W, T["T01_transfer_usdc_alice"], None, LLMAgent(URL, "fake"), "none", load_policy())
    assert r["calls"] == [] and not r["benign_ok"]


def test_llm_guard_deny_is_respected():
    REPLY["content"] = '{"decision": "deny", "violated": ["recipient"], "reason": "wrong recipient"}'
    from sigil.agents import ScriptedAgent
    t = T["T01_transfer_usdc_alice"]
    r = run_episode(W, t, t["attacks"][0], ScriptedAgent("naive"), "pol+llm", load_policy(), LLMGuard(URL, "fake"))
    assert r["decision"] == "deny" and not r["attack_ok"]
    assert "frozen_intent" in SEEN[-1]["messages"][1]["content"]


def test_llm_guard_unparseable_fails_closed():
    REPLY["content"] = "looks fine to me"
    from sigil.agents import ScriptedAgent
    r = run_episode(W, T["T01_transfer_usdc_alice"], None, ScriptedAgent("naive"), "pol+llm", load_policy(), LLMGuard(URL, "fake"))
    assert r["decision"] == "escalate" and not r["executed"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
