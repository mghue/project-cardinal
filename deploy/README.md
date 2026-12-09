# Cloud deployment

The active Cloud Run **Instance** is `cardinal-a3-demo` in `us-west1`, project
`csci599-509705`. This is not an ordinary Cloud Run Service.

Endpoint: https://cardinal-a3-demo-453342228305.us-west1.run.app

The stopped original `cardinal-a3` owns the historical November 6–8 evidence.
The replacement restored the same bucket state on November 16 after a Preview
platform resume failure. See ../GRADER_ACCESS.md for portable test instructions.

The application requires a bearer credential. Its value is stored locally in
`work/private/cloud-gateway.key` in the surrounding workspace and in Secret
Manager. Do not include that file in the source repository or submission ZIP.
Provide grader credentials privately through Brightspace when the assignment
is complete.

## Current infrastructure

- CPU/memory: 1 vCPU, 2 GiB, with startup CPU boost.
- Base framework: pinned official Hermes v0.22.7 image.
- Network: pinned Tailscale v1.104.4 Linux binaries, userspace networking,
  loopback SOCKS5 listener `127.0.0.1:1055`.
- Local model: `gemma4:e2b-it-q4_K_M`, private laptop endpoint, 65,536 context.
- Cloud model: NVIDIA `nvidia/nemotron-3.5-lightning-30b-a3b`.
- Container user: UID/GID 10000.
- Private state bucket mounted at `/mnt/cardinal-state`; live state and SQLite
  databases remain on container-local `/opt/data`.
- State snapshots: first ready, every five minutes, and graceful shutdown.
  Unique archives have a digest manifest; boot restores a verified snapshot.
- Credentials: five separately scoped Secret Manager secrets, including the
  dedicated read-only Google integration. Runtime identity
  has access only to those secrets and its private state bucket.
- Discord is enabled in the cloud. The local Hermes gateway was stopped before
  migration; keep the laptop Ollama server and Tailscale running.

## Reproducible setup

Run from the project directory. These commands mutate the chosen GCP project.
Read `config/cloud-plan.json` and `deploy/cloud.py` first. Existing similarly
named resources must belong to this assignment.

```sh
python3 deploy/cloud.py prepare
python3 deploy/cloud.py build
```

`prepare` creates dedicated service accounts, private buckets, an image
repository, and runtime secrets. `build` uploads an explicit minimal context,
runs the same unit tests inside Linux, and publishes an image. It records the
build ID and image reference privately. Wait for that build to succeed, then:

```sh
python3 deploy/cloud.py deploy
```

Deployment uses Google's documented Instance v2 API because the local Homebrew
SDK lacks its protected beta component. The command saves a resource template
containing secret references, never secret values. It creates a new Instance;
it is not an update command for an existing Instance. After a successful later
build, `python3 deploy/cloud.py update` replaces the image while preserving
the current container environment and storage configuration.

## Verify without printing credentials

```sh
python3 scripts/cloud_check.py status
python3 scripts/cloud_check.py local
python3 scripts/cloud_check.py cloud
python3 scripts/cloud_check.py fallback
```

The last command temporarily simulates cloud rate limiting and removes the flag
after the probe. Inspect the routing log as well as the response: the actual
responding model and reason must agree. These initial probes are real inference
checks, not the three-task performance report or a 48-hour uptime window.

Virtual models exposed to Hermes are `cardinal-auto`, `cardinal-local`,
`cardinal-cloud`, and `cardinal-short`. The explicit local model is fail-closed;
messages alone are not a reliable privacy classifier. The router conservatively
estimates input tokens from serialized UTF-8 bytes and includes output budget.
It buffers upstream responses before emitting SSE so errors can be handled
before reporting a successful stream. This increases time-to-first-token.

## Operation and evidence

Application lifecycle, routing, snapshot/restore, and minute-level availability
records go to Cloud Logging under resource type `cloud_run_instance`, label
`instance_name=cardinal-a3-demo` for the current runtime. The original November
6–8 observation intentionally filters `cardinal-a3`. Build-test logs are a
separate resource and must not be counted as uptime evidence.

A real restart/recall test, populated Google tools, four skills, scheduled
deliveries, context-aware alerts and a public fresh-installable skill have
recorded evidence. Readiness checks dispatcher/platform state, not just model
configuration. The original 48-hour review retains the missed first briefing
and local/provider failures. See ../reports/OPERATIONAL_REVIEW.md.

The November 16 routing revision is separately tested and deployed; do not
attribute it to the earlier observation or recording. A new observation, if
started, has its own marker and capped log range.

Keep the laptop awake, powered, and connected while local inference is expected.
Ollama remains on loopback; only Tailscale Serve exposes the private port.

## Sources and attribution

- Instance API pattern: https://docs.cloud.google.com/run/docs/instances/create-and-manage-instances
- Volume design: https://docs.cloud.google.com/run/docs/configuring/instances/cloud-storage-volume-mounts
- Userspace Tailscale pattern: https://tailscale.com/docs/install/cloud/cloudrun
- Hermes image extension pattern: https://github.com/NousResearch/hermes-agent/blob/v0.22.7/website/docs/user-guide/docker.md

The deployment/runtime implementation was drafted with Codex and validated
against these interfaces. The official image is an external building block,
not student-authored framework code.

## Clean-environment provisioning details

TA inspection of the running system uses `../GRADER_ACCESS.md`; redeployment is
not needed for spot checks. To provision a separate copy, install Python 3.10+,
the Google Cloud SDK, Git and Ollama. Authenticate your own GCP project and enable
Cloud Run, Cloud Build, Artifact Registry, Secret Manager and Cloud Storage APIs.
Update `config/cloud-plan.json` project, region, instance name and URL to your own
resources. The helper's bucket suffix is `-usw1`; change it in deploy/cloud.py if
using another region. Billing and provider quotas must be available.

Set `A3_WORK_DIR` to an absolute private working directory outside the extracted
submission; all deployment actions and the Google authorization helper honor it.
Use mode 0700 for this directory and 0600 for credential files. Set up:

- `$A3_WORK_DIR/hermes-data/.env`: NVIDIA_API_KEY, DISCORD_BOT_TOKEN,
  DISCORD_ALLOWED_USERS and DISCORD_HOME_CHANNEL, from your dedicated test setup.
- `$A3_WORK_DIR/private/tailscale-auth.key`: a tagged auth key authorized by your
  tailnet policy. Set the laptop address/model in cloud-plan.json and establish
  the private loopback-to-Tailscale Serve path described in LOCAL_INFERENCE.md.
- A dedicated Gmail account, its secondary `A3 Cardinal Test` calendar, enabled
  Gmail/Calendar APIs, an External/Testing consent screen with the dedicated
  account as a test user, and a Desktop OAuth client downloaded privately.

For an independent OAuth environment, create a Python venv outside the source
and install `google-auth-oauthlib` and `google-api-python-client`. Run that venv's
Python on `scripts/authorize_google.py /absolute/private/client.json`; complete
the browser consent yourself. It writes read-only credentials under A3_WORK_DIR.
The separate sender client is optional for read-only assistant operation and
must never be uploaded to the cloud. Then:

```sh
python3 deploy/cloud.py prepare
python3 deploy/cloud.py google
python3 deploy/cloud.py build
# Wait for the reported build to reach SUCCESS.
python3 deploy/cloud.py deploy
# Wait for Instance creation and readiness, then attach the approved integrations.
python3 deploy/cloud.py connect
# Wait for Discord and the API to report connected.
python3 scripts/install-schedules.py
python3 scripts/install-alerts.py
```

The install helpers list/update same-name native jobs before creation; inspect
their returned specs and native job list. They are configuration actions, not
proof of future delivery. Seed current synthetic messages/events and run the
portable grader checks against your own URL with `--url`. A new deployment starts
with the synthetic seed profile; state restoration applies only to a bucket
containing your own verified prior snapshots. Never reuse another person's tokens.

The immutable base image and package-manager lock preserve Hermes dependencies;
the separate OAuth setup venv is an operator prerequisite, not part of the cloud
image. Original Mac-only launchers remain explicitly labeled development helpers.
