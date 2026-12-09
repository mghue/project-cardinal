# Laptop-only email approval

The cloud bot has only read credentials. It cannot call this laptop sender over
the network, obtain its credential through Tailscale, or run it in the cloud
image. `operator/` is excluded by the explicit cloud build-context assembly.

The student authorized a separate Desktop OAuth client with Gmail send +
metadata scopes and completed one manually approved synthetic send to the
allowlisted test address; inbox arrival and the local sent ledger were verified. Do not reuse the cloud reader
client. The metadata scope verifies the sending account via Gmail getProfile.
The sender token stays in `work/private/google-send.json` on the laptop and is
never added to Secret Manager, the image, or Cloud Storage snapshots.

After the student creates/downloads a separate Desktop client, they manually run:

```bash
./scripts/google-auth /absolute/path/to/the/separate-client.json --sender
```

The helper verifies the same dedicated assignment Gmail identity and seeds a
local recipient allowlist containing only that address. It sends nothing.

Then the student personally reviews one exact synthetic message:

```bash
./scripts/review-email operator/test-draft.json
```

The gate validates every recipient, rejects unsupported Cc/Bcc/attachments,
header injection, and terminal-control characters, displays the exact immutable
message plus its SHA256 hash, and requires a fresh typed challenge within five
minutes in an interactive local Terminal. There is no `--yes`, API approval,
environment approval, model approval, or saved approval file. A local SQLite
ledger blocks replay of an already-attempted draft. An ambiguous network failure
is never automatically retried; inspect the test mailbox first.

This boundary assumes the student's laptop and local operator are trusted. It
is not proof against malicious local code running as the student, which can
emulate a terminal or access their private files. The cloud agent cannot reach
that environment; its tailnet grant permits only the laptop's Ollama port.

Tests use a fake transport; they do not send messages. The mocked tests cover
rejection paths and one successful approval/replay path. A real user-approved
synthetic send passed with inbox arrival confirmed. A fresh cloud-reader token
was verified to retain exactly its three read-only scopes after sender
authorization. No live direct-send rejection request was attempted.
