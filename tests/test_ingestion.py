import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from askmydocs.ingestion import load_chunks


class LoadChunksTests(unittest.TestCase):
    def test_loads_both_files_with_relative_sources(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "shipping.txt").write_text("Five days.", encoding="utf-8")
            (folder / "policies").mkdir()
            (folder / "policies" / "returns.md").write_text(
                "International orders can be returned within 30 days.",
                encoding="utf-8",
            )

            records = load_chunks(folder, max_words=4, overlap_words=0)

        self.assertEqual(
            [(record["source"], record["chunk_index"]) for record in records],
            [("policies/returns.md", 0), ("policies/returns.md", 1), ("shipping.txt", 0)],
        )