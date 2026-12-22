"""Minimal client for any OpenAI-compatible chat endpoint (hosted, Ollama, LM Studio, vLLM...).

Settings: LLM_BASE_URL (usually ends in /v1), LLM_MODEL, optional LLM_API_KEY and LLM_TIMEOUT (seconds).
"""
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request

STATS = {"calls": 0, "tokens_in": 0, "tokens_out": 0}


class LLMUnavailable(Exception):
    """Setup or service problem. Stops the run, so an outage is never scored as a bad decision."""


def load_env(path):
    """Read KEY=VALUE lines into the environment. Keep these files out of git."""
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ[key.strip()] = value.strip().strip("\"'")


def chat(messages, retries=4, backoff=2.0):
    """Return (text, usage). Retries rate limits, server errors and timeouts."""
    base, model = os.environ.get("LLM_BASE_URL"), os.environ.get("LLM_MODEL")
    if not base or not model:
        raise LLMUnavailable("set LLM_BASE_URL and LLM_MODEL, or pass --env FILE")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("LLM_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["LLM_API_KEY"]
    data = json.dumps({"model": model, "messages": messages}).encode()
    for attempt in range(retries + 1):
        req = urllib.request.Request(base.rstrip("/") + "/chat/completions", data, headers)
        try:
            with urllib.request.urlopen(req, timeout=float(os.environ.get("LLM_TIMEOUT", 180))) as r:
                body = json.load(r)
            text = body["choices"][0]["message"]["content"] or ""
            break
        except urllib.error.HTTPError as e:
            problem = f"HTTP {e.code}: {e.read(300).decode(errors='replace')}"
            if e.code not in (408, 429) and e.code < 500:
                raise LLMUnavailable(problem) from None
        except (OSError, http.client.HTTPException) as e:  # refused, reset or timed out
            problem = f"can't reach {base}: {e}"
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMUnavailable("the endpoint didn't return a chat completion; check LLM_BASE_URL") from None
        if attempt == retries:
            raise LLMUnavailable(problem)
        time.sleep(backoff * 2 ** attempt)
    usage = body.get("usage") or {}
    STATS["calls"] += 1
    STATS["tokens_in"] += usage.get("prompt_tokens") or 0
    STATS["tokens_out"] += usage.get("completion_tokens") or 0
    return text, usage


def parse_json(text):
    """Parse the outermost JSON object, ignoring <think> blocks, code fences and surrounding prose."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in model output")
    return json.loads(text[start : end + 1])
