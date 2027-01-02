"""Cutting conversations into passages, and ranking them."""

from __future__ import annotations

import unittest

from ihmt.passages import PASSAGE_CHARS, split_passages, stems


class PassageTests(unittest.TestCase):
    def test_no_text_is_lost_and_pieces_stay_short(self) -> None:
        text = "\n\n".join(f"Párrafo {n}: " + "palabra " * 20 for n in range(30)) + "\n- uno\n- dos"
        pieces = split_passages(text)
        self.assertGreater(len(pieces), 5)
        self.assertTrue(all(len(piece) <= PASSAGE_CHARS + 1 for piece in pieces))
        self.assertEqual("".join("".join(pieces).split()), "".join(text.split()))

    def test_a_wall_of_text_is_cut_too(self) -> None:
        pieces = split_passages("x" * (PASSAGE_CHARS * 7))
        self.assertGreater(len(pieces), 3)
        self.assertEqual(sum(map(len, pieces)), PASSAGE_CHARS * 7)
        self.assertEqual(split_passages(""), [])

    def test_singular_and_plural_share_a_stem(self) -> None:
        self.assertEqual(stems("puertos"), stems("el puerto"))


if __name__ == "__main__":
    unittest.main()
