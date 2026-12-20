import { useEffect, useRef, useState } from "react";
import { ArrowLeft, Bold, Heading, Italic, Link, List, Redo2, Search, Table2, Undo2 } from "lucide-react";
import { basicSetup, EditorView } from "codemirror";
import { Compartment, EditorState } from "@codemirror/state";
import { undo, redo } from "@codemirror/commands";
import { openSearchPanel } from "@codemirror/search";
import { markdown } from "@codemirror/lang-markdown";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { api, ApiError, post, projectPath, versionPath, type Change, type Citation, type Document, type Version } from "./api";
import { Changes } from "./Query";

export type Draft = {
  source: Document; text: string; expectedRevision: number; citation?: Citation; instruction?: string;
  referenceIds?: string[];
};
export type Saved = { version: Version; base: Version; index: "ready" | "failed" };

type Review = { base: Version; latest: Version; next_number: number; changes: Change[]; superseded: string[] };
const md = (file: string) => file.toLowerCase().endsWith(".md");

function CodeEditor({ draft, onChange, busy, select }: {
  draft: Draft; onChange: (text: string) => void; busy: boolean; select: (text: string) => void;
}) {
  const parent = useRef<HTMLDivElement>(null);
  const editor = useRef<EditorView | null>(null);
  const change = useRef(onChange);
  const readOnly = useRef(new Compartment());
  const selection = useRef(select);
  selection.current = select;
  change.current = onChange;

  useEffect(() => {
    const isMarkdown = md(draft.source.path);
    const view = new EditorView({
      doc: draft.text,
      parent: parent.current!,
      extensions: [
        basicSetup, EditorView.lineWrapping, readOnly.current.of(EditorState.readOnly.of(busy)),
        EditorState.lineSeparator.of(draft.source.text.includes("\r\n") ? "\r\n" : "\n"),
        EditorView.contentAttributes.of({ "aria-label": "File editor", spellcheck: "false" }),
        EditorView.updateListener.of(update => {
          if (update.docChanged) change.current(update.state.sliceDoc());
          if (update.selectionSet || update.docChanged) {
            const { from, to } = update.state.selection.main;
            selection.current(update.state.sliceDoc(from, to));
          }
        }),
        ...(isMarkdown ? [markdown()] : []),
      ],
    });
    editor.current = view;
    if (draft.citation?.version_id === draft.source.version.id) {
      const doc = view.state.doc;
      const start = doc.line(Math.min(draft.citation.start_line, doc.lines));
      const end = doc.line(Math.min(draft.citation.end_line, doc.lines));
      view.dispatch({ selection: { anchor: start.from, head: end.to },
        effects: EditorView.scrollIntoView(start.from, { y: "center" }) });
    }
    return () => { view.destroy(); editor.current = null; };
    // The parent keys this editor by its immutable file and base snapshot.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const view = editor.current;
    if (view && view.state.sliceDoc() !== draft.text) {
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: draft.text } });
    }
  }, [draft.text]);

  useEffect(() => { editor.current?.dispatch({ effects: readOnly.current.reconfigure(EditorState.readOnly.of(busy)) }); }, [busy]);

  function wrap(prefix: string, suffix: string, placeholder: string) {
    const view = editor.current;
    if (!view) return;
    const selection = view.state.selection.main;
    const text = view.state.sliceDoc(selection.from, selection.to) || placeholder;
    view.dispatch({
      changes: { from: selection.from, to: selection.to, insert: prefix + text + suffix },
      selection: { anchor: selection.from + prefix.length, head: selection.from + prefix.length + text.length },
    });
    view.focus();
  }

  function tool(run: (view: EditorView) => unknown) {
    if (editor.current) run(editor.current);
  }

  return <>
    <fieldset className="editor-tools" aria-label="Editor tools" disabled={busy}>
      <button className="quiet icon" aria-label="Undo" title="Undo" onClick={() => tool(view => { undo(view); view.focus(); })}><Undo2 size={17} /></button>
      <button className="quiet icon" aria-label="Redo" title="Redo" onClick={() => tool(view => { redo(view); view.focus(); })}><Redo2 size={17} /></button>
      <button className="quiet icon" aria-label="Find and replace" title="Find and replace" onClick={() => tool(openSearchPanel)}><Search size={17} /></button>
      {md(draft.source.path) && <>
        <button className="quiet icon" aria-label="Heading" title="Heading" onClick={() => wrap("# ", "", "Heading")}><Heading size={17} /></button>
        <button className="quiet icon" aria-label="Bold" title="Bold" onClick={() => wrap("**", "**", "bold text")}><Bold size={17} /></button>
        <button className="quiet icon" aria-label="Italic" title="Italic" onClick={() => wrap("_", "_", "italic text")}><Italic size={17} /></button>
        <button className="quiet icon" aria-label="List" title="List" onClick={() => wrap("- ", "", "List item")}><List size={17} /></button>
        <button className="quiet icon" aria-label="Link" title="Link" onClick={() => wrap("[", "](https://example.com)", "Link text")}><Link size={17} /></button>
        <button className="quiet icon" aria-label="Table" title="Table" onClick={() => wrap("\n| Column | Value |\n| --- | --- |\n| ", " | Value |\n", "Item")}><Table2 size={17} /></button>
      </>}
    </fieldset>
    <div className="code-editor" ref={parent} />
  </>;
}

export function Editor({ draft, project, latest, change, saved, query, refresh, back, result, indexReady, versions }: {
  draft: Draft; project: string; latest: number; versions: Version[]; change: (text: string) => void;
  saved: (result: Saved) => Promise<void>; query: (versions: Version[], compare: boolean) => void;
  refresh: () => Promise<number | undefined>; back: () => void; result?: Saved; indexReady: () => void;
}) {
  const [preview, setPreview] = useState(false);
  const [review, setReview] = useState<Review>();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Error>();
  const [instruction, setInstruction] = useState(draft.instruction || "");
  const [references, setReferences] = useState(draft.referenceIds || []);
  const [selection, setSelection] = useState("");
  const [proposal, setProposal] = useState<{ replacement: string; changes: Change[]; input: string }>();
  const [aiProblem, setAiProblem] = useState("");
  const [exchanges, setExchanges] = useState<{ instruction: string; result: string }[]>([]);
  useEffect(() => {
    if (draft.instruction) {
      setInstruction(draft.instruction);
      setReferences(draft.referenceIds || []);
    }
  }, [draft.instruction, draft.referenceIds]);
  const [expectedRevision, setExpectedRevision] = useState(draft.expectedRevision);
  const path = projectPath(project) + "/draft";
  const draftPayload = (revision = expectedRevision) => ({
    base_version_id: draft.source.version.id, expected_revision: revision,
    file_id: draft.source.id, replacement: draft.text, note,
  });
  const dirty = draft.text !== draft.source.text;
  const historical = draft.source.version.number !== latest;

  async function request(action: () => Promise<void>) {
    setBusy(true); setProblem(undefined);
    try { await action(); } catch (error) { setProblem(error as Error); }
    finally { setBusy(false); }
  }

  function edit(text: string) {
    setReview(undefined); change(text);
  }

  if (result) return <section className="save-result" aria-label="Save confirmation">
    <h1>Saved {result.version.label}</h1>
    <p role="status">{result.index === "ready" ? "The new version is indexed and ready to query." : "The version was saved. Search indexing failed."}</p>
    {problem && <p role="alert">{problem.message}</p>}
    {result.index === "failed" && <button disabled={busy} onClick={() => request(async () => {
      await api(versionPath(project, result.version.id) + "/index", post());
      indexReady();
    })}>{busy ? "Indexing…" : "Retry indexing"}</button>}
    <div className="editor-actions">
      <button className="primary" onClick={() => query([result.version], false)}>Query {result.version.label}</button>
      <button onClick={() => query([result.base, result.version], true)}>Compare with base version</button>
    </div>
  </section>;

  return <div className="edit-workspace"><section className="editor" aria-label="File editing">
    <header className="editor-header">
      <button className="quiet small" onClick={back}><ArrowLeft size={15} /> Back to chat</button>
      <h1>{draft.source.path}</h1>
      <div className="editor-actions"><span className="chip">Base {draft.source.version.label}</span>
        <span className="status">{dirty ? "Unsaved changes" : "Draft matches base"}</span>
        <button className="primary" disabled={busy || (!dirty && !historical)} onClick={() => request(async () => {
          setReview(await api<Review>(path + "/review", post(draftPayload())));
        })}>{busy ? "Working…" : "Review save"}</button>
      </div>
    </header>
    {draft.citation && <details className="edit-context" open><summary>Cited passage · {draft.citation.version_label} · lines {draft.citation.start_line}–{draft.citation.end_line}</summary><p>{draft.citation.text}</p></details>}
    {problem && <div className="editor-problem" role="alert">{problem.message}
      {problem instanceof ApiError && problem.status === 409 && <button className="small" onClick={() => request(async () => {
        const revision = await refresh();
        if (revision === undefined) return;
        setExpectedRevision(revision);
        setReview(await api<Review>(path + "/review", post(draftPayload(revision))));
      })}>Review against latest</button>}
    </div>}
    <CodeEditor draft={draft} onChange={edit} busy={busy} select={setSelection} />
    {md(draft.source.path) && <button className="quiet preview-toggle" aria-pressed={preview} onClick={() => setPreview(!preview)}>{preview ? "Hide Markdown preview" : "Preview Markdown"}</button>}
    {preview && <div className="markdown-preview"><ReactMarkdown remarkPlugins={[remarkGfm]} disallowedElements={["img", "iframe"]}>{draft.text}</ReactMarkdown></div>}
    {review && <section className="save-review" aria-label="Review version save">
      <h2>Review v{review.next_number}</h2>
      <p>Save the draft from {review.base.label} as a new version.</p>
      {review.superseded.length > 0 && <p className="editor-problem">This would supersede newer changes in {review.latest.label}: {review.superseded.join(", ")}.</p>}
      <Changes files={review.changes} />
      <label>Version note <span className="status">Optional</span><input value={note} maxLength={240} onChange={event => setNote(event.target.value)} placeholder="Describe the change" /></label>
      <div className="editor-actions"><button onClick={() => setReview(undefined)}>Close review</button><button className="primary" disabled={busy || !review.changes.length} onClick={() => request(async () => {
        const next = await api<Saved>(path + "/save", post(draftPayload()));
        await saved(next);
      })}>{busy ? "Saving and indexing…" : `Save as v${review.next_number}`}</button></div>
    </section>}
  </section>
    <details className="ai-panel" open={draft.instruction ? true : undefined}>
      <summary>AI editing</summary>
      <p>Propose a change to this draft, then review the diff before applying it.</p>
      {exchanges.length > 0 && <ol className="edit-transcript" aria-label="Editing conversation">
        {exchanges.map((turn, index) => <li key={index}><p>{turn.instruction}</p><small>{turn.result}</small></li>)}
      </ol>}
      {selection && <p role="status">{selection.length} selected characters will guide the edit.</p>}
      <form onSubmit={event => {
        event.preventDefault();
        setAiProblem(""); setProposal(undefined);
        setExchanges(previous => [...previous.slice(-5), { instruction: instruction.trim(), result: "Preparing proposal…" }]);
        void request(async () => {
          try {
            const next = await api<{ replacement: string; changes: Change[] }>(path + "/proposal", post({
              ...draftPayload(), instruction, selection, reference_ids: references,
            }));
            setProposal({ ...next, input: draft.text });
            setExchanges(previous => previous.map((turn, index) => index === previous.length - 1
              ? { ...turn, result: next.changes.length ? "Proposal ready for review." : "No changes proposed." } : turn));
          } catch (error) {
            setAiProblem((error as Error).message);
            setExchanges(previous => previous.map((turn, index) => index === previous.length - 1
              ? { ...turn, result: "Proposal unavailable." } : turn));
          }
        });
      }}>
        <label>Editing instruction<textarea value={instruction} maxLength={2000} onChange={event => setInstruction(event.target.value)} /></label>
        <details>
          <summary>Reference versions {references.length ? `(${references.length})` : ""}</summary>
          {versions.map(version => <label className="pick-option" key={version.id}>
            <input type="checkbox" checked={references.includes(version.id)} onChange={event => setReferences(
              event.target.checked ? [...references, version.id] : references.filter(id => id !== version.id),
            )} />{version.label}
          </label>)}
        </details>
        <button className="primary" disabled={busy || !instruction.trim()}>{busy ? "Working…" : "Propose change"}</button>
      </form>
      {aiProblem && <p role="alert" className="editor-problem">{aiProblem}</p>}
      {proposal && <section aria-label="AI proposal" className="proposal">
        <h2>Proposed change</h2>
        <Changes files={proposal.changes} />
        {proposal.input !== draft.text && <p className="editor-problem">The draft changed. Request a new proposal before applying.</p>}
        <div className="editor-actions">
          <button disabled={busy} onClick={() => setProposal(undefined)}>Discard proposal</button>
          <button className="primary" disabled={busy || proposal.input !== draft.text || !proposal.changes.length}
            onClick={() => { edit(proposal.replacement); setProposal(undefined); }}>Apply proposal</button>
        </div>
      </section>}
    </details>
  </div>;
}
