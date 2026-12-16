import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import numpy as np
from chromadb.errors import NotFoundError


class OpenCollectionTests(unittest.TestCase):
    def test_create_and_reopen_preserves_records_and_cosine_distance(self):
        from askmydocs.vector_store import open_collection

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "index"
            collection = open_collection(db_path, create=True)
            self.assertEqual(collection.configuration["hnsw"]["space"], "cosine")
            collection.add(
                ids=["returns#0"],
                documents=["International orders can be returned within 30 days."],
                embeddings=[[1.0, 0.0]],
            )

            reopened = open_collection(db_path)
            self.assertEqual(reopened.count(), 1)
            self.assertEqual(reopened.get(ids=["returns#0"])["ids"], ["returns#0"])

            reopened_for_indexing = open_collection(db_path, create=True)
            self.assertEqual(reopened_for_indexing.count(), 1)

    def test_open_without_create_requires_an_existing_collection(self):
        from askmydocs.vector_store import open_collection

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "index"
            with self.assertRaises(NotFoundError):
                open_collection(db_path)


class IndexFolderTests(unittest.TestCase):
    def test_stores_aligned_records_in_one_batch_without_duplicates(self):
        from askmydocs.vector_store import index_folder, open_collection

        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "docs"
            (folder / "policies").mkdir(parents=True)
            returns = "International orders can be returned within 30 days."
            shipping = "Standard shipping takes five days."
            (folder / "policies" / "returns.md").write_text(returns, encoding="utf-8")
            (folder / "shipping.txt").write_text(shipping, encoding="utf-8")

            model = Mock()
            model.encode.return_value = np.array([[1.0, 0.0], [0.0, 1.0]])
            collection = open_collection(root / "index", create=True)

            written = index_folder(folder, collection, model)
            model.encode.assert_called_once_with([returns, shipping])
            record = collection.get(
                ids=["shipping.txt#0"],
                include=["documents", "embeddings", "metadatas"],
            )
            self.assertEqual(record["documents"], [shipping])
            self.assertEqual(record["embeddings"][0].tolist(), [0.0, 1.0])
            self.assertEqual(
                record["metadatas"], [{"source": "shipping.txt", "chunk_index": 0}]
            )
            self.assertEqual(collection.count(), 2)
            index_folder(folder, collection, model)
            self.assertEqual(collection.count(), 2)
            self.assertEqual(written, 2)

    def test_empty_folder_returns_zero_without_embedding(self):
        from askmydocs.vector_store import index_folder, open_collection

        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "docs"
            folder.mkdir()
            collection = open_collection(root / "index", create=True)
            model = Mock()
            model.encode.side_effect = AssertionError("An empty folder should skip embedding")

            self.assertEqual(index_folder(folder, collection, model), 0)
            model.encode.assert_not_called()
            self.assertEqual(collection.count(), 0)


class SearchTests(unittest.TestCase):
    def test_returns_ranked_passages_with_sources_and_cosine_scores(self):
        from askmydocs.vector_store import open_collection, search

        with TemporaryDirectory() as directory:
            collection = open_collection(Path(directory) / "index", create=True)
            returns = "International orders can be returned within 30 days."
            shipping = "Standard shipping takes five days."
            collection.add(
                ids=["shipping.txt#0", "policies/returns.md#0"],
                documents=[shipping, returns],
                embeddings=[[0.0, 1.0], [1.0, 0.0]],
                metadatas=[
                    {"source": "shipping.txt", "chunk_index": 0},
                    {"source": "policies/returns.md", "chunk_index": 0},
                ],
            )
            question = "How long do I have to send back an overseas order?"
            model = Mock()
            model.encode.return_value = np.array([[1.0, 0.0]])

            hits = search(question, collection, model, k=2)

            model.encode.assert_called_once_with([question])
            self.assertEqual([hit["text"] for hit in hits], [returns, shipping])
            self.assertEqual(hits[0]["source"], "policies/returns.md")
            self.assertEqual(hits[0]["chunk_index"], 0)
            self.assertAlmostEqual(hits[0]["score"], 1.0)
            self.assertAlmostEqual(hits[1]["score"], 0.0)
            self.assertEqual(len(search(question, collection, model, k=1)), 1)

    def test_empty_collection_returns_no_hits_without_embedding(self):
        from askmydocs.vector_store import open_collection, search

        with TemporaryDirectory() as directory:
            collection = open_collection(Path(directory) / "index", create=True)
            model = Mock()

            self.assertEqual(search("What is the returns policy?", collection, model), [])
            model.encode.assert_not_called()

    def test_rejects_invalid_inputs_even_when_collection_is_empty(self):
        from askmydocs.vector_store import open_collection, search

        with TemporaryDirectory() as directory:
            collection = open_collection(Path(directory) / "index", create=True)
            model = Mock()

            for question, k in ((" \t", 3), ("What is the policy?", 0)):
                with self.subTest(question=question, k=k):
                    with self.assertRaises(ValueError):
                        search(question, collection, model, k=k)

            model.encode.assert_not_called()
