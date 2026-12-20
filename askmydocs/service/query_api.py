"""Conversation routes. One project owns each conversation and pending question."""

from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from askmydocs.service.comparison import changed_evidence, compare_snapshots, model_diff
from askmydocs.limits import consume
from askmydocs.service.chat_history import create_chat, delete_chat, list_chats, open_chat, save_chat
from askmydocs.service.conversations import Pending, Scope, TAG, confirm, resolve
from askmydocs.service.rag import IndexUnavailable, Indexes, answer_question, generator
from askmydocs.service.snapshots import Unavailable, version_summary


def selected_version(versions, snapshot_id: str):
    version = next((item for item in versions if item.id == snapshot_id), None)
    if version is None:
        raise Unavailable("This saved version is unavailable or has expired.")
    return version


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=4_000)


class Selection(BaseModel):
    version_ids: list[str] = Field(min_length=1, max_length=10)


class ChatCreation(BaseModel):
    initial: bool = False


class ChatRename(BaseModel):
    title: str = Field(max_length=80)


def picker(conversation, versions, scope, *, message=None):
    suggested = scope.ids or tuple(v.id for v in versions[:1])
    return {
        "kind": "selection", "pending_id": conversation.pending.id, "chat_title": conversation.title,
        "question": conversation.pending.question, "minimum": scope.minimum,
        "selected": suggested, "reason": message or scope.reason,
        "versions": [version_summary(version) for version in versions],
    }


def register_query_routes(app, sessions, catalog, *, indexes=None, generate=None):
    indexes = indexes or Indexes()
    if generate is None:
        generate = lambda: generator()

    def current(session, project_id, chat_id):
        project, versions = catalog.versions(session.actor, project_id, session.temporary)
        conversation = open_chat(session, project, catalog.store, str(chat_id) if chat_id else None)
        return project, versions, conversation

    def run_query(session, project, versions, conversation, question, scope):
        consume(session.actor, "ask", catalog.store)
        selected = [selected_version(versions, identifier) for identifier in scope.ids]
        # Keep prior text as conversational context; always retrieve against this message's selection.
        clean = TAG.sub("", question).strip() or question
        search_text = clean
        if len(clean.split()) < 12 and conversation.turns:
            search_text += "\nEarlier topics: " + " ".join(turn["question"][:250] for turn in conversation.turns[-3:])
        evidence = []
        snapshots = []
        for version in selected:
            documents = catalog.load(session.actor, project, version, session.temporary)
            snapshots.append((version, documents))
            evidence.extend(indexes.retrieve(version, documents, search_text))
        comparison = compare_snapshots(snapshots, [item["path"] for item in evidence]) if scope.comparison else []
        diff_passages = changed_evidence(comparison)
        answer, citations, warning = answer_question(
            question, [*diff_passages, *evidence], conversation.turns, generate(), model_diff(comparison),
        )
        turn = {"id": uuid4().hex, "question": question, "answer": answer, "evidence": evidence,
                "citations": citations, "versions": [version_summary(version) for version in selected],
                "warning": warning, "comparison": comparison}
        conversation.record(turn, scope.ids)
        return {"kind": "answer", "turn": turn, "default": conversation.default}

    def attempt(session, project, versions, conversation, question, scope):
        try:
            return run_query(session, project, versions, conversation, question, scope)
        except Unavailable as error:
            _, refreshed = catalog.versions(session.actor, project.id, session.temporary)
            refreshed = [version for version in refreshed if version.id != error.snapshot_id]
            available = {version.id for version in refreshed}
            preserved = tuple(item for item in scope.ids if item in available)
            conversation.pending = conversation.pending or Pending(question)
            return picker(conversation, refreshed, Scope(preserved, scope.comparison),
                          message="A selected snapshot became unavailable. Choose the versions to use.")

    @app.get("/api/projects/{project_id}/chats")
    def chats(request: Request, project_id: str):
        session = sessions.get(request)
        with session.lock:
            project, _ = catalog.versions(session.actor, project_id, session.temporary)
            return list_chats(session, project, catalog.store)

    @app.post("/api/projects/{project_id}/chats", status_code=201)
    def new_chat(request: Request, project_id: str, payload: ChatCreation):
        session = sessions.get(request)
        with session.lock:
            project, _ = catalog.versions(session.actor, project_id, session.temporary)
            return create_chat(session, project, catalog.store, initial=payload.initial)

    @app.patch("/api/projects/{project_id}/chats/{chat_id}")
    def rename(request: Request, project_id: str, chat_id: UUID, payload: ChatRename):
        title = payload.title.strip()
        if not title or "\0" in title:
            raise ValueError("Enter a valid chat name.")
        session = sessions.get(request)
        with session.lock:
            project, _, conversation = current(session, project_id, chat_id)
            conversation.title = title
            conversation.named = True
            save_chat(session, project, catalog.store, conversation)
            return conversation.label()

    @app.delete("/api/projects/{project_id}/chats/{chat_id}")
    def delete(request: Request, project_id: str, chat_id: UUID):
        session = sessions.get(request)
        with session.lock:
            project, _ = catalog.versions(session.actor, project_id, session.temporary)
            delete_chat(session, project, catalog.store, str(chat_id))
            return {"deleted": True}

    @app.get("/api/projects/{project_id}/conversation")
    def get_conversation(request: Request, project_id: str, chat_id: UUID | None = None):
        session = sessions.get(request)
        with session.lock:
            _, versions, conversation = current(session, project_id, chat_id)
            pending = conversation.pending
            return {**conversation.summary(), "pending": (
                picker(conversation, versions, resolve(pending.question, versions, conversation.default))
                if pending else None
            )}

    @app.post("/api/projects/{project_id}/conversation/reset")
    def reset_conversation(request: Request, project_id: str):
        session = sessions.get(request)
        with session.lock:
            project, _ = catalog.versions(session.actor, project_id, session.temporary)
            chat = create_chat(session, project, catalog.store)
            session.legacy_chat_ids[project_id] = chat["id"]
            return {**chat, "default": [], "turns": []}

    @app.post("/api/projects/{project_id}/conversation/scope")
    def set_scope(request: Request, project_id: str, selection: Selection, chat_id: UUID | None = None):
        session = sessions.get(request)
        with session.lock:
            project, versions, conversation = current(session, project_id, chat_id)
            conversation.default = confirm(selection.version_ids, versions)
            save_chat(session, project, catalog.store, conversation)
            return {"default": conversation.default}

    @app.post("/api/projects/{project_id}/conversation/query")
    def query(request: Request, project_id: str, payload: Question, chat_id: UUID | None = None):
        question = payload.question.strip()
        if not question:
            raise ValueError("Enter a question first.")
        session = sessions.get(request)
        with session.lock:
            project, versions, conversation = current(session, project_id, chat_id)
            conversation.pending = None
            conversation.name_from(question)
            scope = resolve(question, versions, conversation.default)
            if scope.reason:
                conversation.pending = Pending(question)
                result = picker(conversation, versions, scope)
            else:
                result = attempt(session, project, versions, conversation, question, scope)
            save_chat(session, project, catalog.store, conversation)
            return {**result, "chat_title": conversation.title}

    @app.post("/api/projects/{project_id}/conversation/pending/{pending_id}")
    def confirm_query(request: Request, project_id: str, pending_id: str, selection: Selection, chat_id: UUID | None = None):
        session = sessions.get(request)
        with session.lock:
            project, versions, conversation = current(session, project_id, chat_id)
            if conversation.last_confirmation and conversation.last_confirmation[0] == pending_id:
                previous = conversation.last_confirmation[1]
                if {v["id"] for v in previous["turn"]["versions"]} <= {v.id for v in versions}:
                    return {**previous, "chat_title": conversation.title}
                conversation.pending = Pending(previous["turn"]["question"])
                scope = resolve(conversation.pending.question, versions, conversation.default)
                save_chat(session, project, catalog.store, conversation)
                return picker(conversation, versions, scope, message="A previously selected snapshot is unavailable.")
            pending = conversation.pending
            if pending is None or pending.id != pending_id:
                raise HTTPException(409, "That pending question was replaced. Send the question again.")
            scope = resolve(pending.question, versions, conversation.default)
            try:
                ids = confirm(selection.version_ids, versions, minimum=scope.minimum)
            except ValueError as error:
                allowed = {v.id for v in versions}
                valid = tuple(i for i in selection.version_ids if i in allowed)
                return picker(conversation, versions, Scope(valid, scope.comparison), message=str(error))
            result = attempt(session, project, versions, conversation, pending.question, Scope(ids, scope.comparison))
            if result["kind"] == "answer":
                conversation.last_confirmation = (pending_id, result)
            save_chat(session, project, catalog.store, conversation)
            return {**result, "chat_title": conversation.title}

    @app.get("/api/projects/{project_id}/versions/{snapshot_id}/index")
    def index_status(request: Request, project_id: str, snapshot_id: str):
        session = sessions.get(request)
        _, versions = catalog.versions(session.actor, project_id, session.temporary)
        version = selected_version(versions, snapshot_id)
        return {"status": indexes.status(version.id)}

    @app.post("/api/projects/{project_id}/versions/{snapshot_id}/index")
    def retry_index(request: Request, project_id: str, snapshot_id: str):
        session = sessions.get(request)
        project, versions = catalog.versions(session.actor, project_id, session.temporary)
        version = selected_version(versions, snapshot_id)
        consume(session.actor, "index", catalog.store)
        indexes.build(version, catalog.load(session.actor, project, version, session.temporary))
        return {"status": "ready"}

    return indexes
