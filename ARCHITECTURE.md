# How the assistant works

```mermaid
flowchart TD
  Discord[Authorized Discord user] --> Hermes[Hermes on Cloud Run Instance]
  API[Authenticated HTTPS API] --> Hermes
  Cron[Native Hermes scheduler] --> Hermes
  Hermes --> Router[Task router on loopback]
  Router --> NVIDIA[NVIDIA Lightning hosted API]
  Router --> Tailnet[Private Tailscale path]
  Tailnet --> Ollama[Gemma 4 E2B on Mac Ollama]
  Hermes --> Google[Dedicated Google account: read-only]
  Hermes --> LocalState[Local memory and SQLite]
  LocalState --> Bucket[Verified Cloud Storage snapshots]
  Operator[Human at Mac Terminal] --> Gate[Review exact email + allowlist + fresh typed approval]
  Gate --> Sender[Separate laptop-only sender credential]
  Sender --> Gmail[Send synthetic email to allowlisted account]
```

Discord is the front door; the cloud agent chooses and runs tools. The router
selects Gemma for small transformations, NVIDIA for reasoning/general requests,
and an eligible fallback when a provider fails. Explicit local-only requests
cannot be silently sent to cloud. A model returning a response does not prove
the content is correct; the extraction benchmark demonstrates that limitation.

Tailscale carries only the laptop model connection. The cloud agent does not get
a laptop shell or the local email sender token. Cloud Storage preserves memory
and native schedule state across container replacement; live SQLite stays on
local disk and is backed up using SQLite's online backup API.

The scheduler produces briefings/recaps and invokes a quiet change detector.
Scheduled code has read-only email access. A real send is a separate human action
at the laptop, bound to a displayed immutable message and recipient allowlist.
