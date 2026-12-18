import unittest

from askmydocs.retrieval import cosine_similarity, rank_chunks


class CosineSimilarityTests(unittest.TestCase):
    def test_same_direction_with_different_lengths(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [3, 0]), 1.0)

    def test_perpendicular_vectors(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)

    def test_partial_alignment(self):
        self.assertAlmostEqual(cosine_similarity([3, 4], [4, 3]), 0.96)

    def test_rejects_invalid_vectors(self):
        with self.assertRaises(ValueError):
            cosine_similarity([1, 0], [1])

        with self.assertRaises(ValueError):
            cosine_similarity([1, 0], [0, 0])

class RankChunksTests(unittest.TestCase):
    def test_returns_top_two_with_their_original_sources(self):
        chunks = [
            {
                "text": "Standard delivery takes five days.",
                "source": "shipping.txt",
                "chunk_index": 0,
            },
            {
                "text": "International orders can be returned within 30 days.",
                "source": "policies/returns.md",
                "chunk_index": 1,
            },
            {
                "text": "Start a return from your order history.",
                "source": "help.md",
                "chunk_index": 0,
            },
        ]

        results = rank_chunks(
            query_vector=[1.0, 0.0],
            chunks=chunks,
            chunk_vectors=[[0.0, 1.0], [3.0, 0.0], [1.0, 1.0]],
            k=2,
        )

        self.assertEqual(len(results), 2)
        for result, expected in zip(results, [chunks[1], chunks[2]]):
            for key in ("text", "source", "chunk_index"):
                self.assertEqual(result[key], expected[key])

        self.assertAlmostEqual(results[0]["score"], 1.0)
        self.assertAlmostEqual(results[1]["score"], 2**-0.5)