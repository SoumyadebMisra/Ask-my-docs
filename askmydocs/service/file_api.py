"""Publish a single file operation as a new snapshot of the latest version."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import Request
from pydantic import BaseModel, Field

from askmydocs.auth import require_member
from askmydocs.limits import consume
from askmydocs.projects import ProjectConflict
from askmydocs.service.query_api import selected_version
from askmydocs.service.rag import IndexUnavailable, passages
from askmydocs.service.snapshots import Version, version_id, version_summary
from askmydocs.uploads import MAX_BYTES, MAX_FILES, check_upload_size, document_path


class FileUpdate(BaseModel):
    operation: Literal["add", "replace", "remove"]
    expected_revision: int = Field(ge=1)
    path: str = Field(min_length=1, max_length=1024)
    text: str | None = Field(default=None, max_length=MAX_BYTES)
    note: str = Field(default="", max_length=240)


def updated_documents(documents: dict[str, str], update: FileUpdate) -> dict[str, str]:
    path = update.path
    if "\0" in path:
        raise ValueError("Use a valid file path.")
    relative = document_path(path)
    if relative is None or relative.as_posix() != path:
        raise ValueError("Use a relative path to a Markdown or text file.")
    exists = path in documents
    if update.operation == "add":
        if exists:
            raise ValueError("A file already exists at this path. Use Replace file instead.")
        if any(path.startswith(existing + "/") or existing.startswith(path + "/") for existing in documents):
            raise ValueError("A file and a folder cannot share the same path.")
    elif not exists:
        raise ValueError("This file is no longer in the latest version.")

    updated = documents.copy()
    if update.operation == "remove":
        del updated[path]
    else:
        if update.text is None:
            raise ValueError("Choose a Markdown or text file to upload.")
        text = update.text.removeprefix("\ufeff")
        if exists and documents[path] == text:
            raise ValueError("This file already has the same contents.")
        updated[path] = text

    if len(updated) > MAX_FILES:
        raise ValueError(f"Keep up to {MAX_FILES} text files per project.")
    try:
        total_bytes = sum(len(text.encode("utf-8")) for text in updated.values())
    except UnicodeEncodeError as error:
        raise ValueError("Save the file as UTF-8 text and try again.") from error
    check_upload_size(total_bytes, MAX_BYTES)
    return updated


def register_file_routes(app, sessions, catalog, indexes):
    @app.post("/api/projects/{project_id}/files/update", status_code=201)
    def update_file(request: Request, project_id: str, update: FileUpdate):
        session = sessions.get(request)
        require_member(session.actor)
        with session.lock:
            project, versions = catalog.versions(session.actor, project_id, session.temporary)
            if project.revision != update.expected_revision:
                raise ProjectConflict("A newer version was saved. Open the latest version and try again.")
            base = selected_version(versions, version_id(project.id, project.revision))
            documents = catalog.load(session.actor, project, base, session.temporary)
            updated = updated_documents(documents, update)
            # Validate passages before publishing. Index the complete snapshot after saving.
            passages(updated)
            consume(session.actor, "index", catalog.store)
            note = update.note.strip() if catalog.version_notes else ""
            saved = catalog.save(session.actor, project, updated, note)
            version = Version(version_id(project_id, saved.revision), saved.revision,
                              datetime.now(timezone.utc).isoformat(), note or None)
            try:
                indexes.build(version, updated)
                status = "ready"
            except IndexUnavailable:
                status = "failed"
            return {"version": version_summary(version), "base": version_summary(base), "index": status}
