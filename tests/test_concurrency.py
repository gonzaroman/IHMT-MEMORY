"""Several processes writing to one store: nothing may be lost."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import unittest

from ihmt import IHMT
from ihmt import storage
from ihmt.locking import WriteLock
from ihmt.models import NodeKind, StoreBusyError

from .base import PROJECT_ROOT, StoreTestCase

_WRITER = """
import sys
from ihmt import IHMT
memory = IHMT(sys.argv[1])
print("ready", flush=True)
sys.stdin.readline()
for index in range(int(sys.argv[3])):
    memory.ingest_text(f"note w{sys.argv[2]}n{index} of its own", source="mcp://claude-code")
    memory.record_fact("project", f"attribute-{sys.argv[2]}-{index}", "x", timestamp="2026-01-01")
"""


class ConcurrentWritersTests(StoreTestCase):
    PROCESSES = 3
    NOTES = 9

    def reachable(self, memory: IHMT) -> set:
        """Ids of the leaves a search can arrive at from the trunk."""
        found = set()
        stack = [ref for entry in memory.store.load_root().domains.values() for ref in entry.top_nodes]
        while stack:
            ref = stack.pop()
            if ref.kind is NodeKind.LEAF:
                self.assertNotIn(ref.id, found, "a leaf must hang from one branch only")
                found.add(ref.id)
            else:
                stack.extend(memory.store.load_node(ref.id).children)
        return found

    def test_simultaneous_saves_all_survive(self) -> None:
        writers = [
            subprocess.Popen(
                [sys.executable, "-c", _WRITER, str(self.workspace), str(number), str(self.NOTES)],
                cwd=PROJECT_ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            )
            for number in range(self.PROCESSES)
        ]
        for writer in writers:
            self.assertEqual(writer.stdout.readline().strip(), "ready")
        for writer in writers:  # every one has loaded the empty store by now
            writer.stdin.write("go\n")
            writer.stdin.flush()
        for writer in writers:
            writer.communicate(timeout=60)
            self.assertEqual(writer.returncode, 0)

        memory = IHMT(self.workspace)
        expected = self.PROCESSES * self.NOTES
        self.assertEqual(memory.stats()["leaves"], expected)
        self.assertEqual(len(self.reachable(memory)), expected)
        self.assertEqual(memory.stats()["facts"], expected)

    def test_a_store_object_builds_on_what_another_one_saved(self) -> None:
        other = IHMT(self.workspace)
        self.assertEqual(other.stats()["leaves"], 0)  # its copy of the catalog is now old
        self.memory.ingest_text("first note about harbours")
        other.ingest_text("second note about lighthouses")
        self.assertEqual(IHMT(self.workspace).stats()["leaves"], 2)

    def test_a_writer_that_never_finishes_is_reported(self) -> None:
        holding, release = threading.Event(), threading.Event()

        def hold() -> None:
            with self.memory.store.exclusive():
                holding.set()
                release.wait(10)

        thread = threading.Thread(target=hold)
        thread.start()
        holding.wait(10)
        original, storage.LOCK_TIMEOUT_SECONDS = storage.LOCK_TIMEOUT_SECONDS, 0.1
        try:
            with self.assertRaises(StoreBusyError):
                self.memory.ingest_text("a note that has to wait")
        finally:
            storage.LOCK_TIMEOUT_SECONDS = original
            release.set()
            thread.join()
        self.assertEqual(self.memory.ingest_text("a note after the wait").chunks, 1)

    def test_a_killed_writer_does_not_block_the_store(self) -> None:
        code = (
            "import os, sys; from ihmt import IHMT; m = IHMT(sys.argv[1]);\n"
            "with m.store.exclusive(): os._exit(9)"
        )
        done = subprocess.run([sys.executable, "-c", code, str(self.workspace)], cwd=PROJECT_ROOT, timeout=60)
        self.assertEqual(done.returncode, 9)
        self.assertEqual(self.memory.ingest_text("a note after the crash").chunks, 1)

    def test_one_lock_per_store_whatever_the_path_looks_like(self) -> None:
        path = self.memory.config.state_dir / "write.lock"
        twisted = self.memory.config.state_dir / os.pardir / "state" / "write.lock"
        self.assertIs(WriteLock.for_path(path), WriteLock.for_path(twisted))


if __name__ == "__main__":
    unittest.main()
