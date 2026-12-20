import unittest

from fastapi.testclient import TestClient

from askmydocs.auth import Actor
from askmydocs.projects import Project, ProjectVersion
from askmydocs.service.api import create_app
from askmydocs.service.conversations import resolve
from askmydocs.service.rag import Indexes, passages
from askmydocs.service.snapshots import Catalog, archive_documents, file_id, version_id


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
        self.data = {}
        self.notes = {}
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

    def take_rate(self, limits):
        return 0


class WorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.store = CopiedStore()
        self.indexes = Indexes(model=FixtureModel)
        self.prompts = []
        self.edit_prompts = []
        self.app = create_app(catalog=Catalog(self.store), origin=ORIGIN, oidc=False, serve_ui=False,
                              indexes=self.indexes, generate=lambda: self.answer, generate_edit=lambda: self.propose)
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

    def propose(self, prompt):
        import json
        self.edit_prompts.append(prompt)
        data = json.loads(prompt.split("Editor input:\n", 1)[1])
        return json.dumps({"replacement": data["contents"].replace("45 days", "60 days")})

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

    def test_review_conflict_and_saving_historical_draft(self):
        body = {"base_version_id": version_id("one", 1), "expected_revision": 2,
                "file_id": file_id("policies/returns.md"), "replacement": V1.replace("30", "60") + EXCEPTION,
                "note": "Restore the exception with a longer window"}
        review = self.client.post("/api/projects/one/draft/review", json=body)
        self.assertEqual(review.status_code, 200, review.text)
        self.assertEqual(review.json()["superseded"], ["policies/returns.md"])
        self.assertEqual(review.json()["next_number"], 3)
        saved = self.client.post("/api/projects/one/draft/save", json=body)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(saved.json()["version"]["label"], "v3")
        self.assertEqual(saved.json()["index"], "ready")
        same_draft = self.client.post("/api/projects/one/draft/save", json=body)
        self.assertEqual(same_draft.status_code, 409)
        for version, days in ((1, 30), (2, 45), (3, 60)):
            result = self.ask(f"@v{version} tell me about returns")["turn"]
            self.assertIn(f"{days} days", result["evidence"][0]["text"])
        files = self.client.get(f'/api/projects/one/versions/{version_id("one", 3)}/files').json()
        self.assertEqual({f["path"] for f in files}, {"policies/returns.md", "shipping.txt"})
        self.assertEqual(self.client.get("/api/projects/one").json()["versions"][0]["note"], body["note"])
        self.client.post("/api/session/guest")
        self.assertEqual(self.client.post("/api/projects/one/draft/save", json=body).status_code, 403)

    def test_edit_intent_and_ai_proposal_do_not_publish(self):
        question = "@v1 Edit this document to clarify the return window"
        turn = self.ask(question)
        self.assertEqual(turn["kind"], "edit")
        self.assertEqual(turn["reference_ids"], [version_id("one", 1)])
        self.assertFalse(self.prompts)
        exploratory = self.ask("@v2 How would you edit this?")
        self.assertEqual(exploratory["kind"], "answer")
        body = {"base_version_id": version_id("one", 2), "expected_revision": 2,
                "file_id": file_id("policies/returns.md"), "replacement": V2,
                "instruction": "Extend the return window to 60 days.", "selection": "45 days",
                "reference_ids": [version_id("one", 1)]}
        proposal = self.client.post("/api/projects/one/draft/proposal", json=body)
        self.assertEqual(proposal.status_code, 200, proposal.text)
        self.assertIn("60 days", proposal.json()["replacement"])
        self.assertIn("reference_passages", self.edit_prompts[0])
        self.assertIn("30 days", self.edit_prompts[0])
        self.assertEqual(self.store.get(Actor("owner", True), "one").revision, 2)
        body["replacement"] = proposal.json()["replacement"]
        saved = self.client.post("/api/projects/one/draft/save", json=body)
        self.assertEqual(saved.status_code, 201, saved.text)

    def test_index_failure_after_save_does_not_create_duplicate_version(self):
        model = self.indexes.model
        self.indexes.model = lambda: (_ for _ in ()).throw(RuntimeError("model unavailable"))
        body = {"base_version_id": version_id("one", 2), "expected_revision": 2,
                "file_id": file_id("policies/returns.md"), "replacement": V2.replace("45", "50")}
        saved = self.client.post("/api/projects/one/draft/save", json=body)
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
