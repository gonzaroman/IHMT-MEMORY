"""One writer at a time, across threads and processes.

Every agent session starts its own server on the same store, so two saves can
overlap. Each used to rewrite ``catalog.json`` from the copy it had in memory,
and the second one erased the first one's entries. A writer now holds this lock
while it re-reads the shared state, changes it and writes it back.

The operating system holds the lock (``flock``, or ``msvcrt.locking`` on
Windows), so it disappears with its owner: a killed process never leaves a store
blocked, and there is no guessing whether a lock file is stale.
"""

from __future__ import annotations

import errno
import os
import threading
import time
from pathlib import Path
from typing import Dict, Optional

from .models import StoreBusyError

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None  # type: ignore[assignment]
    import msvcrt

#: "Someone else holds it", as opposed to "this filesystem cannot lock".
_HELD = frozenset({errno.EACCES, errno.EAGAIN, errno.EDEADLK})
_POLL_SECONDS = 0.02


class WriteLock:
    """Reentrant lock on a file, shared by every store object of this process."""

    _registry: Dict[str, "WriteLock"] = {}
    _registry_guard = threading.Lock()

    def __init__(self, path: Path) -> None:
        self.path = path
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._fd: Optional[int] = None

    @classmethod
    def for_path(cls, path: Path) -> "WriteLock":
        """The lock of ``path``: one object per file, so nested use never waits for itself."""
        key = os.path.realpath(path)
        with cls._registry_guard:
            return cls._registry.setdefault(key, cls(path))

    def acquire(self, timeout: float) -> None:
        """Take the lock, waiting up to ``timeout`` seconds.

        Raises:
            StoreBusyError: If another writer still holds it by then.
        """
        deadline = time.monotonic() + timeout
        if not self._thread_lock.acquire(timeout=timeout):
            raise StoreBusyError(self._busy_message())
        try:
            if self._depth == 0:
                self._lock_file(deadline)
            self._depth += 1
        except BaseException:
            self._thread_lock.release()
            raise

    def release(self) -> None:
        """Undo one :meth:`acquire`."""
        self._depth -= 1
        try:
            if self._depth == 0 and self._fd is not None:
                fd, self._fd = self._fd, None
                try:
                    if fcntl is None:
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                finally:
                    os.close(fd)  # closing it is what releases a flock
        finally:
            self._thread_lock.release()

    def _lock_file(self, deadline: float) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            while True:
                try:
                    if fcntl is not None:
                        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    else:
                        os.lseek(fd, 0, os.SEEK_SET)
                        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                    break
                except OSError as exc:
                    if exc.errno not in _HELD:
                        break  # a filesystem without locks: write unguarded, as before
                    if time.monotonic() >= deadline:
                        raise StoreBusyError(self._busy_message()) from exc
                    time.sleep(_POLL_SECONDS)
        except BaseException:
            os.close(fd)
            raise
        self._fd = fd

    def _busy_message(self) -> str:
        return f"another process is writing to {self.path.parent.parent}; try again in a moment"


__all__ = ["WriteLock"]
