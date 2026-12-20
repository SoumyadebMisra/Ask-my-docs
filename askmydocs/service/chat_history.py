"""Keep chat storage behind the same project ownership checks as retrieval."""

from fastapi import HTTPException

from askmydocs.projects import ChatLimit, ProjectConflict
from askmydocs.service.conversations import Conversation


def list_chats(session, project, store):
    if session.actor.member:
        return store.list_chats(project.id)
    return [chat.label() for chat in session.conversations.get(project.id, {}).values()][::-1]


def create_chat(session, project, store, *, initial=False):
    try:
        if session.actor.member:
            return store.create_chat(session.actor, project.id, initial=initial)
        chats = session.conversations.setdefault(project.id, {})
        if initial and chats:
            return next(iter(chats.values())).label()
        if len(chats) >= 10:
            raise ChatLimit()
        chat = Conversation()
        chats[chat.id] = chat
        return chat.label()
    except ChatLimit as error:
        raise HTTPException(409, str(error)) from error


def open_chat(session, project, store, chat_id):
    if chat_id is None:
        # Older clients used one project-wide conversation.
        chat_id = session.legacy_chat_ids.get(project.id) or create_chat(session, project, store, initial=True)["id"]
    if session.actor.member:
        row = store.get_chat(project.id, chat_id)
        if row is not None:
            return Conversation.from_row(row)
    else:
        chat = session.conversations.get(project.id, {}).get(chat_id)
        if chat is not None:
            return chat
    raise HTTPException(404, "This chat is unavailable for this project.")


def save_chat(session, project, store, chat):
    if session.actor.member and not store.save_chat(project.id, chat.id, chat.revision, chat.title, chat.state()):
        raise ProjectConflict("This chat changed in another tab. Reopen it before sending another question.")


def delete_chat(session, project, store, chat_id):
    if session.actor.member:
        deleted = store.delete_chat(project.id, chat_id)
    else:
        chats = session.conversations.get(project.id, {})
        deleted = chats.pop(chat_id, None) is not None
    if not deleted:
        raise HTTPException(404, "This chat is unavailable for this project.")
    if session.legacy_chat_ids.get(project.id) == chat_id:
        session.legacy_chat_ids.pop(project.id)
