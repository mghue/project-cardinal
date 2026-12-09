"""Cloud container supervisor, authenticated access, probes, and state lifecycle.

AI attribution: initially drafted with Codex, November 6, 2026.
Tailscale userspace startup follows https://tailscale.com/docs/install/cloud/cloudrun.
"""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request

from .proxy import Router, Settings, ProviderFailure, serve
from .state import emit, restore, snapshot


def configure(home: Path, env: dict):
    home.mkdir(parents=True, exist_ok=True)
    os.chmod(home, 0o700)
    for directory in ("memories", "workspace", "audit"):
        (home / directory).mkdir(exist_ok=True)
    skills = Path("/app/config/skills")
    if skills.is_dir():
        shutil.copytree(skills, home / "skills", dirs_exist_ok=True)
    scripts = Path("/app/config/scripts")
    if scripts.is_dir():
        shutil.copytree(scripts, home / "scripts", dirs_exist_ok=True)
    for source, target in [("SOUL.md", "SOUL.md"), ("memories/USER.md", "memories/USER.md")]:
        dest = home / target
        if not dest.exists():
            shutil.copyfile(Path("/app/config") / source, dest)
    config = {
        "model": {"provider": "cardinal", "default": "cardinal-auto", "context_length": 65536},
        "providers": {"cardinal": {"api": "http://127.0.0.1:18790/v1", "key_env": "A3_ROUTER_KEY",
                                    "transport": "chat_completions", "default_model": "cardinal-auto"}},
        "agent": {"max_turns": 12, "reasoning_effort": "medium"},
        "auxiliary": {"background_review": {"enabled": False}},
        "memory": {"nudge_interval": 0},
        "terminal": {"backend": "local", "cwd": str(home / "workspace")},
        "security": {"allow_lazy_installs": False},
    }
    # JSON is valid YAML, avoiding a second YAML dependency in application code.
    (home / "config.yaml").write_text(json.dumps(config, indent=2))
    os.chmod(home / "config.yaml", 0o600)
    env.update(HERMES_HOME=str(home), A3_ROUTER_KEY=secrets.token_urlsafe(32),
               API_SERVER_ENABLED="true", API_SERVER_HOST="127.0.0.1", API_SERVER_PORT="8642")
    if env.get("A3_DISCORD_ENABLED", "false").lower() != "true":
        env.pop("DISCORD_BOT_TOKEN", None)


def isolation():
    fields = {}
    status = Path("/proc/self/status")
    if status.exists():
        for line in status.read_text().splitlines():
            if line.split(":", 1)[0] in {"CapEff", "NoNewPrivs", "Seccomp"}:
                key, value = line.split(":", 1)
                fields[key] = value.strip()
    emit("startup_isolation", uid=os.getuid(), gid=os.getgid(), **fields)


def gateway_detail(env):
    request = urllib.request.Request("http://127.0.0.1:8642/health/detailed",
                                     headers={"Authorization": "Bearer " + env["API_SERVER_KEY"]})
    with urllib.request.urlopen(request, timeout=4) as response:
        return json.load(response)


def gateway_is_ready(detail, discord_enabled):
    if detail.get("gateway_state") != "running":
        return False
    if discord_enabled:
        discord = detail.get("platforms", {}).get("discord", {})
        return str(discord.get("state", discord.get("status", ""))).lower() == "connected"
    return True


def availability_detail(env, router):
    """Record current dispatcher/platform health, not merely a live process."""
    try:
        detail = gateway_detail(env)
    except (urllib.error.URLError, TimeoutError, ValueError):
        detail = {}
    states = {name: item.get("state", item.get("status"))
              for name, item in detail.get("platforms", {}).items() if isinstance(item, dict)}
    return {"gateway_state": detail.get("gateway_state"), "platform_states": states,
            "gateway_ready": gateway_is_ready(detail, env.get("A3_DISCORD_ENABLED") == "true"),
            "local_endpoint_available": router.local_available()}


def recent_routes(path: Path):
    """Bounded, metadata-only audit access for authenticated grader spot checks."""
    try:
        with path.open("rb") as source:
            source.seek(0, 2)
            size = source.tell()
            source.seek(max(0, size - 65536))
            if size > 65536:
                source.readline()  # discard an incomplete initial row
            lines = source.read(65536).splitlines()
    except FileNotFoundError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except (ValueError, UnicodeError):
            continue  # a concurrent writer may not have finished the last row
        if not isinstance(row, dict):
            continue
        clean = {k: row[k] for k in ("timestamp", "event", "route", "reason",
                 "actual_model", "succeeded", "latency_ms", "failure_category") if k in row}
        task = row.get("task", {})
        if isinstance(task, dict):
            clean["task"] = {k: task[k] for k in ("kind", "estimated_input_tokens",
                "reserved_output_tokens", "local_only", "reasoning_heavy", "simple", "signals") if k in task}
        rows.append(clean)
    return rows[-100:]


def facade(router, env, ready, stopping):
    key = env["API_SERVER_KEY"]
    admin_lock = threading.Lock()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, code, value):
            body = json.dumps(value).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def authorized(self):
            return hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + key)

        def do_GET(self):
            if self.path == "/healthz":
                return self.send(200 if ready.is_set() and not stopping.is_set() else 503,
                                 {"ready": ready.is_set() and not stopping.is_set()})
            if not self.authorized():
                return self.send(401, {"error": "Unauthorized"})
            if self.path == "/routing-audit":
                return self.send(200, {"routes": recent_routes(router.settings.state_dir / "audit/router.jsonl")})
            if self.path == "/status":
                try:
                    detail = gateway_detail(env)
                except (urllib.error.URLError, TimeoutError, ValueError):
                    detail = {}
                states = {name: item.get("state", item.get("status"))
                          for name, item in detail.get("platforms", {}).items() if isinstance(item, dict)}
                return self.send(200, {"ready": ready.is_set(), "discord_enabled": env.get("A3_DISCORD_ENABLED") == "true",
                                       "gateway_state": detail.get("gateway_state"), "platform_states": states,
                                       "local_endpoint_available": router.local_available()})
            return self.forward()

        def do_POST(self):
            if not self.authorized():
                return self.send(401, {"error": "Unauthorized"})
            if self.path.startswith("/probe/"):
                name = self.path.removeprefix("/probe/")
                if name not in {"local", "cloud", "fallback"}:
                    return self.send(404, {})
                with admin_lock:
                    existed = router.fault_file.exists()
                    try:
                        if name == "fallback":
                            router.fault_file.touch(mode=0o600)
                        result = router.complete({"model": "cardinal-local" if name == "local" else "cardinal-cloud",
                                                  "max_tokens": 1024, "messages": [{"role": "user",
                                                  "content": "Reply with exactly CARDINAL_CLOUD_PROBE_OK"}]})
                        return self.send(200, {"probe": name, "responding_model": result.get("model"),
                                               "reply": result["choices"][0]["message"].get("content", ""),
                                               "usage": result.get("usage")})
                    except ProviderFailure as error:
                        return self.send(503, {"probe": name, "error": error.category})
                    finally:
                        if name == "fallback" and not existed:
                            router.fault_file.unlink(missing_ok=True)
            return self.forward()

        def forward(self):
            if self.path not in {"/v1/models", "/v1/chat/completions"}:
                return self.send(404, {})
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 <= size <= 8 * 1024 * 1024:
                    return self.send(413, {})
                body = self.rfile.read(size) if self.command == "POST" else None
                request = urllib.request.Request("http://127.0.0.1:8642" + self.path, data=body,
                                                  headers={"Authorization": "Bearer " + key,
                                                           "Content-Type": "application/json"})
                try:
                    response = urllib.request.urlopen(request, timeout=240)
                except urllib.error.HTTPError as error:
                    response = error
                self.send_response(response.status)
                self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.end_headers()
                while chunk := response.read1(8192):
                    self.wfile.write(chunk)
                    self.wfile.flush()
                response.close()
            except (ValueError, urllib.error.URLError, TimeoutError):
                self.send(503, {"error": "Gateway unavailable"})

    server = ThreadingHTTPServer(("0.0.0.0", int(env.get("PORT", "8080"))), Handler)
    server.daemon_threads = True
    return server


def main():
    env = dict(os.environ)
    required = ("NVIDIA_API_KEY", "TS_AUTHKEY", "API_SERVER_KEY", "OLLAMA_BASE_URL")
    if any(not env.get(key) for key in required) or len(env.get("API_SERVER_KEY", "")) < 32:
        raise SystemExit("Missing required runtime credentials/configuration")
    home = Path(env.get("HERMES_HOME", "/opt/data"))
    bucket = Path("/mnt/cardinal-state")
    if not bucket.is_dir() or not os.access(bucket, os.W_OK):
        raise SystemExit("State bucket mount missing or not writable")
    isolation()
    restore(home, bucket)
    configure(home, env)
    stopping, ready = threading.Event(), threading.Event()
    children = []
    def stop(*_):
        stopping.set()
        ready.clear()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    router = Router(Settings(env.get("NVIDIA_MODEL_ID", "nvidia/nemotron-3.5-lightning-30b-a3b"),
                             env.get("OLLAMA_MODEL", "gemma4:e2b-it-q4_K_M"),
                             env["OLLAMA_BASE_URL"], env["NVIDIA_API_KEY"], env["A3_ROUTER_KEY"],
                             home, socks_proxy="socks5h://127.0.0.1:1055"))
    servers = [serve(router), facade(router, env, ready, stopping)]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        socket = "/tmp/cardinal-tailscale.sock"
        children.append(subprocess.Popen(["/usr/local/bin/tailscaled", "--tun=userspace-networking",
                                          "--socks5-server=127.0.0.1:1055", "--socket=" + socket,
                                          "--state=" + str(home / "tailscale.state"),
                                          "--statedir=/tmp/cardinal-tailscale"], env=env))
        deadline = time.monotonic() + 30
        while not Path(socket).exists():
            if children[0].poll() is not None or time.monotonic() > deadline:
                raise RuntimeError("Tailscale daemon failed to become ready")
            stopping.wait(0.2)
        auth = Path("/tmp/cardinal-ts-auth")
        descriptor = os.open(auth, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(env["TS_AUTHKEY"])
        try:
            result = subprocess.run(["/usr/local/bin/tailscale", "--socket=" + socket, "up",
                                     "--auth-key=file:" + str(auth), "--hostname=cardinal-a3-cloud",
                                     "--advertise-tags=tag:cardinal-cloud", "--accept-dns=false"],
                                    capture_output=True, env=env, timeout=90)
            if result.returncode:
                raise RuntimeError("Tailscale authentication failed; check key and tag policy")
        finally:
            auth.unlink(missing_ok=True)
        emit("tailscale_authenticated", local_model_reachable=router.local_available())
        gateway_env = dict(env)
        for secret in ("TS_AUTHKEY", "NVIDIA_API_KEY"):
            gateway_env.pop(secret, None)
        children.append(subprocess.Popen(["/opt/hermes/.venv/bin/hermes", "gateway", "run", "--no-supervise", "-v"], env=gateway_env))
        deadline = time.monotonic() + 360
        while not stopping.is_set():
            if any(child.poll() is not None for child in children):
                raise RuntimeError("Required child process exited")
            try:
                detail = gateway_detail(env)
                if gateway_is_ready(detail, env.get("A3_DISCORD_ENABLED") == "true"):
                    ready.set()
                    break
            except (urllib.error.URLError, TimeoutError, ValueError):
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("Hermes API readiness deadline exceeded")
            stopping.wait(2)
        snapshot(home, bucket)
        last_snapshot = time.monotonic()
        emit("application_ready")
        while not stopping.wait(60):
            if any(child.poll() is not None for child in children):
                raise RuntimeError("Required child process exited")
            health = availability_detail(env, router)
            if health["gateway_ready"]:
                ready.set()
            else:
                ready.clear()
            emit("availability_heartbeat", **health)
            if time.monotonic() - last_snapshot >= 300:
                try:
                    snapshot(home, bucket)
                    last_snapshot = time.monotonic()
                except Exception as error:
                    emit("snapshot_failed", category=type(error).__name__)
    finally:
        ready.clear()
        emit("shutdown_started")
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(children):
            try:
                child.wait(timeout=12)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        try:
            snapshot(home, bucket)
        except Exception as error:
            emit("shutdown_snapshot_failed", category=type(error).__name__)
        for server in servers:
            server.shutdown()
        emit("shutdown_complete")


if __name__ == "__main__":
    main()
