# Local Ollama setup

The official Ollama v0.40.15 macOS CLI is installed in the surrounding workspace:
`work/ollama-v0.40.15/`. Its archive SHA-256 was verified against the digest in
GitHub release metadata:

`607c79d5d6315ef9d896db83adde736a4c0057196329843544e79b95afb260a8`

Model storage: `work/ollama-models/` in the surrounding workspace. Ollama's
standard private identity files are in `~/.ollama`; do not include them in the
submission. This installation does not add a global command or macOS app.

## Model and server settings

- Exact model: `gemma4:e2b-it-q4_K_M`.
- Served context requested: 65,536 tokens. Verify the actual loaded context.
- One parallel request and one loaded model, to limit memory use.
- Loopback listener: `127.0.0.1:11434`.
- Ollama cloud inference is disabled. NVIDIA is a separate cloud provider.
- The verification script explicitly disables local thinking.

These settings are in `scripts/ollama-local`, not the template `.env.example`.
The template by itself does not start or configure a server.

## Running from Terminal

Keep Hermes running in its existing Terminal. In a NEW Terminal window:

```sh
cd /Users/manugoel/Documents/Codex/2026-11-04/hel/outputs/assignment3
./scripts/ollama-local serve
```

Only one server should bind port 11434. If it reports the address is already in
use, an Ollama server may already be running; inspect it before starting another.

In another Terminal window, from the same project directory:

```sh
./scripts/ollama-local pull gemma4:e2b-it-q4_K_M
python3 scripts/verify_local.py
./scripts/ollama-local ps
```

The pull is resumable. A success message establishes installation, not model
execution. `verify_local.py` checks an actual synthetic reply and native function
selection, saves results under `evidence/`, and reports failures honestly. It
uses the local native Ollama API; a full Hermes tool turn remains a separate
integration gate.

## Hardware observations

The initial server launched by Codex reported 16 GiB total RAM, 2.5 GiB available,
and CPU-only inference discovery. Do not infer the Mac has no GPU from this
sandboxed observation. Test a server started directly in Terminal to verify
normal macOS GPU access. Available memory also changes with other applications.
If allocation fails, close unneeded high-memory apps and retest the smallest
model before deciding the hardware cannot support the assignment.

## Subsequent cloud integration (completed separately)

Cloud-side Tailscale userspace networking, the router and actual inference
through the private laptop endpoint were verified separately. Run the portable
local probe in GRADER_ACCESS.md for the current deployment. Loopback success
alone does not establish cloud-to-laptop connectivity or tool execution.

## Sources

- Official macOS installation guidance: https://docs.ollama.com/macos
- Pinned official release: https://github.com/ollama/ollama/releases/tag/v0.40.15
- Model tags: https://ollama.com/library/gemma4/tags

## Latest validation result

November 6, 2026: after the student started Ollama directly in Terminal, the
server detected Apple M4 Metal hardware. Both native API checks passed:

- Synthetic reply: expected marker received, 6.72 seconds including cold load.
- Tool selection: `add_numbers` with arguments `a=2`, `b=3`, 0.39 seconds.
- Actual responding model: `gemma4:e2b-it-q4_K_M`.
- `/api/ps` reported the model loaded with 65,536 context tokens.
- Thinking was disabled for both checks.

These are initial connectivity and capability checks, not a comparative benchmark
or a full Hermes tool-turn test. Evidence is in `evidence/ollama_initial_test.json`.
The earlier Codex-launched attempt failed at Metal command queue creation; running
the server directly in Terminal resolved this observed failure. Keep the server
Terminal open while local inference is needed.
