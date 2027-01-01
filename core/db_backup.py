"""Keep Diadi's SQLite file safe across redeploys.

On Cloud Run the container disk is wiped whenever a new revision starts, and
SQLite must not run directly on a network bucket mount (no reliable file
locking). So the database stays on local disk and a copy is kept elsewhere:

- On startup, if there is no local database but there is a copy, the copy is
  restored first.
- While running, a consistent snapshot (SQLite's online backup) is copied
  out whenever the database has changed, every DIADI_DB_BACKUP_INTERVAL
  seconds (default 60), and once more on shutdown. What must outlive a
  restart, such as a device signed out, asks for one right away (soon()).

Set DIADI_DB_BACKUP_PATH to a file on lasting storage (on Cloud Run, a Cloud
Storage bucket mounted as a volume, see .github/workflows/deploy-gcp.yml).
Unset, nothing here runs. At most one interval of changes can be lost, and
only one instance may write the copy (the backend runs as one instance).
"""

import asyncio
import os
import shutil
import sqlite3
import tempfile
import threading
from typing import Optional, Tuple

from loguru import logger


def backup_path() -> Optional[str]:
    return os.getenv("DIADI_DB_BACKUP_PATH") or None


def backup_interval() -> float:
    try:
        return max(float(os.getenv("DIADI_DB_BACKUP_INTERVAL", "60")), 5.0)
    except ValueError:
        return 60.0


def restore_if_missing(db_path: str, copy_path: Optional[str]) -> bool:
    """Bring back the last copy when this instance starts with no database."""
    if not copy_path or os.path.exists(db_path) or not os.path.exists(copy_path):
        return False
    directory = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, suffix=".restore")
    os.close(fd)
    shutil.copyfile(copy_path, tmp)
    os.replace(tmp, db_path)
    logger.info(f"[DIADI] Restored the database from {copy_path}")
    return True


def _fingerprint(db_path: str) -> Tuple[float, ...]:
    parts = []
    for suffix in ("", "-wal"):
        try:
            stat = os.stat(db_path + suffix)
            parts.extend([stat.st_mtime, stat.st_size])
        except FileNotFoundError:
            parts.extend([0.0, 0])
    return tuple(parts)


def snapshot(db_path: str, copy_path: str) -> None:
    """Write a consistent copy of the database to copy_path."""
    directory = os.path.dirname(os.path.abspath(db_path))
    fd, local = tempfile.mkstemp(dir=directory, suffix=".snapshot")
    os.close(fd)
    try:
        source = sqlite3.connect(db_path)
        target = sqlite3.connect(local)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        os.makedirs(os.path.dirname(os.path.abspath(copy_path)), exist_ok=True)
        staged = copy_path + ".tmp"
        shutil.copyfile(local, staged)
        os.replace(staged, copy_path)
    finally:
        if os.path.exists(local):
            os.remove(local)


# At least this long between copies asked for with soon(), in seconds.
SOON = 5.0

_running: Optional["Backups"] = None


def soon() -> None:
    """Copy the database out within seconds, not at the next interval. Nobody
    waits for it, and without a copy to keep it does nothing."""
    if _running:
        _running.wanted.set()


class Backups:
    """Copies the database out while the app runs."""

    def __init__(self, db_path: str, copy_path: str, interval: float):
        self.db_path = db_path
        self.copy_path = copy_path
        self.interval = interval
        self._last: Optional[Tuple[float, ...]] = None
        self._task: Optional[asyncio.Task] = None
        self.wanted = asyncio.Event()
        # Stopping may find a copy under way; the last one waits for it.
        self._one_at_a_time = threading.Lock()

    def snapshot_if_changed(self) -> bool:
        if not os.path.exists(self.db_path):
            return False
        with self._one_at_a_time:
            current = _fingerprint(self.db_path)
            if current == self._last:
                return False
            snapshot(self.db_path, self.copy_path)
            self._last = current
            return True

    async def _loop(self) -> None:
        pause = min(SOON, self.interval)
        while True:
            await asyncio.sleep(pause)
            try:
                await asyncio.wait_for(self.wanted.wait(), self.interval - pause)
            except asyncio.TimeoutError:
                pass
            # Before the copy, so what is asked for meanwhile gets its own.
            self.wanted.clear()
            try:
                await asyncio.to_thread(self.snapshot_if_changed)
            except Exception as exc:
                logger.error(f"[DIADI] Database backup failed: {exc}")

    def start(self) -> None:
        global _running
        _running = self
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        global _running
        if _running is self:
            _running = None
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        try:
            await asyncio.to_thread(self.snapshot_if_changed)
        except Exception as exc:
            logger.error(f"[DIADI] Final database backup failed: {exc}")
