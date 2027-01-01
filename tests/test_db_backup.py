"""Diadi's database survives a redeploy when a backup path is set."""

import asyncio
import os
import sqlite3
import time

from core import db_backup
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


def test_a_copy_asked_for_does_not_wait_for_the_interval(tmp_path, monkeypatch):
    monkeypatch.setattr(db_backup, "SOON", 0.01)
    db_path = str(tmp_path / "diadi.db")
    copy_path = str(tmp_path / "bucket" / "diadi.db")
    db = _write(db_path, "talk-1")

    async def copied(ids):
        for _ in range(500):
            if os.path.exists(copy_path) and _ids(copy_path) == ids:
                return True
            await asyncio.sleep(0.01)
        return False

    async def run():
        db_backup.soon()  # nothing keeps a copy yet: no error
        backups = Backups(db_path, copy_path, interval=3600)
        backups.start()
        try:
            await asyncio.sleep(0.1)
            assert not os.path.exists(copy_path)
            db_backup.soon()
            assert await copied(["talk-1"])
            db.execute("INSERT INTO talks VALUES ('talk-2')")
            db.commit()
            db_backup.soon()
            assert await copied(["talk-1", "talk-2"])
        finally:
            await backups.stop()

    asyncio.run(run())
    db.close()


def test_copies_keep_their_distance_and_never_overlap(tmp_path, monkeypatch):
    """However often one is asked for, and when the server stops half-way."""
    monkeypatch.setattr(db_backup, "SOON", 0.2)
    db_path = str(tmp_path / "diadi.db")
    db = _write(db_path, "talk-0")
    began, under_way, overlaps = [], [], []

    def slow(_db_path, _copy_path):
        overlaps.extend(under_way)
        under_way.append(1)
        began.append(time.monotonic())
        time.sleep(0.1)
        under_way.pop()

    monkeypatch.setattr(db_backup, "snapshot", slow)

    async def run():
        backups = Backups(db_path, str(tmp_path / "copy.db"), interval=3600)
        backups.start()
        n = 0
        while len(began) < 3:
            n += 1
            db.execute("INSERT INTO talks VALUES (?)", (f"more-{n}",))
            db.commit()
            db_backup.soon()
            await asyncio.sleep(0.005)
        assert under_way  # the third is being made right now
        db.execute("INSERT INTO talks VALUES ('last')")
        db.commit()
        await backups.stop()

    asyncio.run(run())
    db.close()
    assert len(began) == 4 and not overlaps
    assert all(b - a >= 0.2 for a, b in zip(began[:2], began[1:3]))
