import unittest

from askmydocs.chunking import chunk_text


class ChunkTextTests(unittest.TestCase):
    def test_keeps_final_short_chunk(self):
        self.assertEqual(
            chunk_text("one two three four five", max_words=2, overlap_words=0),
            ["one two", "three four", "five"],
        )

    def test_overlap_keeps_the_whole_rule_in_one_chunk(self):
        rule = "International orders can be returned within 30 days."
        text = f"Returns policy. {rule}"

        self.assertEqual(
            chunk_text(text, max_words=8, overlap_words=0),
            ["Returns policy. International orders can be returned within", "30 days."],
        )
        self.assertEqual(
            chunk_text(text, max_words=8, overlap_words=6),
            ["Returns policy. International orders can be returned within", rule],
        )

    def test_rejects_overlap_that_prevents_progress(self):
        with self.assertRaises(ValueError):
            chunk_text("one two three", max_words=2, overlap_words=2)

    def test_validates_settings_even_for_blank_or_short_text(self):
        for text in ("", " \t\n", "one"):
            for max_words, overlap_words in ((0, 0), (-1, 0), (2, -1), (2, 2), (2, 3)):
                with self.subTest(text=text, max_words=max_words, overlap_words=overlap_words):
                    with self.assertRaises(ValueError):
                        chunk_text(text, max_words, overlap_words)

    def test_blank_text_produces_no_chunks(self):
        for text in ("", " \t\n"):
            with self.subTest(text=text):
                self.assertEqual(chunk_text(text, max_words=3, overlap_words=1), [])

    def test_normalizes_whitespace_in_short_chunks(self):
        self.assertEqual(
            chunk_text("  one\t\ntwo  ", max_words=3, overlap_words=1),
            ["one two"],
        )
