"""Every word of every leaf, so a detail deep inside a long one can be found.

The tree ranks a leaf by what its parent holds of it: title, a few keywords and
an excerpt. A name mentioned once in the middle of a conversation is in none of
them. This index keeps the words of the whole text and lets the navigator rank
leaves by all they say.

It is derived data in one SQLite file (``state/words.db``, standard library): it
is brought up to date by the first search that needs it and can be deleted at any
time. A leaf's id contains a hash of its text, so an indexed leaf never changes.
If the file cannot be used, searches go on with the tree alone.
"""

from __future__ import annotations

import math
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Set, Tuple

from .models import MalformedLeafError, MemoryLeaf, NodeKind, NodeNotFoundError
from .storage import MemoryStore
from .textutils import content_terms

#: Raise it when tokenizing or the layout changes: older files are rebuilt.
INDEX_VERSION = 1
#: Leaves read and written per transaction, so other sessions wait little.
CHUNK = 200
K1 = 1.5
B = 0.75

_SCHEMA = """
CREATE TABLE leaf (key INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, length INTEGER NOT NULL);
CREATE TABLE word (term TEXT NOT NULL, leaf INTEGER NOT NULL, count INTEGER NOT NULL,
                   PRIMARY KEY (term, leaf)) WITHOUT ROWID;
"""


@dataclass
class WordMatch:
    """How well one leaf's whole text answers a query."""

    group_scores: List[float]
    terms: Set[str] = field(default_factory=set)


class WordIndex:
    """Full-text ranking over the leaves of one store."""

    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    @property
    def path(self) -> Path:
        return self.store.config.state_dir / "words.db"

    def _open(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            if connection.execute("PRAGMA user_version").fetchone()[0] != INDEX_VERSION:
                connection.execute("BEGIN IMMEDIATE")
                if connection.execute("PRAGMA user_version").fetchone()[0] != INDEX_VERSION:
                    connection.execute("DROP TABLE IF EXISTS leaf")
                    connection.execute("DROP TABLE IF EXISTS word")
                    for statement in _SCHEMA.split(";"):
                        connection.execute(statement)
                    connection.execute(f"PRAGMA user_version = {INDEX_VERSION}")
                connection.execute("COMMIT")
        except BaseException:
            connection.close()
            raise
        return connection

    def clear(self) -> None:
        """Forget everything; the next search builds the index again."""
        try:
            with closing(self._open()) as connection:
                connection.execute("BEGIN IMMEDIATE")
                connection.execute("DELETE FROM word")
                connection.execute("DELETE FROM leaf")
                connection.execute("COMMIT")
        except sqlite3.Error:
            try:
                self.path.unlink()  # damaged: start from nothing
            except OSError:
                pass

    def sync(self) -> int:
        """Index the leaves that are not in yet; return how many were added."""
        with closing(self._open()) as connection:
            return self._sync(connection)

    def _sync(self, connection: sqlite3.Connection) -> int:
        indexed = {row[0] for row in connection.execute("SELECT id FROM leaf")}
        missing = [
            entry.id
            for entry in self.store.catalog.entries.values()
            if entry.kind is NodeKind.LEAF and entry.id not in indexed
        ]
        for start in range(0, len(missing), CHUNK):
            read = []
            for leaf_id in missing[start : start + CHUNK]:
                try:
                    read.append((leaf_id, Counter(self._terms(self.store.load_leaf(leaf_id)))))
                except (NodeNotFoundError, MalformedLeafError, UnicodeDecodeError):
                    continue
            connection.execute("BEGIN IMMEDIATE")
            for leaf_id, counts in read:
                added = connection.execute(
                    "INSERT OR IGNORE INTO leaf (id, length) VALUES (?, ?)", (leaf_id, sum(counts.values()))
                )
                if added.rowcount == 1:  # 0: another session indexed it meanwhile
                    connection.executemany(
                        "INSERT INTO word VALUES (?, ?, ?)",
                        [(term, added.lastrowid, count) for term, count in counts.items()],
                    )
            connection.execute("COMMIT")
        return len(missing)

    @staticmethod
    def _terms(leaf: MemoryLeaf) -> List[str]:
        """The words of a leaf; those of its title and tags weigh more."""
        terms = content_terms(leaf.title) * 2 + content_terms(leaf.content)
        for tag in leaf.tags:
            terms += content_terms(tag.replace(":", " "))
        return terms

    def match(self, groups: Sequence[Sequence[str]]) -> Dict[str, WordMatch]:
        """BM25 of every leaf holding a word of ``groups``, by leaf id.

        Raises:
            sqlite3.Error: If the index cannot be read or written.
        """
        with closing(self._open()) as connection:
            self._sync(connection)
            total, average = connection.execute("SELECT COUNT(*), AVG(length) FROM leaf").fetchone()
            found: Dict[str, WordMatch] = {}
            for number, group in enumerate(groups):
                for term in dict.fromkeys(group):
                    rows = connection.execute(
                        "SELECT leaf.id, leaf.length, word.count FROM word JOIN leaf ON leaf.key = word.leaf"
                        " WHERE word.term = ?",
                        (term,),
                    ).fetchall()
                    weight = math.log(1.0 + (total - len(rows) + 0.5) / (len(rows) + 0.5))
                    for leaf_id, length, count in rows:
                        match = found.setdefault(leaf_id, WordMatch([0.0] * len(groups)))
                        match.terms.add(term)
                        match.group_scores[number] += (
                            weight * count * (K1 + 1) / (count + K1 * (1 - B + B * length / average))
                        )
            return found

    def holders(self, words: Iterable[str], stem: int) -> Tuple[int, Dict[str, Set[str]]]:
        """How many leaves there are, and which hold each of ``words``.

        A word of ``stem`` letters or more stands for every word that begins with it.

        Raises:
            sqlite3.Error: If the index cannot be read or written.
        """
        with closing(self._open()) as connection:
            self._sync(connection)
            total = connection.execute("SELECT COUNT(*) FROM leaf").fetchone()[0]
            found: Dict[str, Set[str]] = {}
            for word in words:
                last = word + "\U0010ffff" if len(word) >= stem else word
                rows = connection.execute(
                    "SELECT DISTINCT leaf.id FROM word JOIN leaf ON leaf.key = word.leaf"
                    " WHERE word.term >= ? AND word.term <= ?",
                    (word, last),
                )
                found[word] = {row[0] for row in rows}
            return total, found


__all__ = ["WordIndex", "WordMatch"]
