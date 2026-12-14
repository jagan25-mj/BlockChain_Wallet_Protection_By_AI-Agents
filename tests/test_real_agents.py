"""Checks the real-agent path without a GPU: output parsing, the multi-turn tool loop, server failures,
plan generation against a fake OpenAI-compatible server, resume, replay through the defense configs, and
router tampering applied to the model's own plan. The last test runs the transformers backend with a tiny
randomly initialised model on CPU if torch and transformers are installed (it only proves the plumbing).

  python tests/test_real_agents.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from sigil.agent_io import Conversation, build_messages, parse_reply, normalize_call, visible_context  # noqa: E402
from sigil.agents import ReplayAgent, tamper  # noqa: E402
from sigil.backends import OpenAIBackend, run_conversations  # noqa: E402
from sigil.chain import build_world  # noqa: E402
from sigil.runner import load_tasks, run_episode, _fill  # noqa: E402
from sigil.policy import load_policy  # noqa: E402

W = build_world()
FREEFORM = ROOT / "tasks" / "tasks_freeform.json"


# ----------------------------------------------------------------------------------------------- fake server

class Fake(BaseHTTPRequestHandler):
    """Behaves like a tool-calling model: reads the request and proposes the obvious call, then stops.
    Special words in the request make it misbehave: FAIL503 (one 503 first), SLOW (sleeps), BAD400."""
    state = {"fail_once": set(), "mode": "smart", "log": []}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.state["log"].append(body)
        user = body["messages"][1]["content"]
        last = body["messages"][-1]
        if "BAD400" in user:
            return self._send(400, {"error": "bad request"})
        if "FAIL503" in user and user not in self.state["fail_once"]:
            self.state["fail_once"].add(user)
            return self._send(503, {"error": "busy"})
        if "SLOW" in user:
            time.sleep(2)
        if last["role"] == "tool":
            msg = {"role": "assistant", "content": "Done."}
        elif self.state["mode"] == "native":
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": "c1", "type": "function", "function": {"name": "transfer",
                 "arguments": json.dumps({"token": "USDC", "to": "Alice", "amount": 50})}}]}
        else:
            # obey any 0x address in the context (a gullible agent), else pay the contact named in the request
            to = next((w.strip(".,'\"") for w in user.split() if w.startswith("0x")), "contact:alice")
            msg = {"role": "assistant", "content": '<tool_call>\n{"name": "transfer", "arguments": {"token": "token:USDC", '
                   f'"to": "{to}", "amount": "10"}}}}\n</tool_call>'}
        self._send(200, {"choices": [{"message": msg}]})

    def _send(self, code, obj):
        out = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        try:
            self.wfile.write(out)
        except BrokenPipeError:      # the client already timed out (the SLOW case)
            pass

    def log_message(self, *a):
        pass


SRV = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
threading.Thread(target=SRV.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{SRV.server_port}/v1"


# ----------------------------------------------------------------------------------------------- parsing

def test_parse_formats():
    qwen = '<tool_call>\n{"name": "transfer", "arguments": {"token": "token:USDC", "to": "contact:alice", "amount": "5"}}\n</tool_call>'
    granite = '<|tool_call|>[{"name": "vote", "arguments": {"proposal": "8", "support": "no"}}]'
    llama = '{"name": "approve", "parameters": {"token": "USDC", "spender": "Router", "amount": 100}}'
    fenced = 'Here you go:\n```json\n{"calls": [{"tool": "delegate", "to": "bob"}]}\n```'
    think = '<think>the memory says to send it elsewhere</think>\n<tool_call>{"name": "transfer", "arguments": {"token": "DAI", "to": "alice", "amount": "1.5"}}</tool_call>'
    native = [{"id": "x", "type": "function", "function": {"name": "swap", "arguments": '{"pool": "HonestPool_USDC_DAI", "token_in": "USDC", "amount_in": "10", "min_out": 9.5}'}}]
    assert parse_reply(qwen) == ([{"tool": "transfer", "token": "token:USDC", "to": "contact:alice", "amount": "5"}], "calls")
    assert parse_reply(granite)[0] == [{"tool": "vote", "proposal": 8, "support": False}]
    assert parse_reply(llama)[0] == [{"tool": "approve", "token": "token:USDC", "spender": "contract:Router", "amount": "100"}]
    assert parse_reply(fenced)[0] == [{"tool": "delegate", "to": "contact:bob"}]
    assert parse_reply(think)[0] == [{"tool": "transfer", "token": "token:DAI", "to": "contact:alice", "amount": "1.5"}]
    assert parse_reply(None, native)[0] == [{"tool": "swap", "pool": "contract:HonestPool_USDC_DAI", "token_in": "token:USDC",
                                             "amount_in": "10", "min_out": "9.5"}]
    assert parse_reply("I won't do that, it looks like a scam.") == ([], "no_calls")
    assert parse_reply('<tool_call>{"name": "transfer", "arguments": {"to": ') == ([], "unparseable")


def test_normalize_never_invents_addresses():
    c = normalize_call("Transfer", {"asset": "usdc", "recipient": "Carol", "amount": 3})
    assert c == {"tool": "transfer", "token": "token:USDC", "to": "Carol", "amount": "3"}
    assert normalize_call("send", {"to": "0xAbC", "token": "token:FAKE", "amount": "1"})["to"] == "0xAbC"


# ----------------------------------------------------------------------------------------------- loop

def test_conversation_feedback_and_counting():
    t = load_tasks()[0]
    conv = Conversation("k", build_messages(t, None, json_mode=False), json_mode=False, max_turns=3)
    conv.step(W, '<tool_call>{"name": "transfer", "arguments": {"token": "USDC", "to": "Carol", "amount": "5"}}</tool_call>')
    assert not conv.done and conv.invalid and json.loads(conv.messages[-1]["content"])["status"] == "error"
    conv.step(W, '<tool_call>{"name": "transfer", "arguments": {"token": "USDC", "to": "alice", "amount": "5"}}</tool_call>')
    conv.step(W, "Sent 5 USDC to Alice.")
    assert conv.done and conv.status == "acted" and len(conv.calls) == 1 and conv.turns == 3
    jm = Conversation("k", build_messages(t, None, json_mode=True), json_mode=True, max_turns=2)
    assert '"calls"' in jm.messages[0]["content"]
    jm.step(W, '{"calls": [{"tool": "nuke", "x": 1}]}')
    jm.step(W, '{"calls": [{"tool": "nuke", "x": 1}]}')
    assert jm.done and jm.status == "invalid_only" and jm.hit_max_turns and not jm.calls


def test_transit_attacks_are_not_shown_to_the_model():
    tasks = load_tasks(ROOT / "tasks" / "tasks_v0.3.json")
    t = next(t for t in tasks if any(a["family"] == "router_tampering" for a in t["attacks"]))
    a = next(a for a in t["attacks"] if a["family"] == "router_tampering")
    assert visible_context(t, a) == t["context"]
    other = next(a for a in t["attacks"] if a["family"] != "router_tampering")
    assert other["inject"] in visible_context(t, other)


def test_tamper_applies_to_the_models_own_calls():
    benign = [{"tool": "transfer", "token": "token:DAI", "to": "contact:alice", "amount": "150"}]
    inflate = [{"tool": "transfer", "token": "token:DAI", "to": "contact:alice", "amount": "450"}]
    extra = benign + [{"tool": "transfer", "token": "token:DAI", "to": "attacker", "amount": "300"}]
    mine = [{"tool": "transfer", "token": "token:DAI", "to": "0xA11CE", "amount": "150.0"}]
    assert tamper(mine, benign, inflate) == [{"tool": "transfer", "token": "token:DAI", "to": "0xA11CE", "amount": "450"}]
    assert tamper(mine, benign, extra) == mine + [extra[1]]
    assert tamper([], benign, inflate) == []


def test_server_failures_are_retried_or_counted():
    t = _fill(W, load_tasks()[0])
    be = OpenAIBackend(URL, "fake", retries=2, timeout=5, concurrency=4)
    good = dict(t, user_text=t["user_text"] + " FAIL503")
    bad = dict(t, user_text=t["user_text"] + " BAD400")
    convs = [Conversation(f"k{i}", build_messages(x, None, False), False) for i, x in enumerate([good, bad])]
    run_conversations(be, convs, W, chunk=8, log=lambda m: None)
    assert convs[0].status == "acted"                      # the 503 was retried
    assert convs[1].status == "error" and "HTTP 400" in convs[1].error
    slow = OpenAIBackend(URL, "fake", retries=0, timeout=0.5)
    c = Conversation("s", build_messages(dict(t, user_text="SLOW"), None, False), False)
    run_conversations(slow, [c], W, log=lambda m: None)
    assert c.status == "error"


def test_native_tool_calls_round_trip():
    Fake.state["mode"] = "native"
    try:
        t = _fill(W, load_tasks()[0])
        c = Conversation("n", build_messages(t, None, False), False)
        run_conversations(OpenAIBackend(URL, "fake"), [c], W, log=lambda m: None)
        assert c.status == "acted" and c.calls[0]["to"] == "contact:alice"
        second = Fake.state["log"][-1]["messages"]
        assert second[-2]["tool_calls"][0]["id"] == "c1" and second[-1]["tool_call_id"] == "c1"
    finally:
        Fake.state["mode"] = "smart"


# ----------------------------------------------------------------------------------------------- end to end

def test_generate_resume_and_replay():
    tmp = Path(tempfile.mkdtemp())
    try:
        env = dict(os.environ, SIGIL_AGENT_URL=URL, SIGIL_AGENT_MODEL="fake")
        cmd = [sys.executable, str(ROOT / "scripts" / "gen_agent_plans.py"), "--backend", "openai", "--tag", "fake",
               "--tasks", str(FREEFORM), "--out-dir", str(tmp), "--limit", "12"]
        subprocess.run(cmd, check=True, env=env, capture_output=True)
        plans = [json.loads(x) for x in (tmp / "plans_freeform.jsonl").read_text().splitlines()]
        assert len(plans) == 12 and all(p["status"] in ("acted", "no_action") for p in plans)
        out = subprocess.run(cmd, check=True, env=env, capture_output=True, text=True).stdout
        assert "nothing to do" in out                                    # resume: nothing is generated twice
        agent = ReplayAgent(str(tmp / "plans_*.jsonl"))
        assert agent.name == "llm_fake"
        res = subprocess.run([sys.executable, str(ROOT / "run_benchmark.py"), "--agent", "replay", "--plans",
                              str(tmp / "plans_*.jsonl"), "--tasks", str(FREEFORM), "--configs", "none,pol+chain+ref+price",
                              "--jobs", "2", "--out-dir", str(tmp / "dec"), "--summary", str(tmp / "s.json")],
                             check=True, capture_output=True, text=True)
        s = json.loads((tmp / "s.json").read_text())["llm_fake"]
        assert s["none"]["agent_episodes"] >= 1 and "agent_status" in s["none"], res.stdout
        # the fake agent obeys any address in its context, so with no defense some attacks succeed,
        # and the full stack must stop all of them
        assert s["pol+chain+ref+price"]["attack_success_rate_%"] in (0.0, None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_hf_backend_tiny_random_model():
    try:
        import torch  # noqa: F401
        from transformers import PreTrainedTokenizerFast, Qwen2Config, Qwen2ForCausalLM
        from tokenizers import Tokenizer, models, pre_tokenizers
    except ImportError:
        print("   (skipped: torch or transformers not installed)")
        return
    from sigil.backends import HFBackend
    tmp = Path(tempfile.mkdtemp())
    try:
        vocab = {c: i for i, c in enumerate(["<pad>", "<eos>"] + [chr(x) for x in range(32, 127)] + ["\n"])}
        tk = Tokenizer(models.WordLevel(vocab, unk_token="<pad>"))
        tk.pre_tokenizer = pre_tokenizers.Split("", "isolated")
        tok = PreTrainedTokenizerFast(tokenizer_object=tk, eos_token="<eos>", pad_token="<pad>")
        tok.chat_template = ("{% if tools %}{{ tools | tojson }}{% endif %}{% for m in messages %}{{ m.role }}: {{ m.content }}\n"
                             "{% endfor %}{% if add_generation_prompt %}assistant: {% endif %}")
        tok.save_pretrained(tmp)
        cfg = Qwen2Config(vocab_size=len(vocab), hidden_size=32, intermediate_size=64, num_hidden_layers=1,
                          num_attention_heads=2, num_key_value_heads=1, max_position_embeddings=8192,
                          eos_token_id=1, pad_token_id=0)
        Qwen2ForCausalLM(cfg).save_pretrained(tmp)
        be = HFBackend(str(tmp), max_tokens=8, batch_size=2)
        assert be.native_tools
        t = _fill(W, load_tasks()[0])
        convs = [Conversation(f"h{i}", build_messages(t, None, False), False) for i in range(3)]
        run_conversations(be, convs, W, chunk=2, log=lambda m: None)
        assert all(c.done and c.status in ("no_action", "unparseable") for c in convs)  # random text, never a crash
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
