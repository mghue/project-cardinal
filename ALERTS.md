# Synthetic change alerts

The native Hermes cron job invokes `scripts/cardinal-alerts.py` every 15 minutes.
There is no continuous sleep loop or periodic LLM call. The script queries only
the dedicated read-only Google account and saves deduplication state in the
local workspace SQLite database, covered by the existing bucket snapshots.

The first run silently establishes a baseline. Later checks notify the configured
Discord channel only for a new/changed upcoming event within 24 hours, or a new
synthetic email matching `subject:A3-SYNTHETIC {is:starred subject:urgent}`.
Unchanged data produces empty stdout, which native no-agent cron does not send.
Titles are bounded, and mention/control characters are neutralized. A failure
before completing both reads does not consume pending changes. Failures are
recorded locally rather than emitting recurring Discord error messages.

Limits: events are bounded to 50 and matching email to 10 per check; alert
latency can be 15 minutes plus API/runtime time. Deduplication is committed
before Discord delivery; a failed delivery or a crash between commit and send
can lose a notice. An ungraceful crash before the next five-minute snapshot can
also re-notify a recent change after restore. This is a tested bounded monitor,
not a claim of exactly-once delivery or a production notification guarantee.

Scheduled delivery of a new synthetic change still needs live student evidence.
