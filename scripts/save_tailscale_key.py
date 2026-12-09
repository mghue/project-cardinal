#!/usr/bin/env python3
"""Save an assignment cloud-node auth key locally without echoing it.

AI attribution: drafted using Codex, November 6, 2026.
"""
import getpass
import os
from pathlib import Path
import re
import tempfile

project = Path(__file__).resolve().parents[1]
private = project.parents[1] / "work" / "private"
private.mkdir(parents=True, exist_ok=True)
os.chmod(private, 0o700)
key = getpass.getpass("Paste the Tailscale AUTH key (hidden): ").strip()
if not re.fullmatch(r"tskey-auth-[A-Za-z0-9_-]{20,}", key):
    raise SystemExit("That does not look like a Tailscale auth key. Nothing saved.")
with tempfile.NamedTemporaryFile(mode="w", dir=private, delete=False) as stream:
    temporary = Path(stream.name)
    os.chmod(temporary, 0o600)
    stream.write(key + "\n")
    stream.flush()
    os.fsync(stream.fileno())
os.replace(temporary, private / "tailscale-auth.key")
print("Saved privately for cloud deployment. The key was not printed.")
