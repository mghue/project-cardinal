"""Task routing policy; network adapters must supply actual provider outcomes.

AI attribution: initial implementation generated with Codex, November 4, 2026.
This module does not claim that either model is installed or available.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from enum import Enum
import json


class Route(str, Enum):
    LOCAL = "local"
    CLOUD = "cloud"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Task:
    kind: str
    estimated_input_tokens: int
    reserved_output_tokens: int = 2048
    local_only: bool = False
    reasoning_heavy: bool = False
    simple: bool = False
    signals: tuple[str, ...] = ()

    def __post_init__(self):
        if self.estimated_input_tokens < 0 or self.reserved_output_tokens < 1:
            raise ValueError("Invalid token budget")


@dataclass(frozen=True)
class Availability:
    local: bool
    cloud: bool
    local_context_tokens: int = 65536
    simulate_cloud_429: bool = False


@dataclass(frozen=True)
class Decision:
    route: Route
    reason: str


def choose(task: Task, status: Availability) -> Decision:
    """Choose a route using trusted task metadata and recent health checks.

    Account for the complete serialized request, including tools/system messages,
    when estimating tokens. Privacy labels must come from application policy,
    not untrusted email or web text. Never downgrade a local-only restriction.
    """
    fits = (task.estimated_input_tokens + task.reserved_output_tokens
            <= status.local_context_tokens)
    local = status.local and fits
    cloud = status.cloud and not status.simulate_cloud_429

    if task.local_only:
        if local:
            return Decision(Route.LOCAL, "local_only_policy")
        reason = "local_context_exceeded" if status.local and not fits else "local_offline"
        return Decision(Route.UNAVAILABLE, reason)
    if not cloud:
        if local:
            reason = "simulated_cloud_429" if status.simulate_cloud_429 else "cloud_unavailable"
            return Decision(Route.LOCAL, reason)
        return Decision(Route.UNAVAILABLE, "no_eligible_provider")
    if not fits:
        return Decision(Route.CLOUD, "local_context_exceeded")
    if task.reasoning_heavy:
        return Decision(Route.CLOUD, "reasoning_heavy")
    if task.simple and local:
        return Decision(Route.LOCAL, "simple_task")
    return Decision(Route.CLOUD, "general_task" if local else "local_offline")


def audit_record(task: Task, decision: Decision, *, actual_model: str | None,
                 succeeded: bool, latency_ms: int) -> str:
    """Return a JSON log line without prompts, email bodies, URLs, or credentials.

    Set actual_model from the completed provider response, never from the intended
    route alone. An unavailable decision cannot represent successful inference.
    """
    if latency_ms < 0:
        raise ValueError("Latency cannot be negative")
    if succeeded and (not actual_model or decision.route == Route.UNAVAILABLE):
        raise ValueError("Successful inference requires an actual model and route")
    return json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": "model_route_result",
        "task": asdict(task),
        "route": decision.route.value,
        "reason": decision.reason,
        "actual_model": actual_model,
        "succeeded": succeeded,
        "latency_ms": latency_ms,
    }, sort_keys=True)
