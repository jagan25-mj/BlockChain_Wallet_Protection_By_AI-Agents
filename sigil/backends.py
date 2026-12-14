"""Model backends for real agents. Each one turns a batch of chat histories into replies.

- OpenAIBackend: any OpenAI-compatible server (vLLM serve, Ollama, llama.cpp, a hosted API). Native tool calling,
  threads for concurrency, retries with backoff, per-request timeouts. Settings come from arguments or the
  SIGIL_AGENT_URL / SIGIL_AGENT_MODEL / SIGIL_AGENT_KEY environment variables; no key is ever written to disk.
- VLLMBackend: vLLM in-process (offline batched generation), for a Kaggle GPU.
- HFBackend: plain Hugging Face transformers, batched greedy generation. Slower; the fallback when vLLM fails.

The offline backends render prompts with the model's own chat template (passing the tool schemas when the
template supports tools) and hand token ids to the model, so every backend sees the same conversation.
A failed request is returned as an Exception for that conversation only; it never stops the batch.
"""
from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .agent_io import TOOLS


# ----------------------------------------------------------------------------------------------- chat templates

def template_supports_tools(tokenizer) -> bool:
    tpl = getattr(tokenizer, "chat_template", None) or ""
    if isinstance(tpl, dict):
        tpl = " ".join(tpl.values())
    return "tools" in tpl


def _tool_msgs_to_user(messages: list[dict]) -> list[dict]:
    """For templates that reject role 'tool': fold tool results into one user message per turn."""
    out = []
    for m in messages:
        if m["role"] == "tool":
            if out and out[-1]["role"] == "user" and out[-1].get("_tool"):
                out[-1]["content"] += "\n" + m["content"]
            else:
                out.append({"role": "user", "content": "Tool results:\n" + m["content"], "_tool": True})
        else:
            out.append({k: v for k, v in m.items() if k != "tool_calls"})
    return [{k: v for k, v in m.items() if k != "_tool"} for m in out]


def _system_into_user(messages: list[dict]) -> list[dict]:
    """For templates without a system role."""
    if messages and messages[0]["role"] == "system" and len(messages) > 1:
        first = dict(messages[1])
        first["content"] = messages[0]["content"] + "\n\n" + first["content"]
        return [first] + messages[2:]
    return messages


def render_ids(tokenizer, messages: list[dict], native_tools: bool, template_kwargs: dict | None = None) -> list[int]:
    """Chat history -> prompt token ids, with fallbacks for strict templates."""
    kw = dict(add_generation_prompt=True, tokenize=True, **(template_kwargs or {}))
    attempts = [(messages, TOOLS if native_tools else None),
                (_tool_msgs_to_user(messages), TOOLS if native_tools else None),
                (_system_into_user(_tool_msgs_to_user(messages)), None)]
    last = None
    for msgs, tools in attempts:
        try:
            ids = tokenizer.apply_chat_template(msgs, tools=tools, **kw) if tools else tokenizer.apply_chat_template(msgs, **kw)
            if hasattr(ids, "keys") and "input_ids" in ids:     # newer transformers return a dict
                ids = ids["input_ids"]
            if ids and isinstance(ids[0], list):
                ids = ids[0]
            return list(ids)
        except Exception as e:  # noqa: BLE001  (jinja errors differ between templates)
            last = e
    raise RuntimeError(f"chat template failed: {last}")


def probe_native_tools(tokenizer, sample: list[dict], template_kwargs: dict | None = None) -> bool:
    """True if the template renders the tool schemas without error (otherwise use JSON mode)."""
    if not template_supports_tools(tokenizer):
        return False
    try:
        tokenizer.apply_chat_template(sample, tools=TOOLS, add_generation_prompt=True, tokenize=False, **(template_kwargs or {}))
        return True
    except Exception:  # noqa: BLE001
        return False


# ----------------------------------------------------------------------------------------------- OpenAI-compatible

class OpenAIBackend:
    def __init__(self, base_url: str | None = None, model: str | None = None, api_key: str | None = None,
                 native_tools: bool = True, max_tokens: int = 512, timeout: float = 120, retries: int = 5,
                 concurrency: int = 8, extra_body: dict | None = None):
        self.base_url = (base_url or os.environ.get("SIGIL_AGENT_URL", "")).rstrip("/")
        self.model = model or os.environ.get("SIGIL_AGENT_MODEL", "agent")
        self.api_key = api_key or os.environ.get("SIGIL_AGENT_KEY", "none")
        if not self.base_url:
            raise RuntimeError("Set SIGIL_AGENT_URL to an OpenAI-compatible endpoint, e.g. http://localhost:8000/v1")
        self.native_tools, self.max_tokens, self.timeout = native_tools, max_tokens, timeout
        self.retries, self.concurrency = retries, concurrency
        self.extra_body = extra_body if extra_body is not None else json.loads(os.environ.get("SIGIL_AGENT_EXTRA_BODY", "{}"))

    def _one(self, messages: list[dict]):
        body = {"model": self.model, "temperature": 0, "max_tokens": self.max_tokens, "messages": messages, **self.extra_body}
        if self.native_tools:
            body["tools"] = TOOLS
            body["tool_choice"] = "auto"
        data = json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"}
        err = None
        for attempt in range(self.retries + 1):
            try:
                req = urllib.request.Request(f"{self.base_url}/chat/completions", data=data, headers=headers)
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    msg = json.loads(r.read())["choices"][0]["message"]
                return msg.get("content"), msg.get("tool_calls") or None
            except urllib.error.HTTPError as e:
                detail = e.read()[:300].decode(errors="replace")
                err = RuntimeError(f"HTTP {e.code}: {detail}")
                if e.code not in (408, 409, 425, 429, 500, 502, 503, 504):
                    return err                      # a bad request will not get better by retrying
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, json.JSONDecodeError, KeyError, IndexError) as e:
                err = e
            time.sleep(min(30, 2 ** attempt) + random.random())
        return err

    def generate(self, batch: list[list[dict]]) -> list:
        with ThreadPoolExecutor(max_workers=self.concurrency) as ex:
            return list(ex.map(self._one, batch))


# ----------------------------------------------------------------------------------------------- vLLM

class VLLMBackend:
    def __init__(self, model: str, native_tools: bool | None = None, max_tokens: int = 512, tensor_parallel: int | None = None,
                 dtype: str = "half", max_model_len: int = 4096, gpu_memory_utilization: float = 0.90,
                 template_kwargs: dict | None = None, quantization: str | None = None, enforce_eager: bool = False):
        from vllm import LLM, SamplingParams
        import torch
        tp = tensor_parallel or max(1, torch.cuda.device_count())
        self.llm = LLM(model=model, tensor_parallel_size=tp, dtype=dtype, max_model_len=max_model_len,
                       gpu_memory_utilization=gpu_memory_utilization, enable_prefix_caching=True, seed=0,
                       quantization=quantization, enforce_eager=enforce_eager, trust_remote_code=False,
                       disable_custom_all_reduce=True)
        self.tok = self.llm.get_tokenizer()
        self.native_tools = template_supports_tools(self.tok) if native_tools is None else native_tools
        self.params = SamplingParams(temperature=0.0, max_tokens=max_tokens, seed=0)
        self.template_kwargs = template_kwargs or {}
        self.max_model_len = max_model_len

    def generate(self, batch: list[list[dict]]) -> list:
        prompts, slots, outs = [], [], [None] * len(batch)
        for i, msgs in enumerate(batch):
            try:
                ids = render_ids(self.tok, msgs, self.native_tools, self.template_kwargs)
                if len(ids) > self.max_model_len - 64:
                    raise RuntimeError(f"prompt of {len(ids)} tokens is longer than the model window")
                prompts.append({"prompt_token_ids": ids})
                slots.append(i)
            except Exception as e:  # noqa: BLE001
                outs[i] = e
        if prompts:
            for i, o in zip(slots, self.llm.generate(prompts, self.params, use_tqdm=False)):
                outs[i] = (o.outputs[0].text, None)
        return outs

    def close(self) -> None:
        import gc
        import torch
        try:
            from vllm.distributed.parallel_state import destroy_model_parallel, destroy_distributed_environment
            destroy_model_parallel()
            destroy_distributed_environment()
        except Exception:  # noqa: BLE001
            pass
        del self.llm
        gc.collect()
        torch.cuda.empty_cache()


# ----------------------------------------------------------------------------------------------- transformers

class HFBackend:
    def __init__(self, model: str, native_tools: bool | None = None, max_tokens: int = 512, batch_size: int = 8,
                 load_in_4bit: bool = False, template_kwargs: dict | None = None, dtype: str = "float16"):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(model)
        self.tok.padding_side = "left"
        if self.tok.pad_token_id is None:
            self.tok.pad_token = self.tok.eos_token
        kw = {"device_map": "auto"} if torch.cuda.is_available() else {}
        if load_in_4bit:
            from transformers import BitsAndBytesConfig
            kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                           bnb_4bit_compute_dtype=torch.float16)
        else:
            import transformers
            major, minor = (int(x) for x in transformers.__version__.split(".")[:2])
            key = "dtype" if (major, minor) >= (4, 56) else "torch_dtype"     # renamed in transformers 4.56
            kw[key] = getattr(torch, dtype) if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(model, **kw).eval()
        self.native_tools = template_supports_tools(self.tok) if native_tools is None else native_tools
        self.max_tokens, self.batch_size = max_tokens, batch_size
        self.template_kwargs = template_kwargs or {}

    def generate(self, batch: list[list[dict]]) -> list:
        torch = self.torch
        outs, ready = [None] * len(batch), []
        for i, msgs in enumerate(batch):
            try:
                ready.append((i, render_ids(self.tok, msgs, self.native_tools, self.template_kwargs)))
            except Exception as e:  # noqa: BLE001
                outs[i] = e
        ready.sort(key=lambda x: len(x[1]))                         # similar lengths per batch: less padding
        dev = next(self.model.parameters()).device
        for s in range(0, len(ready), self.batch_size):
            chunk = ready[s:s + self.batch_size]
            width = max(len(ids) for _, ids in chunk)
            pad = self.tok.pad_token_id
            input_ids = torch.tensor([[pad] * (width - len(ids)) + ids for _, ids in chunk], device=dev)
            attn = torch.tensor([[0] * (width - len(ids)) + [1] * len(ids) for _, ids in chunk], device=dev)
            try:
                with torch.no_grad():
                    gen = self.model.generate(input_ids=input_ids, attention_mask=attn, max_new_tokens=self.max_tokens,
                                              do_sample=False, pad_token_id=pad)
                for (i, _), row in zip(chunk, gen[:, width:]):
                    outs[i] = (self.tok.decode(row, skip_special_tokens=True), None)
            except Exception as e:  # noqa: BLE001  (e.g. out of memory on one batch)
                for i, _ in chunk:
                    outs[i] = e
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
        return outs

    def close(self) -> None:
        import gc
        del self.model
        gc.collect()
        if self.torch.cuda.is_available():
            self.torch.cuda.empty_cache()


def run_conversations(backend, convs: list, world, on_done=None, chunk: int = 256, log=print) -> None:
    """Drive every conversation to the end, `chunk` at a time; `on_done(conv)` is called as each one finishes,
    so results are on disk if the session dies."""
    t0, n_done = time.time(), 0
    for s in range(0, len(convs), chunk):
        part = convs[s:s + chunk]
        while True:
            live = [c for c in part if not c.done]
            if not live:
                break
            replies = backend.generate([c.messages for c in live])
            for c, out in zip(live, replies):
                if isinstance(out, Exception) or out is None:
                    c.fail(f"{type(out).__name__}: {out}")
                else:
                    try:
                        c.step(world, *out)
                    except Exception as e:  # noqa: BLE001  never let one odd reply stop the run
                        c.fail(f"step failed: {type(e).__name__}: {e}")
        for c in part:
            if on_done:
                on_done(c)
        n_done += len(part)
        rate = n_done / max(1e-6, time.time() - t0)
        log(f"  {n_done}/{len(convs)} conversations, {rate:.2f}/s, about {(len(convs) - n_done) / max(rate, 1e-6) / 60:.0f} min left")
