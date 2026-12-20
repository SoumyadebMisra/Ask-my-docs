import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { ArrowUp, GitBranch, MessageSquare, Plus, SlidersHorizontal } from "lucide-react";
import { api, ApiError, post, projectPath, versionPath, type Change, type Citation, type Conversation, type EditHandoff, type Picker, type QueryResult, type Turn, type Version } from "./api";

type Selection = Pick<Picker, "versions" | "selected" | "minimum" | "reason"> & { pending_id?: string; question?: string };

function VersionPicker({ selection, close, confirm, busy, problem, retry }: {
  selection: Selection; close: () => void; confirm: (versions: string[]) => void; busy: boolean; problem?: Error; retry?: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [chosen, setChosen] = useState(selection.selected);
  useEffect(() => {
    dialog.current?.showModal();
    return () => dialog.current?.close();
  }, []);
  useEffect(() => setChosen(selection.selected), [selection]);
  return <dialog ref={dialog} onCancel={close} aria-labelledby="version-picker-title">
    <form onSubmit={event => { event.preventDefault(); confirm(chosen); }}>
      <h2 id="version-picker-title">Choose query versions</h2>
      <p>{selection.reason}</p>
      {selection.question && <blockquote>{selection.question}</blockquote>}
      {problem && <p className="query-error" role="alert">{problem.message} {retry && <button type="button" disabled={busy} onClick={retry}>Retry index</button>}</p>}
      <fieldset>
        <legend>Available versions</legend>
        {selection.versions.map(version => <label key={version.id} className="pick-option">
          <input type="checkbox" checked={chosen.includes(version.id)} onChange={event => {
            setChosen(event.target.checked ? [...chosen, version.id] : chosen.filter(id => id !== version.id));
          }} />
          <strong>{version.label}</strong><span>{new Date(version.published_at).toLocaleDateString()}{version.note && ` · ${version.note}`}</span>
        </label>)}
      </fieldset>
      <div className="dialog-actions"><button type="button" onClick={close}>Cancel</button><button className="primary" disabled={busy || chosen.length < selection.minimum}>{busy ? "Working…" : selection.pending_id ? "Run question" : "Use versions"}</button></div>
    </form>
  </dialog>;
}

export function CitationButton({ item, select }: { item: Citation; select: (item: Citation) => void }) {
  return <button className="citation" onClick={() => select(item)}>
    {item.number && <strong>[{item.number}]</strong>} {item.version_label} · {item.path} · L{item.start_line}{item.end_line !== item.start_line && `–${item.end_line}`}
  </button>;
}

export function Changes({ files, cite }: { files: Change[]; cite?: (item: Citation) => void }) {
  if (!files.length) return <p className="status">No file changes.</p>;
  return <ul className="changes">{files.map(file => <li key={file.path}>
    <details>
      <summary><span className={`change-kind ${file.kind}`}>{file.kind}</span>{file.path}</summary>
      {file.hunks.map((hunk, index) => <div key={index} className="diff-hunk">
        {hunk.before && <pre className="removed">{hunk.before}</pre>}
        {hunk.after && <pre className="added">{hunk.after}</pre>}
        {cite && hunk.earlier && <CitationButton item={hunk.earlier} select={cite} />}
        {cite && hunk.later && <CitationButton item={hunk.later} select={cite} />}
      </div>)}
      {file.truncated && <p className="status">Diff preview is shortened.</p>}
    </details>
  </li>)}</ul>;
}

function Answer({ turn, cite, persist }: { turn: Turn; cite: (item: Citation) => void; persist: (ids: string[]) => void }) {
  const citations = new Map(turn.citations.map(item => [item.number, item]));
  return <article className="turn">
    <p className="question">{turn.question}</p>
    <div className="answer">
      <div className="used-versions">{turn.versions.map(version => <span className="chip" key={version.id}>{version.label}</span>)}</div>
      <p>{turn.answer.split(/(\[\d+\])/).map((part, index) => {
        const match = part.match(/^\[(\d+)\]$/);
        const citation = match && citations.get(Number(match[1]));
        return citation ? <button key={index} className="inline-citation" aria-label={`Open citation ${citation.number} in ${citation.version_label}`} onClick={() => cite(citation)}>{part}</button> : <span key={index}>{part}</span>;
      })}</p>
      {turn.comparison?.map(pair => <section key={pair.before + pair.after} className="comparison">
        <h2>{pair.before} → {pair.after} · {pair.files.length} changed {pair.files.length === 1 ? "file" : "files"}</h2>
        <Changes files={pair.files} cite={cite} />
      </section>)}
      {turn.evidence.length > 0 && <details className="evidence"><summary>Retrieved evidence</summary>
        {turn.evidence.map(item => <div key={item.id}><CitationButton item={item} select={cite} /><p>{item.text}</p></div>)}
      </details>}
      <button className="quiet small" onClick={() => persist(turn.versions.map(v => v.id))}>Use these versions for follow-ups</button>
    </div>
  </article>;
}

export type QueryAction = { id: number; versions: Version[]; compare: boolean };

export function Query({ project, versions, cite, action, visible, edit }: {
  project: string; versions: Version[]; cite: (item: Citation) => void; action?: QueryAction; visible: boolean; edit: (handoff: EditHandoff) => void;
}) {
  const root = projectPath(project) + "/conversation";
  const [conversation, setConversation] = useState<Conversation>();
  const [selection, setSelection] = useState<Selection>();
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ApiError | Error>();
  const [caret, setCaret] = useState(0);
  const [option, setOption] = useState(0);
  const [suggesting, setSuggesting] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const handled = useRef<number>(0);

  useEffect(() => {
    let current = true;
    api<Conversation>(root).then(result => {
      if (current) { setConversation(result); setSelection(result.pending || undefined); }
    }).catch(error => { if (current) setProblem(error); });
    return () => { current = false; };
  }, [root]);

  useEffect(() => {
    if (visible && transcript.current) transcript.current.scrollTop = transcript.current.scrollHeight;
  }, [conversation?.turns.length, visible]);

  function accept(result: QueryResult) {
    if (result.kind === "selection") { setSelection(result); return; }
    if (result.kind === "edit") { edit(result); setQuestion(""); setSelection(undefined); return; }
    setConversation(current => current && { ...current, default: result.default, turns: [...current.turns.filter(t => t.id !== result.turn.id), result.turn] });
    setQuestion(""); setSelection(undefined);
  }

  async function request(action: () => Promise<void>) {
    setBusy(true); setProblem(undefined);
    try { await action(); } catch (error) { setProblem(error as Error); }
    finally { setBusy(false); }
  }

  async function send(text = question) {
    if (!text.trim() || busy || !conversation) return;
    setSuggesting(false);
    await request(async () => accept(await api<QueryResult>(root + "/query", post({ question: text }))));
  }

  async function setScope(ids: string[]) {
    const result = await api<{ default: string[] }>(root + "/scope", post({ version_ids: ids }));
    setConversation(current => current && { ...current, default: result.default });
    setSelection(undefined);
  }

  useEffect(() => {
    if (!visible || !conversation || !action || action.id === handled.current) return;
    handled.current = action.id;
    if (action.compare) {
      const comparison = action.versions.map(v => "@" + v.label).join(" ") + " What changed between these versions?";
      setQuestion(comparison);
      void send(comparison);
    } else {
      void request(() => setScope(action.versions.map(v => v.id)));
      input.current?.focus();
    }
    // A save confirmation is consumed once when this conversation is ready.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [action, conversation, visible]);

  function retryIndex() {
    if (!(problem instanceof ApiError) || !problem.versionId) return;
    const failed = problem.versionId;
    void request(async () => {
      await api(versionPath(project, failed) + "/index", post());
      if (selection?.pending_id) accept(await api<QueryResult>(root + "/pending/" + selection.pending_id, post({ version_ids: selection.selected })));
      else if (question.trim()) accept(await api<QueryResult>(root + "/query", post({ question })));
    });
  }

  function changePicker() {
    setSelection({ versions, minimum: 1, selected: conversation?.default.length ? conversation.default : versions.slice(0, 1).map(v => v.id), reason: "Use these versions for questions without an explicit reference." });
  }

  const tag = suggesting ? question.slice(0, caret).match(/(?:^|\s)(@v?\d*)$/i)?.[1] : undefined;
  const matches = tag ? versions.filter(v => ("@" + v.label).startsWith(tag.toLowerCase())) : [];
  const active = Math.min(option, matches.length - 1);
  function insert(version: Version) {
    if (!tag) return;
    const prefix = question.slice(0, caret - tag.length) + "@" + version.label + " ";
    setQuestion(prefix + question.slice(caret));
    setSuggesting(false);
    requestAnimationFrame(() => { input.current?.focus(); input.current?.setSelectionRange(prefix.length, prefix.length); });
  }
  function key(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (matches.length && event.key === "ArrowDown") { event.preventDefault(); setOption((active + 1) % matches.length); }
    else if (matches.length && event.key === "ArrowUp") { event.preventDefault(); setOption((active + matches.length - 1) % matches.length); }
    else if (matches.length && event.key === "Enter" && !event.shiftKey) { event.preventDefault(); insert(matches[active]); }
    else if (event.key === "Escape") setSuggesting(false);
    else if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); }
  }

  return <div className="query" hidden={!visible}>
    <div className="chat-head"><h1>Project chat</h1><button className="quiet" disabled={busy || !conversation} onClick={() => request(async () => {
      setConversation(await api<Conversation>(root + "/reset", post())); setQuestion(""); setSelection(undefined);
    })}><Plus size={16} /> New chat</button></div>
    <div className="transcript" ref={transcript} role="log" aria-label="Conversation">
      {!conversation?.turns.length && <div className="empty"><span className="empty-icon"><MessageSquare size={24} /></span><h2>What do you want to verify?</h2><p>Ask a question or type @ to select a saved version.</p></div>}
      {conversation?.turns.map(turn => <Answer key={turn.id} turn={turn} cite={cite} persist={ids => { void request(() => setScope(ids)); }} />)}
      {busy && <p className="status" role="status">Finding evidence…</p>}
    </div>
    <div className="composer">
      {problem && !selection && <div role="alert" className="query-error">{problem.message}{problem instanceof ApiError && problem.versionId && <button onClick={retryIndex}>Retry index</button>}</div>}
      <div className="scope"><GitBranch size={15} /><span>Follow-ups</span>
        {conversation?.default.map(id => <span className="chip" key={id}>{versions.find(v => v.id === id)?.label ?? id.split(":").at(-1)}</span>)}
        <button className="quiet small" onClick={changePicker}><SlidersHorizontal size={14} /> {conversation?.default.length ? "Change versions" : "Choose versions"}</button>
      </div>
      <form className="ask-form" onSubmit={event => { event.preventDefault(); void send(); }}>
        <textarea ref={input} aria-label="Ask about your documents" placeholder="Ask a question… Type @ for versions" value={question}
          maxLength={4000} onChange={event => { setQuestion(event.target.value); setCaret(event.target.selectionStart); setOption(0); setSuggesting(true); }}
          onClick={event => { setCaret(event.currentTarget.selectionStart); setSuggesting(true); }} onKeyDown={key}
          aria-autocomplete="list" role="combobox" aria-expanded={matches.length > 0}
          aria-controls={matches.length ? "version-suggestions" : undefined}
          aria-activedescendant={active >= 0 ? `version-option-${active}` : undefined} />
        <button className="primary icon" aria-label="Send question" disabled={busy || !conversation || !question.trim()}><ArrowUp size={20} /></button>
        {matches.length > 0 && <ul className="suggestions" role="listbox" id="version-suggestions" aria-label="Available versions">
          {matches.map((version, index) => <li role="option" aria-selected={index === active} id={`version-option-${index}`} key={version.id} onMouseDown={event => event.preventDefault()} onClick={() => insert(version)}>{version.label}{version.note && ` · ${version.note}`}</li>)}
        </ul>}
      </form>
    </div>
    {visible && selection && <VersionPicker selection={selection} busy={busy} problem={problem}
      retry={problem instanceof ApiError && problem.versionId ? retryIndex : undefined}
      close={() => { setSelection(undefined); setProblem(undefined); }} confirm={ids => request(async () => {
      if (selection.pending_id) {
        const pendingPath = root + "/pending/" + selection.pending_id;
        setSelection({ ...selection, selected: ids });
        accept(await api<QueryResult>(pendingPath, post({ version_ids: ids })));
      } else await setScope(ids);
    })} />}
  </div>;
}
