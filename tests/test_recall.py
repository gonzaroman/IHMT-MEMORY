"""Recall: a stored note must be found by its own words, however full the store is."""

from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path

from ihmt import IHMT
from ihmt.config import IHMTConfig
from ihmt.semantic_navigator import SemanticNavigator

from .base import StoreTestCase

_SYLLABLES = "ba ce di fo gu la me ni po ru sa te vi zo mar tel run pos cam bri".split()


class RecallTests(unittest.TestCase):
    NOTES = 400

    def test_notes_are_found_by_words_of_their_opening(self) -> None:
        rng = random.Random(5)
        vocabulary = sorted({"".join(rng.choices(_SYLLABLES, k=3)) for _ in range(900)})
        with tempfile.TemporaryDirectory() as folder:
            memory = IHMT.initialize(folder)
            notes = {}
            with memory.store.batch():
                memory.ingestor.auto_consolidate = False
                for _ in range(self.NOTES):
                    words = rng.sample(vocabulary, 25)
                    leaf = memory.ingest_text(" ".join(words) + ".", domain="notes").leaf_ids[0]
                    notes[leaf] = words
                memory.consolidate()

            hits = 0
            asked = rng.sample(sorted(notes), 60)
            for leaf in asked:
                response = memory.search(" ".join(rng.sample(notes[leaf], 5)), top_k=3, include_content=False)
                hits += bool(response.results) and response.results[0].leaf_id == leaf
        self.assertGreaterEqual(hits / len(asked), 0.9)

    def test_a_domain_whose_digest_misses_the_query_is_still_searched(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            memory = IHMT.initialize(folder)
            memory.ingest_text("harbour harbour harbour schedule", domain="alpha")
            memory.ingest_text("The lighthouse keeper is called Ermenegilda.", domain="beta")
            # A digest holds a few keywords; make it one that says nothing of the query.
            root = memory.store.load_root()
            root.domains["beta"].keywords, root.domains["beta"].summary = ["ledger"], "Accounts."
            memory.store.save_root(root)

            best = SemanticNavigator(memory.store).search("harbour lighthouse keeper Ermenegilda").best
            self.assertIn("Ermenegilda", best.content)


class WholeTextTests(StoreTestCase):
    """A detail in the middle of a long text is in no title, keyword or excerpt."""

    def setUp(self) -> None:
        super().setUp()
        steps = " ".join(f"Step {w}: check the {w}, restart the {w} and log the {w}." for w in "proxy cache disk queue mail".split())
        self.long = self.memory.ingest_text(f"Deployment notes. {steps * 2} Ring Ermenegilda about the parking badge.").leaf_ids[0]
        self.memory.ingest_text("The parking garage closes at ten.")

    def test_a_detail_deep_inside_is_found(self) -> None:
        for query in ("Ermenegilda", "ring Ermenegilda parking badge"):
            response = self.memory.search(query)
            self.assertEqual(response.best.leaf_id, self.long, query)
            self.assertTrue(response.found)
        self.assertFalse(self.memory.search("Hildegard").results)

    def test_filters_apply_to_what_the_index_adds(self) -> None:
        self.assertFalse(self.memory.search("Ermenegilda badge", path_prefix="session://other/").results)
        self.assertFalse(self.memory.search("Ermenegilda badge", since="2999-01-01").results)

    def test_the_index_is_disposable(self) -> None:
        self.memory.search("Ermenegilda")
        path = self.memory.words.path
        path.unlink()
        self.assertEqual(self.memory.search("Ermenegilda").best.leaf_id, self.long)
        path.write_bytes(b"not a database, only noise " * 100)
        self.assertTrue(self.memory.search("deployment notes proxy").results, "the tree answers alone")
        self.memory.rebuild()
        self.assertEqual(self.memory.search("Ermenegilda").best.leaf_id, self.long)

    def test_a_note_saved_by_another_session_is_indexed(self) -> None:
        self.memory.search("Ermenegilda")
        filler = "Plain words about nothing in particular. " * 20
        IHMT(self.workspace).ingest_text(filler + "The gate code belongs to Wenceslao.")
        self.memory.store.reload()
        self.assertIn("Wenceslao", self.memory.search("Wenceslao gate").best.content)


class BeamMigrationTests(unittest.TestCase):
    def load(self, **saved) -> IHMTConfig:  # type: ignore[no-untyped-def]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ihmt_memory" / "ihmt.config.json"
            path.parent.mkdir()
            path.write_text(json.dumps(saved), encoding="utf-8")
            return IHMTConfig.load(folder)

    def test_an_existing_store_gets_the_new_default(self) -> None:
        self.assertEqual(self.load(schema_version=1, beam_width=3, branch_factor=4).beam_width, IHMTConfig().beam_width)

    def test_a_width_someone_chose_is_respected(self) -> None:
        self.assertEqual(self.load(schema_version=1, beam_width=6).beam_width, 6)
        self.assertEqual(self.load(schema_version=2, beam_width=3).beam_width, 3)


if __name__ == "__main__":
    unittest.main()
