import os
import unittest
from io import BytesIO
from pathlib import Path
from time import time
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


class HomeAuthTests(unittest.TestCase):
    def app(self, *, login=False, signup=False, user=None):
        app_path = Path(__file__).resolve().parents[1] / "app.py"
        app = AppTest.from_file(str(app_path), default_timeout=45)
        app.user = {"is_logged_in": False} if user is None else user
        app.secrets["auth"] = {}
        if login:
            credentials = {
                "client_id": "test-client",
                "client_secret": "test-secret",
                "server_metadata_url": "https://example.test/.well-known/openid-configuration",
            }
            app.secrets["auth"] = {
                **credentials,
                "cookie_secret": "test-cookie-secret",
                "redirect_uri": "http://localhost:8501/oauth2callback",
            }
            if signup:
                app.secrets["auth"]["signup"] = {
                    **credentials,
                    "authorize_params": {"screen_hint": "signup", "prompt": "login"},
                }
        return app.run()

    def test_home_page_buttons_start_the_corresponding_auth_flow(self):
        app = self.app(login=True, signup=True)
        self.assertFalse(app.exception)
        self.assertEqual(
            [widget.label for widget in app.main.button],
            ["Log in", "Sign up", "Continue as guest"],
        )
        with patch("askmydocs.ui.st.login") as login:
            button(app, "Log in").click().run()
            login.assert_called_once_with()
        with patch("askmydocs.ui.st.login") as login:
            button(app, "Sign up").click().run()
            login.assert_called_once_with("signup")

    def test_existing_login_configuration_keeps_login_available(self):
        app = self.app(login=True)
        self.assertFalse(app.exception)
        self.assertFalse(button(app, "Log in").proto.disabled)
        self.assertTrue(button(app, "Sign up").proto.disabled)

    def test_missing_auth_configuration_leaves_guest_available(self):
        app = self.app()
        self.assertFalse(app.exception)
        self.assertTrue(button(app, "Log in").proto.disabled)
        self.assertTrue(button(app, "Sign up").proto.disabled)
        self.assertFalse(button(app, "Continue as guest").proto.disabled)

    def test_google_profile_and_sign_out_in_the_account_menu(self):
        photo = "https://lh3.googleusercontent.com/a/example"
        app = self.app(login=True, user={
            "is_logged_in": True, "iss": "https://example.test/", "sub": "google-oauth2|123",
            "exp": time() + 600, "name": "Amelia Park", "picture": photo,
        })
        self.assertFalse(app.exception)
        self.assertIn(photo, app.html[0].body)
        self.assertNotIn("Sign out", [widget.label for widget in app.sidebar.button])
        menu = app.get("popover")[0]
        self.assertEqual(menu.proto.popover.label, "Account options")
        self.assertEqual([widget.label for widget in menu.button], ["Sign out"])

        app.session_state["messages"] = ["temporary workspace message"]
        with patch("askmydocs.ui.st.logout") as logout:
            button(app, "Sign out").click().run()
            logout.assert_called_once_with()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["messages"], [])

    def test_profile_uses_a_name_initial_without_a_google_picture(self):
        app = self.app(login=True, user={
            "is_logged_in": True, "iss": "https://example.test/", "sub": "auth0|123",
            "exp": time() + 600, "name": "  Élodie Smith", "picture": "https://example.test/photo",
        })
        self.assertFalse(app.exception)
        self.assertIn('content: "É"', app.html[0].body)
        self.assertNotIn("https://example.test/photo", app.html[0].body)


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

    def test_saved_project_history_is_read_only_and_restore_adds_a_revision(self):
        from dataclasses import replace
        from unittest.mock import Mock

        from askmydocs.projects import Project, ProjectVersion

        project = Project("fixture-project", "Notes", "2099-12-31", 0, "unused")
        snapshots = {}

        def create(actor, name, data):
            self.assertTrue(actor.member)
            return save(actor, project.id, 0, data)

        def save(actor, project_id, revision, data):
            nonlocal project
            self.assertTrue(actor.member)
            self.assertEqual(project_id, project.id)
            self.assertEqual(revision, project.revision)
            project = replace(project, revision=revision + 1)
            snapshots[project.revision] = data
            return project

        store = Mock()
        store.take_rate.return_value = 0
        store.list_owned.side_effect = lambda _: [project] if snapshots else []
        store.current_for_view.side_effect = lambda actor, project_id, version: project
        store.create.side_effect = create
        store.save.side_effect = save
        store.open.side_effect = lambda actor, project_id, version=None: (
            project, snapshots[version or project.revision]
        )
        store.versions.side_effect = lambda *_: [
            ProjectVersion(version, "2026-12-17", len(snapshots[version]), "unused")
            for version in sorted(snapshots, reverse=True)
        ]

        with (
            patch("askmydocs.ui.session_actor", return_value=Actor("history-member", member=True)),
            patch("askmydocs.ui.configured_store", return_value=store),
        ):
            app = AppTest.from_file(self.app_path, default_timeout=45).run()
            app.text_input[0].set_value("Notes")
            app.file_uploader[0].upload("notes.txt", b"Version one", "text/plain").run()
            button(app, "Index documents").click().run()
            self.assertFalse(app.exception)
            next(widget for widget in app.text_area if widget.label == "File contents").set_value("Version two")
            button(app, "Review change").click().run()
            button(app, "Apply change").click().run()
            self.assertEqual(project.revision, 2)
            next(widget for widget in app.selectbox if widget.label == "Project version").set_value(1).run()
            button(app, "Open version").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state.workspace.viewed_version, 1)
            self.assertNotIn("Edit file", [item.label for item in app.expander])
            self.assertEqual(app.session_state.workspace.file("notes.txt").read_text(), "Version one")
            button(app, "Restore as new version").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(project.revision, 3)
            self.assertEqual(snapshots[3], snapshots[1])
            self.assertIn(2, snapshots)
            self.assertIsNone(app.session_state.workspace.viewed_version)
