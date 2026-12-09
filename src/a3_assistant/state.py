"""Verified snapshots to a mounted private bucket; SQLite stays on local disk.

AI attribution: initially drafted with Codex, November 6, 2026.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile
import time
import uuid

DIRECTORIES = ("memories", "cron", "sessions", "audit", "workspace", "skills", "scripts")
FILES = ("SOUL.md", "USER.md", "IDENTITY.md", "MEMORY.md", "tailscale.state")


def emit(event, **fields):
    print(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(),
                      "event": event, **fields}), flush=True)


def _database_copy(source: Path, target: Path):
    started = time.monotonic()
    def progress(*_):
        if time.monotonic() - started > 15:
            raise TimeoutError("SQLite snapshot deadline")
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=5) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst, pages=128, progress=progress, sleep=0.05)


def snapshot(home: Path, bucket: Path) -> Path:
    """One runtime worker calls this; unique immutable files avoid FUSE renames.

    The manifest is published only after a complete archive and digest exist.
    Active databases use SQLite's online backup, never a live WAL file copy.
    """
    target = bucket / "snapshots"
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix="cardinal-snapshot-") as tmp:
        stage = Path(tmp) / "state"
        stage.mkdir()
        paths = [home / name for name in FILES]
        paths += list(home.glob("*.db"))
        for directory in DIRECTORIES:
            root = home / directory
            if root.exists():
                paths += [p for p in root.rglob("*") if p.is_file()]
        for source in paths:
            if not source.exists() or source.is_symlink():
                continue
            rel = source.relative_to(home)
            if source.name.endswith(("-wal", "-shm", ".lock")) or source.name.startswith("."):
                continue
            if any((home / Path(*rel.parts[:i])).is_symlink() for i in range(1, len(rel.parts))):
                continue
            dest = stage / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.suffix == ".db":
                _database_copy(source.resolve(), dest)
            else:
                for attempt in range(3):
                    before = source.stat()
                    shutil.copyfile(source, dest)
                    after = source.stat()
                    if (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns):
                        break
                    if attempt == 2:
                        raise RuntimeError("Concurrent state change prevented a consistent file copy")
        archive = Path(tmp) / "state.tar.gz"
        with tarfile.open(archive, "w:gz") as out:
            for item in sorted(stage.rglob("*")):
                if item.is_file():
                    out.add(item, arcname=str(item.relative_to(stage)), recursive=False)
        with archive.open("rb") as data:
            digest = hashlib.file_digest(data, "sha256").hexdigest()
        dest = target / (stamp + ".tar.gz")
        shutil.copyfile(archive, dest)
        manifest = target / (stamp + ".json")
        manifest.write_text(json.dumps({"archive": dest.name, "sha256": digest,
                                        "created_utc": stamp, "format": 1}))
    emit("snapshot_complete", snapshot=stamp)
    return manifest


def restore(home: Path, bucket: Path) -> bool:
    for manifest in sorted((bucket / "snapshots").glob("*.json"), reverse=True):
        try:
            info = json.loads(manifest.read_text())
            name = info["archive"]
            if Path(name).name != name:
                raise ValueError("Invalid archive name")
            archive = manifest.parent / name
            with archive.open("rb") as data:
                if hashlib.file_digest(data, "sha256").hexdigest() != info["sha256"]:
                    raise ValueError("Snapshot digest mismatch")
            with tarfile.open(archive) as source:
                members = source.getmembers()
                for item in members:
                    p = Path(item.name)
                    allowed = (len(p.parts) == 1 and (item.name in FILES or p.suffix == ".db")) or (
                        len(p.parts) > 1 and p.parts[0] in DIRECTORIES)
                    if not allowed or p.is_absolute() or ".." in p.parts or not item.isfile():
                        raise ValueError("Unsafe snapshot member")
                source.extractall(home, members=members, filter="data")
            emit("snapshot_restored", snapshot=manifest.stem)
            return True
        except (ValueError, KeyError, OSError, tarfile.TarError, EOFError):
            emit("snapshot_rejected", snapshot=manifest.stem)
    emit("snapshot_restore_empty")
    return False
