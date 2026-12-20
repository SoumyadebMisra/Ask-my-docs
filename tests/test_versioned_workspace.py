from copy import deepcopy
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from askmydocs.auth import Actor
from askmydocs.projects import ChatLimit, Project, ProjectVersion
from askmydocs.service.api import create_app
from askmydocs.service.conversations import resolve
from askmydocs.service.rag import Indexes, passages
from askmydocs.service.snapshots import Catalog, archive_documents, version_id


V1 = "# Returns\nInternational orders can be returned within 30 days.\n"
EXCEPTION = "An exception applies to overseas clearance orders.\n"
V2 = "# Returns\nInternational orders can be returned within 45 days.\n"
ORIGIN = "http://testserver"


class FixtureModel:
    def encode(self, texts):
        return [[1.0, float("return" in text.lower()), float("shipping" in text.lower())] for text in texts]


class CopiedStore:
    """Disposable copies of two versions, with the existing store's owner and revision interface."""

    def __init__(self):
        self.version_notes = False
        self.data = {}
        self.notes = {}
        self.chats = {}
        self.add("one", {"policies/returns.md": V1 + EXCEPTION, "shipping.txt": "Delivery takes seven days.\n"})
        self.add("one", {"policies/returns.md": V2, "shipping.txt": "Delivery takes seven days.\n"})
        self.add("two", {"other.md": "# Separate project\n"})

    def add(self, project_id, documents, note=None):
        versions = self.data.setdefault(project_id, {})
        versions[max(versions, default=0) + 1] = archive_documents(documents)
        self.notes[project_id, max(versions)] = note

    def list_owned(self, actor):
        return [self.get(actor, key) for key in self.data if actor == Actor("owner", True)]

    def get(self, actor, project_id):
        if actor != Actor("owner", True) or project_id not in self.data:
            raise ValueError("Project unavailable.")
        return Project(project_id, f"Project {project_id}", "2099-12-31T00:00:00Z",
                       max(self.data[project_id]), "private")

    def versions(self, actor, project_id):
        self.get(actor, project_id)
        return [ProjectVersion(number, "2026-12-19T12:00:00Z", len(data), "private", self.notes.get((project_id, number)))
                for number, data in sorted(self.data[project_id].items(), reverse=True)]

    def save(self, actor, project_id, revision, data, *, note=""):
        self.get(actor, project_id)
        if revision != self.get(actor, project_id).revision:
            from askmydocs.projects import ProjectConflict
            raise ProjectConflict("The project changed.")
        self.data[project_id][revision + 1] = data
        self.notes[project_id, revision + 1] = note
        return self.get(actor, project_id)

    def open(self, actor, project_id, *, version):
        project = self.get(actor, project_id)
        if version not in self.data[project_id]:
            raise ValueError("Version expired.")
        return project, self.data[project_id][version]

    def list_chats(self, project_id):
        return [{"id": row["id"], "title": row["title"], "named": row["state"].get("named")}
                for row in reversed(self.chats.get(project_id, {}).values())]

    def create_chat(self, actor, project_id, *, initial):
        self.get(actor, project_id)
        chats = self.chats.setdefault(project_id, {})
        if initial and chats:
            first = next(iter(chats.values()))
            return {"id": first["id"], "title": first["title"]}
        if len(chats) >= 10:
            raise ChatLimit()
        identifier = str(uuid4())
        summary = {"id": identifier, "title": "New chat"}
        chats[identifier] = {**summary, "revision": 0, "state": {}}
        return summary

    def get_chat(self, project_id, chat_id):
        return deepcopy(self.chats.get(project_id, {}).get(chat_id))

    def save_chat(self, project_id, chat_id, revision, title, state):
        row = self.chats[project_id][chat_id]
        if row["revision"] != revision:
            return False
        row.update(title=title, state=deepcopy(state), revision=revision + 1)
        return True

    def delete_chat(self, project_id, chat_id):
        return self.chats.get(project_id, {}).pop(chat_id, None) is not None

    def take_rate(self, limits):
        return 0


class WorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.store = CopiedStore()
        self.indexes = Indexes(model=FixtureModel)
        self.prompts = []
        self.app = create_app(catalog=Catalog(self.store), origin=ORIGIN, oidc=False, serve_ui=False,
                              indexes=self.indexes, generate=lambda: self.answer)
        # This endpoint only exists on the disposable test application.
        from fastapi import Request, Response
        from askmydocs.service.identity import Session
        from time import time

        @self.app.get("/fixture/{owner}")
        def establish(owner: str, request: Request, response: Response):
            sessions = self.app.state.workspace_sessions
            sessions.items[owner] = Session(Actor(owner, True), time() + 600)
            response.set_cookie(sessions.cookie, owner)

        self.client = TestClient(self.app, headers={"Origin": ORIGIN})
        self.addCleanup(self.client.close)
        self.client.get("/fixture/owner")
        self.path = "/api/projects/one/conversation"

    def answer(self, prompt):
        self.prompts.append(prompt)
        if "FREE PARKING" in prompt:
            return "Unsupported statement without citations."
        return "Answer grounded in the retrieved policy. [1]"

    def ask(self, question, path=None):
        response = self.client.post((path or self.path) + "/query", json={"question": question})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def pick(self, pending, *numbers):
        return self.client.post(self.path + "/pending/" + pending["pending_id"],
                                json={"version_ids": [version_id("one", n) for n in numbers]})

    def test_followups_overrides_and_exact_citation(self):
        awaiting = self.ask("What are the return policies?")
        self.assertEqual(awaiting["kind"], "selection")
        self.assertEqual(awaiting["selected"], [version_id("one", 2)])
        self.assertFalse(self.prompts)
        first = self.pick(awaiting, 2)
        self.assertEqual(first.status_code, 200, first.text)
        second = self.pick(awaiting, 2)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(len(self.prompts), 1)
        for question in ["Does that apply to overseas orders?", "And for international customers?"]:
            turn = self.ask(question)["turn"]
            self.assertEqual([v["label"] for v in turn["versions"]], ["v2"])
        for question in ["@v1 tell me about return policies", "What is the return policy in version 1?"]:
            result = self.ask(question)
            self.assertEqual(result["default"], [version_id("one", 2)])
            turn = result["turn"]
            self.assertEqual([v["label"] for v in turn["versions"]], ["v1"])
            self.assertIn("30 days", self.prompts[-1])
            self.assertNotIn("45 days", self.prompts[-1])
            cite = turn["citations"][0]
            response = self.client.get(f'/api/projects/one/versions/{cite["version_id"]}/files/{cite["file_id"]}')
            self.assertIn("30 days", response.json()["text"])
            self.assertEqual(cite["start_line"], 1)
        self.assertEqual(self.ask("What changed?", "/api/projects/two/conversation")["kind"], "selection")

    def test_saved_chats_keep_turns_and_scope_across_sessions(self):
        path = "/api/projects/one/chats"
        self.assertEqual(self.client.get(path).json(), [])
        first = self.client.post(path, json={"initial": True}).json()
        self.assertEqual(self.client.post(path, json={"initial": True}).json(), first)

        def query(chat, question):
            return self.client.post(self.path + "/query", params={"chat_id": chat["id"]},
                                    json={"question": question})

        self.assertEqual(query(first, "@v1 What is the return window?").status_code, 200)
        second = self.client.post(path, json={}).json()
        pending = query(second, "What is the shipping policy?").json()
        self.assertEqual(pending["kind"], "selection")

        self.client.get("/fixture/owner")
        saved = self.client.get(self.path, params={"chat_id": first["id"]}).json()
        self.assertEqual(saved["title"], "What is the return window?")
        self.assertEqual(saved["default"], [version_id("one", 1)])
        self.assertEqual(len(saved["turns"]), 1)
        reopened = self.client.get(self.path, params={"chat_id": second["id"]}).json()
        self.assertEqual(reopened["turns"], [])
        self.assertEqual(reopened["default"], [])
        self.assertEqual(reopened["pending"]["pending_id"], pending["pending_id"])
        self.assertEqual(self.client.get("/api/projects/two/conversation",
                                        params={"chat_id": first["id"]}).status_code, 404)
        self.client.get("/fixture/other")
        self.assertEqual(self.client.get(path).status_code, 404)

    def test_eleven_chat_rejection_preserves_the_ten_saved_chats(self):
        path = "/api/projects/one/chats"
        for _ in range(10):
            self.assertEqual(self.client.post(path, json={}).status_code, 201)
        originals = self.client.get(path).json()
        rejected = self.client.post(path, json={})
        self.assertEqual(rejected.status_code, 409)
        self.assertIn("already has 10 chats", rejected.json()["detail"])
        self.assertEqual(self.client.get(path).json(), originals)
        self.assertEqual(self.client.post("/api/projects/two/chats", json={}).status_code, 201)

    def test_rename_preserves_history_and_delete_frees_a_slot_for_the_owner(self):
        path = "/api/projects/one/chats"
        for _ in range(10):
            created = self.client.post(path, json={}).json()
        chat_id = created["id"]
        detail = path + "/" + chat_id
        rename = self.client.patch(detail, json={"title": "  New chat  "})
        self.assertEqual(rename.json(), {"id": chat_id, "title": "New chat", "named": True})
        query = self.client.post(self.path + "/query", params={"chat_id": chat_id},
                                 json={"question": "@v1 What is the return window?"})
        self.assertEqual(query.json()["chat_title"], "New chat")
        renamed = self.client.patch(detail, json={"title": "Returns notes"})
        self.assertEqual(renamed.status_code, 200, renamed.text)
        self.assertEqual(self.client.patch(detail, json={"title": " "}).status_code, 400)
        self.client.get("/fixture/owner")
        chat = self.client.get(self.path, params={"chat_id": chat_id}).json()
        self.assertEqual(chat["title"], "Returns notes")
        self.assertEqual(len(chat["turns"]), 1)
        self.assertEqual(chat["default"], [version_id("one", 1)])
        self.assertEqual(self.client.delete("/api/projects/two/chats/" + chat_id).status_code, 404)
        self.client.get("/fixture/other")
        self.assertEqual(self.client.patch(detail, json={"title": "Other"}).status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.client.get("/fixture/owner")
        self.assertEqual(self.client.delete(detail).status_code, 200)
        self.assertEqual(self.client.get(self.path, params={"chat_id": chat_id}).status_code, 404)
        self.assertEqual(len(self.client.get(path).json()), 9)
        self.assertEqual(self.client.post(path, json={}).status_code, 201)

    def test_guest_chats_use_the_same_limit_and_stay_in_the_session(self):
        self.client.post("/api/session/guest")
        uploaded = self.client.post("/api/projects", params={"name": "Guest"},
                                    content=archive_documents({"readme.md": "Guest docs."})).json()
        path = f'/api/projects/{uploaded["id"]}/chats'
        for _ in range(10):
            self.assertEqual(self.client.post(path, json={}).status_code, 201)
        self.assertEqual(self.client.post(path, json={}).status_code, 409)
        chats = self.client.get(path).json()
        self.assertEqual(len(chats), 10)
        detail = path + "/" + chats[0]["id"]
        self.assertEqual(self.client.patch(detail, json={"title": "Guest notes"}).json()["title"], "Guest notes")
        self.assertEqual(self.client.delete(detail).status_code, 200)
        self.assertEqual(self.client.post(path, json={}).status_code, 201)
        self.client.post("/api/session/logout")
        self.assertEqual(self.client.get(path).status_code, 401)

    def test_missing_retired_and_permissions(self):
        missing = self.ask("@v1 @v9 what changed?")
        self.assertEqual(missing["question"], "@v1 @v9 what changed?")
        self.assertEqual(missing["selected"], [version_id("one", 1)])
        invalid = self.pick(missing, 1)
        self.assertEqual(invalid.json()["kind"], "selection")
        self.assertEqual(invalid.json()["minimum"], 2)
        self.assertFalse(self.prompts)
        valid = self.pick(missing, 1, 2)
        self.assertEqual(valid.status_code, 200, valid.text)
        self.assertEqual(len(valid.json()["turn"]["versions"]), 2)
        self.store.data["one"].pop(1)
        retry = self.ask("What is the policy?")
        self.assertEqual(retry["kind"], "selection")
        self.assertEqual(retry["selected"], [version_id("one", 2)])
        self.assertEqual(self.client.get(f'/api/projects/one/versions/{version_id("one", 1)}/files').status_code, 404)
        self.client.get("/fixture/other")
        self.assertEqual(self.client.post(self.path + "/query", json={"question": "@v2 returns"}).status_code, 404)

    def test_comparison_finds_deadline_and_removed_exception(self):
        turn = self.ask("Compare version 1 and version 2")["turn"]
        pair = turn["comparison"][0]
        self.assertEqual((pair["before"], pair["after"]), ("v1", "v2"))
        self.assertEqual([file["path"] for file in pair["files"]], ["policies/returns.md"])
        hunk = pair["files"][0]["hunks"][0]
        self.assertIn("30 days", hunk["before"])
        self.assertIn("clearance orders", hunk["before"])
        self.assertIn("45 days", hunk["after"])
        self.assertNotIn("clearance orders", hunk["after"])
        self.assertEqual(hunk["earlier"]["version_label"], "v1")
        self.assertEqual(hunk["later"]["version_label"], "v2")
        self.assertEqual({hit["version_label"] for hit in turn["evidence"]}, {"v1", "v2"})

    def test_file_updates_publish_immutable_versions_and_index_unchanged_files(self):
        path = "/api/projects/one/files/update"
        self.assertFalse(self.client.get("/api/session").json()["version_notes_enabled"])
        replace = {"operation": "replace", "expected_revision": 2, "path": "policies/returns.md",
                   "text": V2.replace("45", "60"), "note": "Notes are disabled"}
        saved = self.client.post(path, json=replace)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(saved.json()["version"]["label"], "v3")
        self.assertIsNone(saved.json()["version"]["note"])
        self.assertEqual(saved.json()["index"], "ready")
        self.assertEqual(self.client.post(path, json=replace).status_code, 409)

        self.store.version_notes = True
        self.assertTrue(self.client.get("/api/session").json()["version_notes_enabled"])
        added = self.client.post(path, json={"operation": "add", "expected_revision": 3,
                                 "path": "policies/exceptions.txt", "text": "No exceptions.",
                                 "note": "Added exceptions policy"})
        self.assertEqual(added.status_code, 201, added.text)
        self.assertEqual(added.json()["version"]["note"], "Added exceptions policy")
        removed = self.client.post(path, json={"operation": "remove", "expected_revision": 4,
                                   "path": "policies/exceptions.txt"})
        self.assertEqual(removed.status_code, 201, removed.text)

        for version, days in ((1, 30), (2, 45), (3, 60)):
            result = self.ask(f"@v{version} tell me about returns")["turn"]
            self.assertIn(f"{days} days", result["evidence"][0]["text"])
            self.assertIn("shipping.txt", {hit["path"] for hit in result["evidence"]})
        for number, added_file in ((4, True), (5, False)):
            files = self.client.get(f'/api/projects/one/versions/{version_id("one", number)}/files').json()
            self.assertEqual("policies/exceptions.txt" in {file["path"] for file in files}, added_file)
        self.assertEqual(self.client.get("/api/projects/one").json()["versions"][1]["note"],
                         "Added exceptions policy")

    def test_file_updates_reject_invalid_paths_and_guests(self):
        path = "/api/projects/one/files/update"
        for name in ("../unsafe.md", "policies/returns.md", "policies.txt/file.pdf", "shipping.txt/nested.md"):
            with self.subTest(name=name):
                result = self.client.post(path, json={"operation": "add", "expected_revision": 2,
                                          "path": name, "text": "Text"})
                self.assertEqual(result.status_code, 400, result.text)
        empty = self.client.post("/api/projects/two/files/update", json={"operation": "remove",
                                 "expected_revision": 1, "path": "other.md"})
        self.assertEqual(empty.status_code, 201, empty.text)
        self.assertEqual(empty.json()["index"], "ready")
        files = self.client.get(f'/api/projects/two/versions/{version_id("two", 2)}/files')
        self.assertEqual(files.json(), [])
        original = self.client.get(f'/api/projects/two/versions/{version_id("two", 1)}/files')
        self.assertEqual([file["path"] for file in original.json()], ["other.md"])
        self.assertEqual(self.store.get(Actor("owner", True), "one").revision, 2)
        self.client.post("/api/session/guest")
        guest = self.client.post(path, json={"operation": "remove", "expected_revision": 2, "path": "shipping.txt"})
        self.assertEqual(guest.status_code, 403)

    def test_index_failure_after_save_does_not_create_duplicate_version(self):
        model = self.indexes.model
        self.indexes.model = lambda: (_ for _ in ()).throw(RuntimeError("model unavailable"))
        body = {"operation": "replace", "expected_revision": 2, "path": "policies/returns.md",
                "text": V2.replace("45", "50")}
        saved = self.client.post("/api/projects/one/files/update", json=body)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(saved.json()["index"], "failed")
        self.indexes.model = model
        retry = self.client.post(f'/api/projects/one/versions/{version_id("one", 3)}/index')
        self.assertEqual(retry.json(), {"status": "ready"})
        self.assertEqual(self.store.get(Actor("owner", True), "one").revision, 3)

    def test_insufficient_evidence_and_index_retry(self):
        result = self.ask("@v2 FREE PARKING")["turn"]
        self.assertEqual(result["citations"], [])
        self.assertIn("couldn't find", result["answer"])
        model = self.indexes.model
        self.indexes.model = lambda: (_ for _ in ()).throw(RuntimeError("model unavailable"))
        failed = self.client.post(self.path + "/query", json={"question": "@v1 returns"})
        self.assertEqual(failed.status_code, 503)
        self.assertEqual(failed.json()["version_id"], version_id("one", 1))
        self.indexes.model = model
        index = f'/api/projects/one/versions/{version_id("one", 1)}/index'
        self.assertEqual(self.client.post(index).json(), {"status": "ready"})
        self.assertEqual(self.store.get(Actor("owner", True), "one").revision, 2)

    def test_line_ranges_and_reference_syntax(self):
        self.assertEqual(passages({"a.md": "One\r\n\r\nThird"})[0]["end_line"], 3)
        _, versions = Catalog(self.store).versions(Actor("owner", True), "one", None)
        self.assertEqual(resolve("Compare version 1 and version 2", versions).ids,
                         (version_id("one", 1), version_id("one", 2)))
        self.assertEqual(resolve("Compare versions 1 and 2", versions).minimum, 2)
