import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call

from demo_retrieval import retrieve


class DemoRetrievalTests(unittest.TestCase):
    def test_retrieves_the_returns_passage(self):
        shipping = "Standard delivery takes five days."
        returns = "International orders can be returned within 30 days."
        question = "How long do I have to send back an overseas order?"

        model = Mock()
        model.encode.side_effect = [
            [[0.0, 1.0], [1.0, 0.0]],  # Shipping, then returns
            [[1.0, 0.0]],              # Question
        ]

        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "a_shipping.txt").write_text(shipping, encoding="utf-8")
            (folder / "b_returns.md").write_text(returns, encoding="utf-8")

            results = retrieve(folder, question, model, k=1)

        self.assertEqual(
            model.encode.call_args_list,
            [call([shipping, returns]), call([question])],
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source"], "b_returns.md")
        self.assertEqual(results[0]["text"], returns)
        self.assertAlmostEqual(results[0]["score"], 1.0)