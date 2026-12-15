"""Diadi's database survives a redeploy when a backup path is set."""

import asyncio
import os
import sqlite3

from core.db_backup import Backups, restore_if_missing, snapshot


def _write(path, value):
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("CREATE TABLE IF NOT EXISTS talks (id TEXT)")
    db.execute("INSERT INTO talks VALUES (?)", (value,))
    db.commit()
    return db  # left open, as the app keeps it


def _ids(path):
    db = sqlite3.connect(path)
    try:
        return [row[0] for row in db.execute("SELECT id FROM talks ORDER BY id")]
    finally:
        db.close()


def test_a_new_instance_starts_from_the_last_copy(tmp_path):
    db_path = str(tmp_path / "old" / "diadi.db")
    copy_path = str(tmp_path / "bucket" / "diadi.db")
    os.makedirs(os.path.dirname(db_path))
    db = _write(db_path, "talk-1")  # not checkpointed: the row is in the WAL
    snapshot(db_path, copy_path)
    db.close()

    fresh = str(tmp_path / "new" / "diadi.db")
    assert restore_if_missing(fresh, copy_path) is True
    assert _ids(fresh) == ["talk-1"]
    # An instance that already has a database keeps it.
    assert restore_if_missing(fresh, copy_path) is False
    # No copy yet (first ever start): nothing to restore.
    assert restore_if_missing(str(tmp_path / "x.db"), str(tmp_path / "none.db")) is False
    assert restore_if_missing(str(tmp_path / "x.db"), None) is False


def test_copies_are_made_only_when_something_changed(tmp_path):
    db_path = str(tmp_path / "diadi.db")
    copy_path = str(tmp_path / "bucket" / "diadi.db")
    db = _write(db_path, "talk-1")
    backups = Backups(db_path, copy_path, interval=60)
    assert backups.snapshot_if_changed() is True
    assert backups.snapshot_if_changed() is False
    db.execute("INSERT INTO talks VALUES ('talk-2')")
    db.commit()
    assert backups.snapshot_if_changed() is True
    db.close()
    assert _ids(copy_path) == ["talk-1", "talk-2"]


def test_stopping_writes_a_last_copy(tmp_path):
    db_path = str(tmp_path / "diadi.db")
    copy_path = str(tmp_path / "bucket" / "diadi.db")
    db = _write(db_path, "talk-1")

    async def run():
        backups = Backups(db_path, copy_path, interval=3600)
        backups.start()
        await asyncio.sleep(0)
        await backups.stop()

    asyncio.run(run())
    db.close()
    assert _ids(copy_path) == ["talk-1"]
