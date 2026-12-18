import unittest
from unittest.mock import Mock, patch

import requests

from askmydocs.auth import Actor
from askmydocs.projects import ProjectStore


class ProjectStorageTests(unittest.TestCase):
    def setUp(self):
        self.actor = Actor("project-owner", member=True)
        self.store = ProjectStore("https://fixture.supabase.co", "sb_secret_fixture")

    def test_open_looks_up_only_owned_unexpired_projects(self):
        reply = Mock(ok=True)
        reply.json.return_value = []
        with patch("askmydocs.projects.requests.request", return_value=reply) as request:
            with self.assertRaisesRegex(ValueError, "unavailable"):
                self.store.open(self.actor, "someone-elses-project")
        request.assert_called_once()
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["owner_key"], "eq.project-owner")
        self.assertEqual(params["expires_at"], "gt.now")
        self.assertEqual(params["id"], "eq.someone-elses-project")

    def test_guest_cannot_list_projects(self):
        with patch("askmydocs.projects.requests.request") as request:
            with self.assertRaises(PermissionError):
                self.store.list_owned(Actor("guest", member=False))
        request.assert_not_called()

    def test_failed_zip_upload_does_not_publish_a_new_revision(self):
        stage, upload = Mock(ok=True), requests.Response()
        stage.content = b'"project/staged.zip"'
        stage.json.return_value = "project/staged.zip"
        upload.status_code = 503
        upload._content = b'{}'
        with patch("askmydocs.projects.requests.request", side_effect=[stage, upload]) as request:
            with self.assertRaises(requests.HTTPError):
                self.store.save(self.actor, "project", 2, b"archive")
        stage_call, upload_call = request.call_args_list
        self.assertTrue(stage_call.args[1].endswith("/stage_workspace_blob"))
        self.assertEqual(stage_call.kwargs["json"]["p_revision"], 2)
        self.assertEqual(stage_call.kwargs["json"]["p_size"], len(b"archive"))
        self.assertTrue(upload_call.args[1].endswith("/ask-docs-projects/project/staged.zip"))

    def test_guest_cannot_list_or_remove_versions(self):
        guest = Actor("guest", member=False)
        with patch("askmydocs.projects.requests.request") as request:
            with self.assertRaises(PermissionError):
                self.store.versions(guest, "test-project")
            with self.assertRaises(PermissionError):
                self.store.remove_version(guest, "test-project", 1)
        request.assert_not_called()

    def test_open_version_fetches_only_an_active_snapshot_of_the_owned_project(self):
        from askmydocs.projects import Project

        project = Project("test-project", "Notes", "2027-01-15", 3, "project/current.zip")
        historical = Mock()
        historical.json.return_value = [{
            "version": 1, "published_at": "2026-12-17", "size_bytes": 4,
            "object_path": "project/first.zip",
        }]
        with patch.object(self.store, "get", return_value=project) as get, patch.object(
            self.store, "_request", return_value=historical
        ) as request, patch.object(self.store, "_download", return_value=b"data") as download:
            self.assertEqual(self.store.open(self.actor, project.id, version=1), (project, b"data"))
        get.assert_called_once_with(self.actor, project.id)
        self.assertEqual(request.call_args.kwargs["params"]["project_id"], "eq.test-project")
        self.assertEqual(request.call_args.kwargs["params"]["retire_at"], "gt.now")
        self.assertEqual(request.call_args.kwargs["params"]["version"], "eq.1")
        download.assert_called_once_with("project/first.zip")
