import unittest


class BuildPromptTests(unittest.TestCase):
    def test_includes_the_question_and_numbered_passages(self):
        from askmydocs.answering import build_prompt

        question = "How long do I have to send back an overseas order?"
        context = (
            "[1] International orders can be returned within 30 days.\n\n"
            "[2] Standard shipping takes five days."
        )

        prompt = build_prompt(question, context)

        self.assertIn(f"Question:\n{question}", prompt)
        self.assertIn(f"Passages:\n{context}", prompt)

    def test_includes_the_fallback_sentence(self):
        from askmydocs.answering import build_prompt

        prompt = build_prompt(
            "Do you offer free gift wrapping?",
            "[1] International orders can be returned within 30 days.",
        )

        self.assertIn("I couldn't find that in the documents.", prompt)


class AnswerFromHitsTests(unittest.TestCase):
    def test_sends_the_prompt_and_returns_the_answer_with_its_lookup(self):
        from unittest.mock import Mock

        from askmydocs.answering import answer_from_hits, build_context, build_prompt

        question = "How long do I have to send back an overseas order?"
        hits = [{
            "text": "International orders can be returned within 30 days.",
            "source": "policies/returns.md",
            "chunk_index": 0,
        }]
        generate = Mock(return_value="You have 30 days to return it [1].")

        answer, citations = answer_from_hits(question, hits, generate)

        context, _ = build_context(hits)
        generate.assert_called_once_with(build_prompt(question, context))
        self.assertEqual(answer, "You have 30 days to return it [1].")
        self.assertEqual(
            citations, {1: {"source": "policies/returns.md", "chunk_index": 0}}
        )

    def test_returns_the_fallback_without_calling_the_model_when_no_hits(self):
        from unittest.mock import Mock

        from askmydocs.answering import answer_from_hits

        generate = Mock()

        result = answer_from_hits("Do you offer gift wrapping?", [], generate)

        self.assertEqual(result, ("I couldn't find that in the documents.", {}))
        generate.assert_not_called()


class CitedAnswerTests(unittest.TestCase):
    def test_returns_only_the_cited_source(self):
        from askmydocs.answering import cited_answer

        returns = {"source": "returns.md", "chunk_index": 0}
        lookup = {1: returns, 2: {"source": "shipping.txt", "chunk_index": 0}}
        self.assertEqual(cited_answer("30 days [1].", lookup), ("30 days [1].", {1: returns}))

    def test_uses_fallback_for_a_missing_or_invalid_citation(self):
        from askmydocs.answering import FALLBACK, cited_answer

        for answer in ("No gift wrapping.", "30 days [99].", f"Gift wrapping?\n{FALLBACK}"):
            with self.subTest(answer=answer):
                self.assertEqual(cited_answer(answer, {1: {"source": "returns.md"}}), (FALLBACK, {}))
