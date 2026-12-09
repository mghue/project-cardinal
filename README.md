# Project Cardinal — Assignment 3

A working Hermes extension is deployed on a Cloud Run **Instance**. Four skills
(calendar, email, web search, weather), four advanced features, hybrid model
routing, persistent bucket-backed memory, and the approved public skill tap
have live evidence. The laptop-only email approval gate passed rejection tests
and a real student-approved synthetic send.

**Recording runtime:** `cardinal-a3-demo` in `us-west1`, restored on November 16
from the same pinned image and saved state. The original `cardinal-a3` instance
could not resume because Cloud Run reported an internal ResourcesAvailable
error. It is not running. The recording instance uses the existing state bucket
and refreshed read-only Google grant.

The original recorded 48-hour window remains November 6, 9:01:15 PM through
November 8, 9:01:15 PM Pacific. Historical logs name the original instance;
they are not claimed as 48 hours on the replacement. The initial missed
briefing and intermittent local checks remain documented. See
`evidence/recording_instance_recovery.json` and `OBSERVATION.md`.

The reviewed process log and silent demo video are included. `demo.mp4` is
6 minutes 24.64 seconds, H.264, with no audio; see `evidence/video_review.json`
for the retained source ranges and checks. The final operational review is in `reports/OPERATIONAL_REVIEW.md`.
The ZIP is assembled from this directory with credentials, private state,
version-control metadata and bytecode excluded.

## Verified so far

- Web-search and weather skills passed a deployed agent test (search required
  one retry). Search uses a separate locked PM
  environment, and weather uses keyless Open-Meteo city data.

- Dedicated Google read-only calendar and email skills executed through the
  deployed agent. Initial empty calendar/synthetic-query results were reported
  honestly. Student-provided Discord transcripts also confirm a populated
  synthetic calendar event and an email summary/chat reply draft. See GOOGLE_SETUP.md.

- Pinned Hermes v0.22.7 starts locally and in a Cloud Run Instance.
- NVIDIA Lightning returns actual cloud inference responses.
- Gemma 4 E2B runs through Ollama on the student's 16 GB Apple M4 Mac, with
  65,536 actual loaded context tokens.
- Hermes executed a real local file tool, including through the task router.
- Cloud-to-Mac inference passes through userspace Tailscale/SOCKS and the
  laptop's private Serve endpoint.
- The deployed router uses Gemma for a short transformation, NVIDIA for general
  or reasoning work, and Gemma under simulated cloud rate limiting. Each attempt
  records the responding model, reason, timing, and outcome.
- Synthetic memory was found in a verified bucket snapshot, the Cloud Run
  Instance was stopped/started, and a fresh conversation recalled the code.
- The container starts as UID/GID 10000 with zero effective capabilities,
  NoNewPrivs=1, and Seccomp=2. Application access requires a strong bearer key.
- The revised application code passes 50 unit tests (37 original plus eight
  routing regressions, one authenticated audit-access test and four public-data
  recovery/security tests); the image build also runs
  these tests inside Linux. See build/deployment evidence for the running image.

Cloud endpoint: https://cardinal-a3-demo-453342228305.us-west1.run.app

This is an authenticated API, not a public chat page. Credentials are kept in
Secret Manager and the surrounding workspace's private directory, outside this
submission project. Never include private keys or complete state archives in a ZIP.

## Architecture and routing

Discord and the HTTPS API use one Hermes home in a Cloud Run **Instance**.
Hermes calls a loopback OpenAI-compatible proxy that selects the provider.
Cloud requests go directly to NVIDIA; local requests explicitly use Tailscale's
SOCKS proxy to reach laptop Ollama. Keep Ollama running and Tailscale connected.

Virtual models are `cardinal-auto`, `cardinal-local`, `cardinal-cloud`, and
`cardinal-short`. The explicit local-only route fails closed. The revised auto classifier
uses paraphrased intent/constraint signals and a conservative serialized-byte
input estimate, including
system/tool definitions and output budget. It is not a sensitive-data detector
or an exact tokenizer. Use explicit local-only policy when privacy matters.

Local agent turns use low reasoning: native short tests could disable thinking,
but the full Hermes file-tool test printed tool syntax with reasoning disabled.
Enabling low reasoning made it execute the actual tool. NVIDIA uses medium
reasoning. The buffered upstream adapter favors complete-result validation and
bounded fallback over immediate token streaming.

## Project files

- `src/a3_assistant/routing.py`: pure task policy and structured audit records.
- `src/a3_assistant/proxy.py`: provider adapters, fallback, and OpenAI/SSE interface.
- `src/a3_assistant/runtime.py`: cloud process supervision, protected access,
  readiness, userspace Tailscale, heartbeat, and lifecycle handling.
- `src/a3_assistant/state.py`: local SQLite backups and verified bucket snapshots.
- `config/`: synthetic identity/profile, cloud plan, and tailnet policy example.
- `deploy/`: reproducible provisioning/build/Instance API code and operations guide.
- `evidence/`: sanitized measured results; the observation marker/summary track
  the real 48-hour run separately from earlier tests.
- `reports/`: security audit, measured performance comparison, advanced-feature
  evidence and the full development journal.
- `PROCESS_LOG.md`: attributed AI tools/code, a reviewed 259-word development narrative,
  workflow explanation, verification account, and learning reflection.

## Development and checks

The surrounding workspace holds separately installed official Hermes/Ollama
binaries and private development state. Development launchers use those paths;
they are not standalone submission installers. The Dockerfile supplies the
pinned cloud runtime without relying on those local installations.

Run tests with a Python environment containing `httpx[socks]` (already included
in the pinned Hermes runtime):

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Local setup details: `ACCOUNT_SETUP.md` and `LOCAL_INFERENCE.md`.
Cloud setup/checks: `deploy/README.md` and `scripts/cloud_check.py`.

## Submission and grader access

Start with **[GRADER_ACCESS.md](GRADER_ACCESS.md)**. Its standard-library client
works from the extracted ZIP and prompts privately for the supplied key, with
no dependency on the student’s private directory.


Submit `manu_goel_a3.zip` with this README at the archive root. Included items
are source/configuration, skills, deployment and persistence evidence, security
audit, three-task model comparison, synthetic profile, process log, public-skill
publication/fresh-install evidence, the operational review, and `demo.mp4`.
See `SUBMISSION_CHECKLIST.md` and `SUBMISSION_MANIFEST.json`.

Supply the current Cloud Run URL above and its gateway bearer key privately
through Brightspace. The key is deliberately excluded from this ZIP. The API
does not require a separate application username/password. No personal Gmail
password is needed for the gateway. Read-only Google credentials stay in
Secret Manager; the laptop sender credential is never part of the cloud image.

The gateway must be running when checked, and local inference requires the Mac,
Ollama and Tailscale to be available. Testing-mode Google grants may need renewal
after seven days; use the documented setup rather than placing credentials in
source. `scripts/cloud_check.py` prints model identities without printing keys,
but development helper paths assume the original surrounding private workspace.
For a new environment, follow `deploy/README.md` and the pinned Docker setup.

Completed advanced integration: [public skill tap](https://github.com/mghue/cardinal-skills),
commit `205e0709773f17b8574b2cf9544680f6ff7e3d9b`. See
`evidence/fresh_hermes_skill_transcript.txt` for the native Hub fresh install/run.
The performance report retains both models' extraction failures; successful
routing does not establish semantic output correctness.

## Constraints and attribution

The student requested no out-of-pocket costs, provided a $50 GCP education
credit, and corrected the final submission deadline to **November 17, 2026**. Billing credit availability was
verified before cloud setup. Infrastructure is metered against that account;
no paid model subscription was selected. Cloud/local account availability and
quotas must be monitored during the run.

Do not connect personal or USC mailboxes/calendars. Do not commit or record
credentials. Hermes and Tailscale are external building blocks; the assignment
extensions were initially drafted using Codex, with actual tests and deployment
checks recorded in `PROCESS_LOG.md`.

References:
- https://github.com/NousResearch/hermes-agent/tree/v0.22.7
- https://hermes-agent.nousresearch.com/docs/integrations/providers
- https://docs.cloud.google.com/run/docs/instances/create-and-manage-instances
- https://tailscale.com/docs/install/cloud/cloudrun

## Post-review revision

On November 16, the router was revised to recognize paraphrased task intent,
reasoning/constraint signals and explicit strict-schema requests. An authenticated,
metadata-only route-audit endpoint and portable grader client were added. The
revision has separately dated test, deployment and live-evaluation evidence.
The original benchmark, recorded video and original 48-hour window predate it;
they are retained with their failures. See the performance report and
`reports/GRADING_FIXES.md`. The additional observation is separate and cannot
be called complete until 48 real hours and its logs have been reviewed.

The final deployment also adds a NOAA/NWS forecast fallback for US locations
when Open-Meteo forecast transport fails, plus one bounded metasearch retry.
Fallback forecast periods are labeled with their provider and actual units;
they are never presented as current observations. The published pinned 1.0
weather skill is unchanged; this later cloud-wrapper extension is version 1.1.

## Deadline correction — November 17 submission

Submit the current ZIP by the November 17 cutoff shown in Brightspace. Do not
wait for the optional post-revision window, which cannot finish until November
18. The submitted 48-hour evidence is the actual November 6–8 window, with its
missed briefing and provider/local failures preserved. Later fixes have separate
tests and live verification. The new in-progress window is supplemental only;
it is not claimed as complete and is not a reason to submit late.

## Repository snapshot

This repository contains the project source. Deployment evidence, demo recordings, live configuration, and personal memory are kept outside this snapshot. Set your deployment configuration and user preferences before running the deployment steps.
