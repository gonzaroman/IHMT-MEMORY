"""Finding the few paragraphs of a conversation that answer a question.

A curated note is about one thing and is returned whole. A stretch of conversation
is about many: its best fragment often holds the answer to another question, and
most of its text is beside the point. So conversations are searched twice: the word
index picks the fragments worth opening, and their paragraphs compete with each
other. Several short passages from different moments cost less context than one
long fragment, and hold the answer more often.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set

from .models import MalformedLeafError, NodeNotFoundError
from .storage import MemoryStore
from .textutils import content_terms
from .word_index import WordIndex

#: Characters of one passage: a couple of short paragraphs.
PASSAGE_CHARS = 700
#: Fragments opened per search; the word index has already ranked them.
CANDIDATES = 60
#: Words are compared by their beginning, so "puerto" finds "puertos".
STEM = 6
#: How much the rest of the fragment counts, next to the passage itself.
CONTEXT_WEIGHT = 0.3
K1 = 1.2
B = 0.75

_BREAK = re.compile(r"\n(?=\s*\n|[-*|#\d])")


@dataclass
class Passage:
    """A short stretch of a conversation that matches a query."""

    leaf_id: str
    date: str
    domain: str
    text: str
    score: float
    #: Share of the query found in the passage and its fragment, by weight of each word.
    coverage: float


def stems(text: str) -> List[str]:
    return [term[:STEM] for term in content_terms(text) if len(term) > 2]


def split_passages(text: str, size: int = PASSAGE_CHARS) -> List[str]:
    """Cut ``text`` at blank lines and list items into pieces of about ``size``."""
    pieces: List[str] = []
    current = ""
    for part in _BREAK.split(text):
        for start in range(0, max(len(part), 1), size * 2):  # a wall of text has no breaks
            block = part[start : start + size * 2]
            if current and len(current) + len(block) > size:
                pieces.append(current)
                current = ""
            current += ("\n" if current else "") + block
    pieces.append(current)
    return [piece.strip() for piece in pieces if piece.strip()]


def find_passages(
    store: MemoryStore,
    queries: Sequence[str],
    *,
    top_k: int = 4,
    since: str = "",
    path_prefix: Optional[str] = None,
) -> List[Passage]:
    """The passages that best match any of ``queries``, best first.

    Raises:
        sqlite3.Error: If the word index cannot be read or written.
    """
    wanted = [words for words in (set(stems(query)) for query in queries) if words]
    if not wanted:
        return []
    every: Set[str] = set().union(*wanted)

    def admissible(leaf_id: str) -> bool:
        entry = store.catalog.entries.get(leaf_id)
        return (
            entry is not None
            and not (since and entry.timestamp[:10] < since[:10])
            and not (path_prefix and not entry.source.startswith(path_prefix))
        )

    total, holders = WordIndex(store).holders(every, STEM)
    weight = {word: math.log(1 + (total - len(ids) + 0.5) / (len(ids) + 0.5)) for word, ids in holders.items()}
    rank: Dict[str, float] = {}
    for words in wanted:
        scores: Counter = Counter()
        for word in words:
            for leaf_id in holders[word]:
                scores[leaf_id] += weight[word]
        for leaf_id, score in scores.items():
            rank[leaf_id] = max(rank.get(leaf_id, 0.0), score)
    ranked = sorted((i for i in rank if admissible(i)), key=lambda i: (-rank[i], i))[:CANDIDATES]

    pieces = []
    for leaf_id in ranked:
        try:
            leaf = store.load_leaf(leaf_id)
        except (NodeNotFoundError, MalformedLeafError, UnicodeDecodeError):
            continue
        for text in split_passages(leaf.content):
            pieces.append((leaf_id, text, Counter(stems(text))))
    if not pieces:
        return []
    average = sum(sum(counts.values()) for _, _, counts in pieces) / len(pieces) or 1.0

    found = []
    for leaf_id, text, counts in pieces:
        length = sum(counts.values())
        best = (0.0, 0.0)
        for words in wanted:
            here = [word for word in words if word in counts]
            if not here:
                continue
            around = sum(weight[word] for word in words if leaf_id in holders[word])
            score = CONTEXT_WEIGHT * around + sum(
                weight[w] * counts[w] * (K1 + 1) / (counts[w] + K1 * (1 - B + B * length / average)) for w in here
            )
            best = max(best, (score, around / sum(weight[word] for word in words)))
        if best[0] > 0:
            entry = store.catalog.entries[leaf_id]
            found.append(Passage(leaf_id, entry.timestamp[:10], entry.domain, text, *best))
    found.sort(key=lambda p: (-p.score, p.leaf_id))

    chosen: List[Passage] = []
    seen: Set[str] = set()
    for passage in found:
        if passage.text not in seen:
            seen.add(passage.text)
            chosen.append(passage)
        if len(chosen) == top_k:
            break
    return chosen


__all__ = ["Passage", "find_passages", "split_passages", "stems"]
