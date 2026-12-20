"""Review a draft against the latest snapshot, then publish one immutable version."""

from datetime import datetime, timezone

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from askmydocs.auth import require_member
from askmydocs.editing import editor_prompt, replacement_from_response
from askmydocs.limits import consume
from askmydocs.projects import ProjectConflict
from askmydocs.service.comparison import file_changes
from askmydocs.service.query_api import selected_version
from askmydocs.service.rag import IndexUnavailable, generator, passages
from askmydocs.service.snapshots import Unavailable, Version, file_id, version_id, version_summary
from askmydocs.uploads import check_upload_size, upload_budget


class Draft(BaseModel):
    base_version_id: str = Field(min_length=1, max_length=120)
    expected_revision: int = Field(ge=1)
    file_id: str = Field(min_length=24, max_length=24)
    replacement: str = Field(max_length=2 * 1024 * 1024)
    note: str = Field(default="", max_length=240)


def prepare(catalog, session, project_id, draft: Draft):
    require_member(session.actor)
    project, versions = catalog.versions(session.actor, project_id, session.temporary)
    if project.revision != draft.expected_revision:
        raise ProjectConflict("Another save changed this project. Your draft is intact. Review it against the new latest version.")
    base = selected_version(versions, draft.base_version_id)
    latest = selected_version(versions, version_id(project.id, project.revision))
    documents = catalog.load(session.actor, project, base, session.temporary)
    path = next((path for path in documents if file_id(path) == draft.file_id), None)
    if path is None:
        raise Unavailable("This file is unavailable in the draft's base version.")
    current = documents if base.id == latest.id else catalog.load(session.actor, project, latest, session.temporary)
    updated = {**documents, path: draft.replacement}
    check_upload_size(sum(len(text.encode("utf-8")) for text in updated.values()), upload_budget(member=True))
    return project, base, latest, documents, current, updated


class Proposal(Draft):
    instruction: str = Field(min_length=1, max_length=2_000)
    selection: str = Field(default="", max_length=24_000)
    reference_ids: list[str] = Field(default_factory=list, max_length=10)


def register_edit_routes(app, sessions, catalog, indexes, *, generate_edit=None):
    if generate_edit is None:
        generate_edit = lambda: generator(editing=True)

    @app.post("/api/projects/{project_id}/draft/proposal")
    def proposal(request: Request, project_id: str, draft: Proposal):
        session = sessions.get(request)
        project, _, _, documents, _, updated = prepare(catalog, session, project_id, draft)
        path = next(path for path in documents if file_id(path) == draft.file_id)
        if not draft.instruction.strip():
            raise ValueError("Describe the change you want to make.")
        if len(draft.replacement.encode("utf-8")) > 24_000:
            raise ValueError("Use manual editing for drafts larger than 24 KB.")
        if draft.selection and draft.selection not in draft.replacement:
            raise ValueError("Select text from your current draft.")
        generate = generate_edit()
        if generate is None:
            raise HTTPException(503, "AI editing is unavailable. You can still edit the draft manually.")
        _, available = catalog.versions(session.actor, project_id, session.temporary)
        versions = [selected_version(available, identifier) for identifier in dict.fromkeys(draft.reference_ids)]
        consume(session.actor, "draft", catalog.store)
        references = []
        for version in versions:
            reference = catalog.load(session.actor, project, version, session.temporary)
            hits = indexes.retrieve(version, reference, f"{path} {draft.instruction}")
            references.extend({"version": hit["version_label"], "file": hit["path"], "passage": hit["text"]}
                              for hit in hits[:2])
        prompt = editor_prompt(path, draft.replacement, draft.instruction,
                               selection=draft.selection, references=references)
        try:
            generated = generate(prompt)
        except Exception:
            raise HTTPException(503, "The editing model is unavailable. Try again or edit manually.") from None
        replacement = replacement_from_response(generated)
        check_upload_size(sum(len(text.encode("utf-8")) for text in {**updated, path: replacement}.values()),
                          upload_budget(member=True))
        return {"replacement": replacement, "changes": file_changes({path: draft.replacement}, {path: replacement})}

    @app.post("/api/projects/{project_id}/draft/review")
    def review(request: Request, project_id: str, draft: Draft):
        session = sessions.get(request)
        project, base, latest, documents, current, updated = prepare(catalog, session, project_id, draft)
        changes = file_changes(current, updated)
        return {
            "base": version_summary(base), "latest": version_summary(latest), "next_number": project.revision + 1,
            "changes": changes, "superseded": [
                change["path"] for change in changes if documents.get(change["path"]) != current.get(change["path"])
            ],
        }

    @app.post("/api/projects/{project_id}/draft/save", status_code=201)
    def save(request: Request, project_id: str, draft: Draft):
        session = sessions.get(request)
        with session.lock:
            project, base, _, _, current, updated = prepare(catalog, session, project_id, draft)
            if updated == current:
                raise ValueError("There are no changes to save.")
            # Deterministic validation before publishing. Compute embeddings after storage succeeds.
            passages(updated)
            consume(session.actor, "index", catalog.store)
            note = draft.note.strip()
            saved = catalog.save(session.actor, project, updated, note)
            version = Version(version_id(project_id, saved.revision), saved.revision,
                              datetime.now(timezone.utc).isoformat(), note or None)
            try:
                indexes.build(version, updated)
                status = "ready"
            except IndexUnavailable:
                status = "failed"
            return {"version": version_summary(version), "base": version_summary(base), "index": status}
