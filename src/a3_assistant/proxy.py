"""Bounded OpenAI-compatible task router used as Hermes' custom provider.

AI attribution: initially drafted with Codex, November 6, 2026.
No ChatGPT credentials are used: the cloud adapter is NVIDIA's API-key endpoint.
"""
from dataclasses import dataclass
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
import time

from .routing import Availability, Decision, Route, Task, audit_record, choose

MODELS = ("cardinal-auto", "cardinal-local", "cardinal-cloud", "cardinal-short")


@dataclass(frozen=True)
class Settings:
    cloud_model: str
    local_model: str
    local_url: str
    cloud_key: str
    router_key: str
    state_dir: Path
    socks_proxy: str | None = None
    local_context: int = 65536


class ProviderFailure(Exception):
    def __init__(self, status: int, category: str):
        self.status, self.category = status, category
        super().__init__(category)


def classify(payload: dict, context: int) -> Task:
    """Explicit local-only models outrank all hints in message content.

    The byte-based input estimate deliberately overestimates ordinary English
    token counts, including system prompts and tool schemas. It is a routing
    limit, not a provider-reported usage measurement. Output reservations count.
    """
    model = payload.get("model", "cardinal-auto")
    if model not in MODELS:
        raise ValueError("Unknown virtual model")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a nonempty list")
    latest = next((m.get("content", "") for m in reversed(messages)
                   if isinstance(m, dict) and m.get("role") == "user"), "")
    text = latest if isinstance(latest, str) else ""
    hint = text.strip().lower()
    local_only = model == "cardinal-local" or hint.startswith("local only:")
    # Inspect the user's instruction, not quoted source text or tool results.
    # Deterministic feature rules remain inspectable; this is not an LLM intent
    # model or a detector for confidential content. Unknown tasks prefer cloud.
    instruction = re.split(r"\n\s*\n|\b(?:notes?|source|text|data|document)\s*:",
                           hint, maxsplit=1)[0][:600]
    signals = []
    reasoning = bool(re.search(
        r"\b(?:plan|compare|analy[sz]e|reason|optimi[sz]e|resolve conflicts|"
        r"work out|figure out|weigh|trade[- ]?offs?|feasible schedule|"
        r"non[- ]?overlap(?:ping)?|dependencies|pros and cons)\b", instruction))
    transformation = bool(re.search(
        r"\b(?:summari[sz]e|summary|extract|rewrite|rephrase|format|translate|"
        r"translation|condense|shorten|paraphrase|bullet points|plain english)\b",
        instruction))
    strict_structure = bool(re.search(
        r"\b(?:json schema|schema validation|schema[- ]compliant|"
        r"exactly (?:the )?keys|integer count)\b", instruction))
    # The original extraction benchmark failed schema compliance. Prefer cloud
    # for explicit strict schemas rather than calling every extraction 'simple'.
    # Cloud preference is a risk policy, not a guarantee of valid output.
    heavy = model == "cardinal-cloud" or reasoning or strict_structure
    simple = model == "cardinal-short" or (transformation and len(text) <= 1200)
    if local_only:
        signals.append("explicit_local_only")
    if reasoning:
        signals.append("reasoning_or_constraints")
    if strict_structure:
        signals.append("strict_structure_requires_validation")
    if transformation:
        signals.append("bounded_transformation" if len(text) <= 1200 else "long_transformation")
    serialized = json.dumps({"messages": messages, "tools": payload.get("tools", [])}, ensure_ascii=False)
    estimate = len(serialized.encode()) + 16 * len(messages)
    requested = payload.get("max_completion_tokens", payload.get("max_tokens", 4096))
    reserve = min(max(int(requested), 256), 8192)
    kind = "local_only" if local_only else "reasoning" if heavy else "short_transform" if simple else "general"
    return Task(kind, estimate, reserve, local_only=local_only,
                reasoning_heavy=heavy, simple=simple, signals=tuple(signals))


class Router:
    def __init__(self, settings: Settings, *, cloud_client=None, local_client=None):
        import httpx
        self.settings = settings
        timeout = httpx.Timeout(180.0, connect=10.0)
        self.cloud = cloud_client or httpx.Client(timeout=timeout, trust_env=False)
        self.local = local_client or httpx.Client(timeout=timeout, trust_env=False,
                                                  proxy=settings.socks_proxy)
        self.lock = threading.Lock()
        self.cloud_cooldown_until = 0.0
        (settings.state_dir / "audit").mkdir(parents=True, exist_ok=True)

    @property
    def fault_file(self):
        return self.settings.state_dir / "simulate-cloud-429"

    def local_available(self) -> bool:
        try:
            response = self.local.get(self.settings.local_url + "/models", timeout=6.0)
            return response.status_code == 200 and any(
                m.get("id") == self.settings.local_model for m in response.json().get("data", []))
        except Exception:
            return False

    def _call(self, route: Route, payload: dict, task: Task) -> dict:
        if route == Route.CLOUD and self.fault_file.exists():
            raise ProviderFailure(429, "simulated_cloud_429")
        local = route == Route.LOCAL
        body = {k: v for k, v in payload.items() if k in {
            "messages", "tools", "tool_choice", "temperature", "top_p", "stop",
            "response_format", "parallel_tool_calls", "presence_penalty", "frequency_penalty"}}
        body.update(model=self.settings.local_model if local else self.settings.cloud_model,
                    stream=False, max_tokens=task.reserved_output_tokens,
                    reasoning_effort="low" if local else "medium")
        client = self.local if local else self.cloud
        url = self.settings.local_url if local else "https://integrate.api.nvidia.com/v1"
        headers = {} if local else {"Authorization": "Bearer " + self.settings.cloud_key}
        try:
            response = client.post(url + "/chat/completions", json=body, headers=headers)
            if response.status_code != 200:
                raise ProviderFailure(response.status_code, "provider_http_error")
            data = response.json()
            if data.get("error"):
                raise ProviderFailure(502, "provider_error_body")
            choices = data.get("choices") or []
            message = choices[0].get("message", {}) if choices else {}
            if not data.get("model") or not (message.get("content") or message.get("tool_calls")):
                raise ProviderFailure(502, "empty_or_unidentified_response")
            if choices[0].get("finish_reason") in {"length", "content_filter"}:
                raise ProviderFailure(502, "incomplete_response")
            return data
        except ProviderFailure:
            raise
        except Exception as error:
            raise ProviderFailure(503, "provider_transport_or_decode_error") from error

    def _record(self, task, decision, *, model, success, elapsed, category=None):
        row = json.loads(audit_record(task, decision, actual_model=model,
                                     succeeded=success, latency_ms=elapsed))
        if category:
            row["failure_category"] = category
        line = json.dumps(row, sort_keys=True)
        with self.lock:
            with (self.settings.state_dir / "audit" / "router.jsonl").open("a") as out:
                out.write(line + "\n")
        print(line, flush=True)

    def complete(self, payload: dict) -> dict:
        task = classify(payload, self.settings.local_context)
        status = Availability(self.local_available(), time.monotonic() >= self.cloud_cooldown_until,
                              self.settings.local_context, self.fault_file.exists())
        decision = choose(task, status)
        if decision.route == Route.UNAVAILABLE:
            self._record(task, decision, model=None, success=False, elapsed=0)
            raise ProviderFailure(503, decision.reason)
        attempted = set()
        while decision.route not in attempted:
            attempted.add(decision.route)
            start = time.monotonic()
            try:
                data = self._call(decision.route, payload, task)
                self._record(task, decision, model=data["model"], success=True,
                             elapsed=int((time.monotonic() - start) * 1000))
                return data
            except ProviderFailure as error:
                self._record(task, decision, model=None, success=False,
                             elapsed=int((time.monotonic() - start) * 1000), category=error.category)
                if decision.route == Route.CLOUD:
                    self.cloud_cooldown_until = time.monotonic() + 30
                    fits = task.estimated_input_tokens + task.reserved_output_tokens <= self.settings.local_context
                    if status.local and fits:
                        decision = Decision(Route.LOCAL, "cloud_failure_fallback")
                        continue
                elif not task.local_only and status.cloud and not status.simulate_cloud_429:
                    decision = Decision(Route.CLOUD, "local_failure_fallback")
                    continue
                raise
        raise ProviderFailure(503, "eligible_providers_exhausted")


def encode_response(data: dict, stream: bool) -> tuple[str, bytes]:
    """Buffer provider results so partial/error streams cannot become success.

    Streaming clients receive valid SSE after upstream completion. This trades
    time-to-first-token for consistent validation and bounded fallback behavior.
    """
    if not stream:
        return "application/json", json.dumps(data).encode()
    events = []
    common = {k: data[k] for k in ("id", "model", "created") if k in data}
    common["object"] = "chat.completion.chunk"
    for choice in data["choices"]:
        message = dict(choice["message"])
        if message.get("tool_calls"):
            message["tool_calls"] = [dict(call, index=i) for i, call in enumerate(message["tool_calls"])]
        events.append(dict(common, choices=[{"index": choice.get("index", 0),
                                            "delta": message, "finish_reason": None}]))
        events.append(dict(common, choices=[{"index": choice.get("index", 0),
                                            "delta": {}, "finish_reason": choice.get("finish_reason", "stop")}]))
    events.append(dict(common, choices=[], usage=data.get("usage", {})))
    output = "".join("data: " + json.dumps(event) + "\n\n" for event in events) + "data: [DONE]\n\n"
    return "text/event-stream", output.encode()


def serve(router: Router, port=18790):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, status, data, kind="application/json"):
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            supplied = self.headers.get("Authorization", "")
            return hmac.compare_digest(supplied, "Bearer " + router.settings.router_key)

        def do_GET(self):
            if not self.authorized():
                return self.send(401, {"error": {"message": "Unauthorized"}})
            if self.path == "/v1/models":
                return self.send(200, {"object": "list", "data": [
                    {"id": model, "object": "model", "context_length": 65536,
                     "owned_by": "cardinal"} for model in MODELS]})
            return self.send(404, {})

        def do_POST(self):
            if not self.authorized():
                return self.send(401, {"error": {"message": "Unauthorized"}})
            if self.path != "/v1/chat/completions":
                return self.send(404, {})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 8 * 1024 * 1024:
                    return self.send(413, {"error": {"message": "Invalid request size"}})
                payload = json.loads(self.rfile.read(size))
                response = router.complete(payload)
                kind, body = encode_response(response, bool(payload.get("stream")))
                self.send(200, body, kind)
            except (ValueError, TypeError, KeyError):
                self.send(400, {"error": {"message": "Invalid request"}})
            except ProviderFailure as error:
                self.send(error.status if error.status in {429, 503} else 502,
                          {"error": {"message": error.category}})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server
