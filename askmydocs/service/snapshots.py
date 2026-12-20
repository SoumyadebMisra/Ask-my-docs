"""Translate the saved ZIP catalog into versioned documents for the workspace."""

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from uuid import uuid4

from requests import HTTPError

from askmydocs.auth import Actor, require_member
from askmydocs.projects import MAX_SNAPSHOT_BYTES, Project, ProjectStore
from askmydocs.uploads import upload_budget, zipped_documents
from askmydocs.workspace import Workspace


class Unavailable(ValueError):
    def __init__(self, message: str, snapshot_id: str | None = None):
        super().__init__(message)
        self.snapshot_id = snapshot_id


@dataclass(frozen=True)
class Version:
    id: str
    number: int
    published_at: str
    note: str | None = None

    @property
    def label(self):
        return f"v{self.number}"


def version_id(project_id: str, number: int) -> str:
    # The existing catalog never reuses a revision number within a project.
    return f"{project_id}:v{number}"


def file_id(path: str) -> str:
    return sha256(path.encode()).hexdigest()[:24]


def version_summary(version: Version) -> dict:
    return {**vars(version), "label": version.label}


def project_summary(project: Project) -> dict:
    return {"id": project.id, "name": project.name, "expires_at": project.expires_at,
            "revision": project.revision}


def archive_documents(documents: dict[str, str], *, member=True) -> bytes:
    workspace = Workspace(
        ((path, text.encode("utf-8")) for path, text in documents.items()),
        max_bytes=upload_budget(member=member), allow_empty=True,
    )
    try:
        return workspace.archive()
    finally:
        workspace.close()


def read_archive(data: bytes, *, member=True) -> dict[str, str]:
    budget = upload_budget(member=member)
    workspace = Workspace(
        zipped_documents(data, max_archive_bytes=MAX_SNAPSHOT_BYTES, max_bytes=budget),
        max_bytes=budget, allow_empty=True,
    )
    try:
        return {path: workspace.file(path).read_bytes().decode("utf-8") for path in workspace.files()}
    finally:
        workspace.close()


def checked_import(data: bytes, *, member: bool) -> bytes:
    budget = upload_budget(member=member)
    workspace = Workspace(
        zipped_documents(data, max_archive_bytes=budget, max_bytes=budget), max_bytes=budget,
    )
    try:
        return workspace.archive()
    finally:
        workspace.close()


@dataclass(frozen=True)
class TemporaryProject:
    project: Project
    data: bytes
    created_at: str


class Catalog:
    def __init__(self, store: ProjectStore | None = None):
        self.store = store

    @property
    def version_notes(self) -> bool:
        return self.store is not None and self.store.version_notes

    def projects(self, actor: Actor, temporary: TemporaryProject | None) -> list[Project]:
        if actor.member:
            return self.store.list_owned(actor) if self.store else []
        return [temporary.project] if temporary else []

    def versions(self, actor: Actor, project_id: str, temporary: TemporaryProject | None):
        if actor.member and self.store is not None:
            try:
                project = self.store.get(actor, project_id)
                rows = self.store.versions(actor, project_id)
            except ValueError as error:
                raise Unavailable(str(error)) from error
            versions = [
                Version(version_id(project.id, row.version), row.version, row.published_at, row.note)
                for row in rows
            ]
            return project, versions
        if not actor.member and temporary is not None and temporary.project.id == project_id:
            return temporary.project, [Version(version_id(project_id, 1), 1, temporary.created_at)]
        raise Unavailable("This project is unavailable or has expired.")

    def load(self, actor: Actor, project: Project, version: Version, temporary: TemporaryProject | None):
        if version.id != version_id(project.id, version.number):
            raise Unavailable("This version does not belong to the project.")
        if actor.member and self.store is not None:
            try:
                _, data = self.store.open(actor, project.id, version=version.number)
            except ValueError as error:
                raise Unavailable(str(error), version.id) from error
            except HTTPError as error:
                if error.response is not None and error.response.status_code in (404, 410):
                    raise Unavailable("The saved snapshot file is unavailable.", version.id) from error
                raise
            return read_archive(data)
        if not actor.member and temporary is not None and project.id == temporary.project.id:
            return read_archive(temporary.data, member=False)
        raise Unavailable("This project is unavailable or has expired.")

    def create(self, actor: Actor, name: str, upload: bytes):
        data = checked_import(upload, member=actor.member)
        if actor.member:
            if self.store is None:
                raise ValueError("Saved project storage is not configured.")
            return self.store.create(actor, name, data), None
        project = Project(uuid4().hex, name, "", 1, "")
        return project, TemporaryProject(project, data, datetime.now(timezone.utc).isoformat())

    def save(self, actor: Actor, project: Project, documents: dict[str, str], note: str):
        require_member(actor)
        if self.store is None:
            raise ValueError("Saved project storage is not configured.")
        return self.store.save(actor, project.id, project.revision, archive_documents(documents), note=note)
