import { useEffect, useRef, useState, type FormEvent } from "react";
import { Ellipsis, MessageSquare, Pencil, Plus, Trash2 } from "lucide-react";
import type { Chat } from "./api";

type ChatAction = { kind: "rename" | "delete"; chat: Chat; name: string };

function ChatMenu({ name, openAction }: { name: string; openAction: (kind: ChatAction["kind"]) => void }) {
  const [open, setOpen] = useState(false);
  const menu = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    function outside(event: PointerEvent) {
      if (!menu.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }

  return <div ref={menu} className="chat-menu" onKeyDown={event => {
    if (event.key === "Escape" && open) { event.stopPropagation(); close(); }
  }}>
    <button type="button" className="quiet chat-menu-trigger" ref={trigger} aria-label={`Actions for ${name}`}
      aria-expanded={open} onClick={() => setOpen(!open)}><Ellipsis size={17} aria-hidden="true" /></button>
    {open && <div className="chat-menu-popup">
      <button type="button" onClick={() => { close(); openAction("rename"); }}><Pencil size={15} aria-hidden="true" /> Rename chat</button>
      <button type="button" className="chat-delete" onClick={() => { close(); openAction("delete"); }}><Trash2 size={15} aria-hidden="true" /> Delete chat</button>
    </div>}
  </div>;
}

function ChatDialog({ action, close, rename, remove }: {
  action: ChatAction; close: () => void; rename: (id: string, title: string) => Promise<void>;
  remove: (id: string) => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const renaming = action.kind === "rename";
  useEffect(() => { dialog.current?.showModal(); }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const title = String(new FormData(event.currentTarget).get("title") ?? "").trim();
    if (renaming && !title) { setError("Enter a chat name."); return; }
    setBusy(true);
    setError("");
    try {
      if (renaming) await rename(action.chat.id, title);
      else await remove(action.chat.id);
      close();
    } catch (error) {
      setError(error instanceof Error ? error.message : "The chat could not be updated.");
    } finally {
      setBusy(false);
    }
  }

  return <dialog ref={dialog} aria-labelledby="chat-action-title" onCancel={event => {
    event.preventDefault();
    if (!busy) close();
  }}>
    <form onSubmit={submit}>
      <h2 id="chat-action-title">{renaming ? "Rename chat" : "Delete chat"}</h2>
      {renaming ? <label>Chat name<input name="title" defaultValue={action.name} autoFocus required maxLength={80} disabled={busy} /></label>
        : <p>Delete “{action.name}” and its messages? This frees a chat slot.</p>}
      {error && <p role="alert">{error}</p>}
      <div className="dialog-actions">
        <button type="button" autoFocus={!renaming} onClick={close} disabled={busy}>Cancel</button>
        <button type="submit" className={renaming ? "primary" : "chat-delete"} disabled={busy}>
          {busy ? (renaming ? "Saving…" : "Deleting…") : renaming ? "Save name" : "Delete chat"}
        </button>
      </div>
    </form>
  </dialog>;
}

export function ChatSidebar({ chats, selected, creating, error, create, select, rename, remove }: {
  chats: Chat[]; selected: string; creating: boolean; error: string; create: () => void; select: (id: string) => void;
  rename: (id: string, title: string) => Promise<void>; remove: (id: string) => Promise<void>;
}) {
  const [action, setAction] = useState<ChatAction>();
  const createButton = useRef<HTMLButtonElement>(null);
  return <section className="chat-sidebar" aria-label="Chats">
    <div className="panel-heading history-heading">
      <h2><MessageSquare size={16} /> Chats <span className="status">{chats.length}/10</span></h2>
      <button type="button" ref={createButton} className="quiet small" disabled={creating} onClick={create}><Plus size={15} /> New chat</button>
    </div>
    {error && <p className="sidebar-note query-error" role="alert">{error}</p>}
    <ul className="chat-list">{chats.map((chat, index) => {
      const name = !chat.named && chat.title === "New chat" ? `Chat ${chats.length - index}` : chat.title;
      const active = chat.id === selected;
      return <li key={chat.id} className="chat-row" data-current={active || undefined}>
        <button type="button" className="chat-select" aria-current={active || undefined} onClick={() => select(chat.id)}>
          <span>{name}</span>
        </button>
        <ChatMenu name={name} openAction={kind => setAction({ kind, chat, name })} />
      </li>;
    })}</ul>
    {action && <ChatDialog action={action} close={() => setAction(undefined)} rename={rename} remove={async id => {
      await remove(id);
      requestAnimationFrame(() => createButton.current?.focus());
    }} />}
  </section>;
}
