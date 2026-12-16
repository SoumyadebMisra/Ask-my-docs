import os
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from streamlit.testing.v1 import AppTest

from askmydocs.auth import Actor
from askmydocs.limits import LimitReached


class TestModel:
    def encode(self, texts):
        return [[1.0, float(len(text))] for text in texts]


def button(app, label):
    return next(widget for widget in app.button if widget.label == label)


class WorkspaceFlowTests(unittest.TestCase):
    def setUp(self):
        settings = patch.dict(os.environ, {"ASK_DOCS_BACKEND": "search"})
        embedding = patch("askmydocs.ui.embedding_model", return_value=TestModel())
        storage = patch("askmydocs.ui.configured_store", return_value=None)
        auth = patch("askmydocs.ui.configured", return_value=False)
        for patcher in (settings, embedding, storage, auth):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.app_path = str(Path(__file__).resolve().parents[1] / "app.py")

    def ready_app(self, *, guest=False):
        app = AppTest.from_file(self.app_path, default_timeout=45).run()
        self.assertFalse(app.exception)
        if guest:
            button(app, "Continue as guest").click().run()
        app.file_uploader[0].set_value([
            ("docs/returns.md", b"Returns are due within 30 days.", "text/markdown"),
            ("shipping.txt", b"Delivery takes five business days.", "text/plain"),
        ]).run()
        button(app, "Index documents").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        return app

    def test_guest_has_scoped_search_and_no_editor(self):
        app = self.ready_app(guest=True)
        self.assertNotIn("Edit file", [item.label for item in app.expander])
        app.checkbox[0].check().run()
        app.chat_input[0].set_value("When are returns due?").run()
        self.assertFalse(app.exception)
        hits = app.session_state.messages[-1][3]
        self.assertEqual([hit["source"] for hit in hits], ["docs/returns.md"])

    def test_member_applies_an_edit_and_exports_the_revised_file(self):
        with patch("askmydocs.ui.session_actor", return_value=Actor("test-member", member=True)):
            app = self.ready_app()
            editor = next(widget for widget in app.text_area if widget.label == "File contents")
            editor.set_value("Returns are due within 45 days.")
            button(app, "Review change").click().run()
            self.assertEqual(app.session_state.draft.original, "Returns are due within 30 days.")
            button(app, "Apply change").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            app.checkbox[0].check().run()
            app.chat_input[0].set_value("When are returns due now?").run()
            self.assertEqual(app.session_state.messages[-1][3][0]["text"],
                             "Returns are due within 45 days.")
            with ZipFile(BytesIO(app.session_state.workspace.archive())) as archive:
                self.assertEqual(archive.read("docs/returns.md"), b"Returns are due within 45 days.")

    def test_blocked_question_skips_retrieval_and_generation(self):
        app = self.ready_app(guest=True)
        with patch("askmydocs.ui.consume", side_effect=LimitReached(15)), patch("askmydocs.ui.search") as search:
            app.chat_input[0].set_value("When are returns due?").run()
        self.assertFalse(app.exception)
        self.assertIn("Rate limit reached", app.warning[0].value)
        search.assert_not_called()
