#!/usr/bin/env python3
"""Synthetic Ollama checks. Not a full Hermes tool-turn or routing benchmark.

AI attribution: drafted using Codex, November 6, 2026.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

MODEL = "gemma4:e2b-it-q4_K_M"
BASE = "http://127.0.0.1:11434"


def request(path, payload=None):
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(BASE + path, data=body,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=240) as response:
        return json.load(response)


def main():
    record = {"timestamp": datetime.now(timezone.utc).isoformat(),
              "model": MODEL, "requested_context": 65536,
              "thinking": False, "checks": [],
              "scope": "Direct native Ollama API; not a full Hermes agent test."}
    checks = [
        ("synthetic_reply", {
            "messages": [{"role": "user", "content": "Reply with exactly CARDINAL_LOCAL_OK"}],
        }),
        ("native_tool_selection", {
            "messages": [{"role": "user", "content": "Use add_numbers to add 2 and 3. Call the tool rather than doing the addition yourself."}],
            "tools": [{"type": "function", "function": {
                "name": "add_numbers", "description": "Add two integers.",
                "parameters": {"type": "object", "properties": {
                    "a": {"type": "integer"}, "b": {"type": "integer"}},
                    "required": ["a", "b"]}}}],
        }),
    ]
    for name, payload in checks:
        start = time.monotonic()
        try:
            response = request("/api/chat", {
                "model": MODEL, "stream": False, "think": False,
                "keep_alive": "10m", "options": {
                    "num_ctx": 65536, "num_predict": 256, "temperature": 0},
                **payload,
            })
            message = response.get("message", {})
            if name == "synthetic_reply":
                passed = "CARDINAL_LOCAL_OK" in message.get("content", "")
            else:
                passed = any(
                    call.get("function", {}).get("name") == "add_numbers"
                    and call["function"].get("arguments") == {"a": 2, "b": 3}
                    for call in message.get("tool_calls", []))
            result = {"check": name, "passed": passed,
                      "completed": response.get("done", False),
                      "responding_model": response.get("model"),
                      "latency_seconds": round(time.monotonic() - start, 2),
                      "prompt_tokens": response.get("prompt_eval_count"),
                      "output_tokens": response.get("eval_count")}
        except urllib.error.HTTPError as error:
            # The request contains only the fixed synthetic data above.
            body = error.read().decode(errors="replace")
            result = {"check": name, "passed": False, "http_status": error.code,
                      "error": body[:800]}
        except (urllib.error.URLError, TimeoutError) as error:
            result = {"check": name, "passed": False,
                      "error_type": type(error).__name__}
        record["checks"].append(result)
        print(json.dumps(result), flush=True)
        if not result.get("completed"):
            break
    try:
        loaded = request("/api/ps")
        record["loaded_models"] = [
            {k: m.get(k) for k in ["name", "size", "size_vram", "context_length"]}
            for m in loaded.get("models", [])]
    except (urllib.error.URLError, TimeoutError):
        record["loaded_models"] = []
    dest = Path(__file__).resolve().parents[1] / "evidence" / "ollama_initial_test.json"
    dest.write_text(json.dumps(record, indent=2) + "\n")
    return 0 if len(record["checks"]) == 2 and all(x["passed"] for x in record["checks"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
