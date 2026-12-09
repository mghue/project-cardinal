"""Exercise verified restore, corruption fallback, WAL backup, and secret exclusion."""
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest

from a3_assistant.state import restore, snapshot


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home, self.bucket, self.fresh = (self.root / x for x in ("home", "bucket", "fresh"))
        for directory in (self.home, self.bucket, self.fresh):
            directory.mkdir()

    def test_preference_survives_new_home_and_live_wal_database(self):
        (self.home / "memories").mkdir()
        (self.home / "memories/USER.md").write_text("Synthetic project: Cardinal")
        database = sqlite3.connect(self.home / "state.db")
        self.addCleanup(database.close)
        database.execute("pragma journal_mode=WAL")
        database.execute("create table facts(value text)")
        database.execute("insert into facts values('synthetic fact')")
        database.commit()
        snapshot(self.home, self.bucket)
        self.assertTrue(restore(self.fresh, self.bucket))
        self.assertIn("Cardinal", (self.fresh / "memories/USER.md").read_text())
        with sqlite3.connect(self.fresh / "state.db") as restored:
            self.assertEqual(restored.execute("select value from facts").fetchone()[0], "synthetic fact")

    def test_corrupt_newest_archive_falls_back_to_previous_verified_snapshot(self):
        (self.home / "SOUL.md").write_text("first")
        snapshot(self.home, self.bucket)
        (self.home / "SOUL.md").write_text("second")
        latest = snapshot(self.home, self.bucket)
        info = json.loads(latest.read_text())
        (latest.parent / info["archive"]).write_bytes(b"corrupt")
        self.assertTrue(restore(self.fresh, self.bucket))
        self.assertEqual((self.fresh / "SOUL.md").read_text(), "first")

    def test_env_and_symlinked_secrets_never_enter_archive(self):
        secret = self.root / "private-key"
        secret.write_text("fake-secret")
        (self.home / ".env").write_text("FAKE_KEY=not-for-snapshots")
        (self.home / "memories").mkdir()
        (self.home / "memories/leak.md").symlink_to(secret)
        manifest = snapshot(self.home, self.bucket)
        info = json.loads(manifest.read_text())
        with tarfile.open(manifest.parent / info["archive"]) as archive:
            self.assertEqual(archive.getnames(), [])
