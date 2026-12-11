import unittest

from chunking import chunk_text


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
