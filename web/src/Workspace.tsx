import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { BookOpen, FileText, FolderClosed, GitBranch, History, LogOut, MessageSquare, Pencil, Plus, SunMoon } from "lucide-react";
import { Query, type QueryAction } from "./Query";
import type { Draft, Saved } from "./Editor";
import { zipSync } from "fflate";
import { api, ApiError, post, projectPath, versionPath, type Actor, type Citation, type Catalog, type Document, type EditHandoff, type FileRef, type Project, type Session, type Version } from "./api";

const Editor = lazy(() => import("./Editor").then(module => ({ default: module.Editor })));

export const errorText = (error: unknown) => error instanceof Error ? error.message : "Something went wrong.";

function Avatar({ actor, signOut }: { actor: Actor; signOut: () => void }) {
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const account = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const image = /^https:\/\/lh\d+\.googleusercontent\.com\/\S+$/.test(actor.picture);
  useEffect(() => {
    if (!open) return;
    function outside(event: PointerEvent) {
      if (!account.current?.contains(event.target as Node)) setOpen(false);
    }
    globalThis.document.addEventListener("pointerdown", outside);
    return () => globalThis.document.removeEventListener("pointerdown", outside);
  }, [open]);
  return <div className="account" ref={account} onKeyDown={event => {
    if (event.key === "Escape" && open) { setOpen(false); trigger.current?.focus(); }
  }}>
    <button type="button" className="avatar" ref={trigger} aria-label="Account menu"
      aria-expanded={open} aria-controls={open ? "account-actions" : undefined} onClick={() => setOpen(!open)}>
      {image && !failed ? <img alt="" src={actor.picture} referrerPolicy="no-referrer" onError={() => setFailed(true)} /> : Array.from(actor.name.trim())[0]?.toUpperCase() || "?"}
    </button>
    {open && <div className="account-menu" id="account-actions"><strong>{actor.name}</strong><button onClick={signOut}><LogOut size={16} /> Sign out</button></div>}
  </div>;
}

type Folder = { files: FileRef[]; folders: Map<string, Folder> };

function makeTree(files: FileRef[]): Folder {
  const root: Folder = { files: [], folders: new Map() };
  for (const file of files) {
    let node = root;
    for (const part of file.path.split("/").slice(0, -1)) {
      if (!node.folders.has(part)) node.folders.set(part, { files: [], folders: new Map() });
      node = node.folders.get(part)!;
    }
    node.files.push(file);
  }
  return root;
}

function FileTree({ tree, active, open }: { tree: Folder; active?: string; open: (file: FileRef) => void }) {
  return <ul className="tree">
    {[...tree.folders].map(([name, node]) => <li key={name}><details open><summary><FolderClosed size={15} /> {name}</summary><FileTree tree={node} active={active} open={file => void open(file)} /></details></li>)}
    {tree.files.map(file => <li key={file.id}><button type="button" aria-current={file.id === active || undefined} onClick={() => open(file)}><FileText size={15} /><span>{file.path.split("/").at(-1)}</span></button></li>)}
  </ul>;
}

export function lines(text: string) { return text.split(/\r\n|\n|\r/); }

export function Preview({ document, citation, close, edit }: {
  document: Document; citation?: Citation; close: () => void; edit?: () => void;
}) {
  const highlighted = useRef<HTMLSpanElement>(null);
  useEffect(() => { highlighted.current?.scrollIntoView({ block: "nearest" }); }, [document, citation]);
  return <aside className="preview" aria-label="File preview">
    <div className="panel-heading"><div><span className="chip">{document.version.label}</span><h2>{document.path}</h2></div><button className="quiet" onClick={close} aria-label="Close preview">×</button></div>
    {edit && <button className="preview-edit" onClick={edit}><Pencil size={15} /> Edit this file</button>}
    <pre className="source">{lines(document.text).map((line, index) => {
      const selected = citation && index + 1 >= citation.start_line && index + 1 <= citation.end_line;
      return <span key={index} ref={citation?.start_line === index + 1 ? highlighted : null} className={selected ? "highlight" : undefined}><i>{index + 1}</i>{line || " "}</span>;
    })}</pre>
  </aside>;
}

export function Workspace() {
  const [session, setSession] = useState<Session>();
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [catalog, setCatalog] = useState<Catalog>();
  const [version, setVersion] = useState<Version>();
  const [files, setFiles] = useState<FileRef[]>([]);
  const [document, setDocument] = useState<Document>();
  const [citation, setCitation] = useState<Citation>();
  const activeProject = useRef(projectId);
  activeProject.current = projectId;
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const draft = drafts[projectId];
  const [saveResult, setSaveResult] = useState<Saved>();
  const [queryAction, setQueryAction] = useState<QueryAction>();
  const actionId = useRef(0);
  const [starting, setStarting] = useState<{ source: Document; evidence?: Citation; handoff?: EditHandoff }>();
  const [chooseTarget, setChooseTarget] = useState<EditHandoff>();
  const targetDialog = useRef<HTMLDialogElement>(null);
  const baseDialog = useRef<HTMLDialogElement>(null);
  const [mode, setMode] = useState<"Query" | "Edit">("Query");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [theme, setTheme] = useState(localStorage.getItem("ask-docs-theme") || "system");

  useEffect(() => {
    const unsaved = Object.values(drafts).some(item => item.text !== item.source.text);
    if (!unsaved) return;
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [drafts]);
  useEffect(() => {
    if (!starting || baseDialog.current?.open) return;
    baseDialog.current?.showModal();
  }, [starting]);
  useEffect(() => { if (chooseTarget && !targetDialog.current?.open) targetDialog.current?.showModal(); }, [chooseTarget]);
  useEffect(() => { api<Session>("/session").then(setSession).catch(e => setError(errorText(e))); }, []);
  useEffect(() => {
    globalThis.document.documentElement.dataset.theme = theme;
    localStorage.setItem("ask-docs-theme", theme);
  }, [theme]);
  useEffect(() => {
    if (!session?.actor) return;
    let current = true;
    api<Project[]>("/projects").then(result => {
      if (current) { setProjects(result); setProjectId(existing => result.some(p => p.id === existing) ? existing : result[0]?.id || ""); }
    }).catch(e => { if (current) setError(errorText(e)); });
    return () => { current = false; };
  }, [session?.actor]);

  useEffect(() => {
    setCatalog(undefined); setVersion(undefined); setDocument(undefined); setFiles([]);
    setStarting(undefined); setChooseTarget(undefined); setSaveResult(undefined); setQueryAction(undefined);
    if (!projectId) return;
    let current = true;
    setLoading(true);
    api<Catalog>(projectPath(projectId)).then(result => {
      if (current) { setCatalog(result); setVersion(result.versions[0]); }
    }).catch(e => { if (current) setError(errorText(e)); }).finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [projectId]);

  useEffect(() => {
    setFiles([]);
    if (!version || catalog?.project.id !== projectId) return;
    let current = true;
    api<FileRef[]>(versionPath(projectId, version.id) + "/files").then(result => { if (current) setFiles(result); })
      .catch(e => { if (current) setError(errorText(e)); });
    return () => { current = false; };
  }, [projectId, version, catalog]);

  async function changeSession(path: string) {
    setBusy(true); setError("");
    try {
      await api(path, post());
      setSession(await api<Session>("/session"));
      setProjectId(""); setProjects([]); setMode("Query"); setDrafts({});
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }

  async function open(file: FileRef, evidence?: Citation, handoff?: EditHandoff) {
    const snapshot = evidence?.version_id || version?.id;
    if (!snapshot) return;
    setError("");
    try {
      const source = await api<Document>(versionPath(projectId, snapshot) + "/files/" + file.id);
      if (activeProject.current !== projectId) return;
      if (handoff || (mode === "Edit" && !evidence)) startEditor(source, evidence, handoff);
      else { setDocument(source); setCitation(evidence); }
    } catch (e) { if (activeProject.current === projectId) setError(errorText(e)); }
  }

  function openDraft(source: Document, evidence?: Citation, handoff?: EditHandoff) {
    if (!catalog) return;
    setDrafts(previous => ({ ...previous, [projectId]: {
      source, text: source.text, expectedRevision: catalog.project.revision, citation: evidence,
      instruction: handoff?.instruction, referenceIds: handoff?.reference_ids,
    } }));
    setSaveResult(undefined); setStarting(undefined); setMode("Edit");
  }

  function startEditor(source: Document, evidence?: Citation, handoff?: EditHandoff) {
    if (!session?.actor?.member || !catalog) return;
    const sameDraft = draft?.source.id === source.id && draft.source.version.id === source.version.id && !saveResult;
    const historical = source.version.number !== catalog.project.revision;
    if (sameDraft && (!historical || draft.text !== draft.source.text)) {
      setDrafts(previous => ({ ...previous, [projectId]: { ...draft, citation: evidence ?? draft.citation, instruction: handoff?.instruction ?? draft.instruction, referenceIds: handoff?.reference_ids ?? draft.referenceIds } }));
      setMode("Edit"); return;
    }
    if (draft && draft.text !== draft.source.text && !window.confirm("Discard unsaved changes to open another file?")) return;
    if (historical) setStarting({ source, evidence, handoff });
    else openDraft(source, evidence, handoff);
  }

  function startHandoff(handoff: EditHandoff) {
    const lower = handoff.instruction.toLowerCase();
    const paths = files.filter(file => lower.includes(file.path.toLowerCase()));
    const matches = paths.length ? paths : files.filter(file => lower.includes(file.path.split("/").at(-1)!.toLowerCase()));
    if (matches.length === 1) { void open(matches[0], undefined, handoff); return; }
    if (!matches.length && document) { startEditor(document, citation, handoff); return; }
    if (files.length === 1) { void open(files[0], undefined, handoff); return; }
    setChooseTarget(handoff);
  }

  async function refreshCatalog() {
    const fresh = await api<Catalog>(projectPath(projectId));
    if (activeProject.current !== projectId) return undefined;
    setCatalog(fresh);
    setProjects(previous => previous.map(item => item.id === projectId ? fresh.project : item));
    return fresh.project.revision;
  }

  async function upload(form: HTMLFormElement) {
    setBusy(true); setError("");
    const fields = new FormData(form);
    try {
      const zip = fields.get("zip") as File;
      const folder = (fields.getAll("folder") as File[]).filter(file => /\.(md|txt)$/i.test(file.name));
      const budget = session?.actor?.member ? 2 * 1024 * 1024 : 512 * 1024;
      if (zip.size > budget || folder.reduce((total, file) => total + file.size, 0) > budget) throw new Error("This upload exceeds your project limit.");
      if (folder.length > 100) throw new Error("Choose a folder with up to 100 text files.");
      const raw = zip.size ? zip : folder.length ? zipSync(Object.fromEntries(await Promise.all(
        folder.map(async file => [file.webkitRelativePath || file.name, new Uint8Array(await file.arrayBuffer())] as const),
      )), { level: 6 }) : null;
      if (!raw) throw new Error("Choose a ZIP or a folder of Markdown and text files.");
      const result = await api<Project>("/projects?name=" + encodeURIComponent(String(fields.get("name"))), { method: "POST", body: raw as BodyInit });
      setProjects(previous => [result, ...previous.filter(item => session?.actor?.member && item.id !== result.id)]);
      setProjectId(result.id); setImporting(false);
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }

  if (!session?.actor) return <main className="welcome">
    <span className="brand-icon"><BookOpen size={23} /></span><h1>Ask My Docs</h1>
    <p>Ask questions about your documents and open the evidence.</p>
    {new URLSearchParams(location.search).has("auth") && <p role="alert">Sign-in could not be completed. Try again.</p>}
    {error && <p role="alert">{error}</p>}
    {session?.auth_enabled && <div className="welcome-actions"><a className="button primary" href="/auth/login">Log in</a><a className="button" href="/auth/login?signup=true">Sign up</a></div>}
    {session ? <button disabled={busy} className="quiet" onClick={() => changeSession("/session/guest")}>Continue as guest</button> : !error && <p role="status">Loading workspace…</p>}
  </main>;

  return <div className="workspace">
    <header className="topbar">
      <div className="brand"><span className="brand-icon"><BookOpen size={19} /></span><strong>Ask My Docs</strong></div>
      <select aria-label="Project" value={projectId} onChange={e => { setProjectId(e.target.value); setMode("Query"); setError(""); }}>
        <option value="" disabled>Select a project</option>{projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
      <span className="saved-version"><GitBranch size={15} /> {catalog ? `${session.actor.member ? "Saved" : "Temporary"} v${catalog.project.revision}` : "No project"}</span>
      <nav className="mode" aria-label="Workspace mode">
        <button aria-pressed={mode === "Query"} onClick={() => setMode("Query")}><MessageSquare size={15} /> Query</button>
        <button disabled={!session.actor.member} aria-pressed={mode === "Edit"} onClick={() => setMode("Edit")}><Pencil size={15} /> Edit</button>
      </nav>
      <div className="top-actions"><button className="quiet icon" aria-label={`Theme: ${theme}`} title={`Theme: ${theme}`} onClick={() => setTheme(theme === "system" ? "light" : theme === "light" ? "dark" : "system")}><SunMoon size={19} /></button><Avatar actor={session.actor} signOut={() => changeSession("/session/logout")} /></div>
    </header>

    {error && <div className="error" role="alert">{error}<button className="quiet" aria-label="Dismiss error" onClick={() => setError("")}>×</button></div>}
    <div className={`work-area ${document && mode === "Query" ? "with-preview" : ""}`}>
      <aside className="navigation" aria-label="Project navigation">
        <div className="panel-heading"><h2>Files</h2><button className="quiet icon" aria-label="Import project" onClick={() => setImporting(!importing)}><Plus size={19} /></button></div>
        {importing && <form className="import-form" onSubmit={e => { e.preventDefault(); void upload(e.currentTarget); }}>
          <label>Project name<input name="name" maxLength={100} required /></label>
          <label>ZIP file<input type="file" name="zip" accept=".zip" /></label>
          <label>Or folder<input type="file" name="folder" multiple {...{ webkitdirectory: "" }} /></label>
          <button className="primary" disabled={busy}>{busy ? "Importing…" : "Import"}</button>
        </form>}
        {version && <p className="sidebar-note">Browsing {version.label}</p>}
        {files.length > 0 ? <FileTree tree={makeTree(files)} active={document?.id} open={file => void open(file)} /> : <p className="sidebar-note">No files open.</p>}
        <div className="panel-heading history-heading"><h2><History size={16} /> Version history</h2></div>
        <ul className="versions">{catalog?.versions.map(item => <li key={item.id}>
          <button aria-current={version?.id === item.id || undefined} onClick={() => { setVersion(item); setDocument(undefined); }}><span className="chip">{item.label}</span><time dateTime={item.published_at}>{new Date(item.published_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</time>{item.note && <small>{item.note}</small>}</button>
        </li>)}</ul>
      </aside>
      <main className="canvas" aria-busy={loading}>
        {catalog?.project.id === projectId && <Query key={projectId} project={projectId} versions={catalog.versions} visible={mode === "Query"} action={queryAction} edit={startHandoff} cite={item => void open({ id: item.file_id, path: item.path }, item)} />}
        {catalog && mode === "Edit" && draft && <Suspense fallback={<p role="status">Loading editor…</p>}><Editor key={projectId + draft.source.version.id + draft.source.id}
          draft={draft} project={projectId} latest={catalog.project.revision} versions={catalog.versions}
          change={text => setDrafts(previous => ({ ...previous, [projectId]: { ...previous[projectId], text } }))}
          saved={async result => {
            if (activeProject.current === projectId) setSaveResult(result);
            setDrafts(previous => ({ ...previous, [projectId]: { ...draft, expectedRevision: result.version.number, source: { ...draft.source, version: result.version, text: draft.text } } }));
            await refreshCatalog();
          }}
          result={saveResult} indexReady={() => setSaveResult(previous => previous && { ...previous, index: "ready" })}
          query={(versions, compare) => { setMode("Query"); setQueryAction({ id: ++actionId.current, versions, compare }); }}
          refresh={refreshCatalog} back={() => setMode("Query")} /></Suspense>}
        {(!catalog || (mode === "Edit" && !draft)) && <div className="empty">
          <span className="empty-icon">{mode === "Query" ? <MessageSquare size={25} /> : <Pencil size={25} />}</span>
          <h1>{loading ? "Opening project…" : mode === "Query" ? "Ask about your documents" : "Choose a file"}</h1>
          <p>{catalog ? "Open a file from the tree to begin editing." : "Import a folder or ZIP of Markdown and text files to start."}</p>
          {!catalog && <button className="primary" onClick={() => setImporting(true)}><Plus size={17} /> Import project</button>}
        </div>}
      </main>
      {document && mode === "Query" && <Preview document={document} citation={citation} close={() => setDocument(undefined)}
        edit={session.actor.member ? () => startEditor(document, citation) : undefined} />}
      {chooseTarget && <dialog ref={targetDialog} onCancel={() => setChooseTarget(undefined)} aria-labelledby="edit-target-title">
        <form onSubmit={event => {
          event.preventDefault();
          const id = new FormData(event.currentTarget).get("file");
          const file = files.find(item => item.id === id);
          if (file) { void open(file, undefined, chooseTarget); setChooseTarget(undefined); }
        }}>
          <h2 id="edit-target-title">Choose the file to edit</h2>
          <p>{chooseTarget.instruction}</p>
          <label>Target file<select name="file" required defaultValue="">
            <option value="" disabled>Choose a file</option>{files.map(file => <option key={file.id} value={file.id}>{file.path}</option>)}
          </select></label>
          <div className="dialog-actions"><button type="button" onClick={() => setChooseTarget(undefined)}>Cancel</button><button className="primary">Open editor</button></div>
        </form>
      </dialog>}
      {starting && <dialog ref={baseDialog} onCancel={() => setStarting(undefined)} aria-labelledby="base-choice-title">
        <h2 id="base-choice-title">Choose the draft base</h2>
        <p>{starting.source.path} was opened in {starting.source.version.label}. A historical draft can supersede newer files when saved.</p>
        <div className="dialog-actions">
          <button onClick={() => setStarting(undefined)}>Cancel</button>
          <button onClick={() => openDraft(starting.source, starting.evidence, starting.handoff)}>Edit from {starting.source.version.label}</button>
          <button className="primary" disabled={busy} onClick={async () => {
            const latest = catalog?.versions.find(v => v.number === catalog.project.revision);
            if (!latest) return;
            setBusy(true); setError("");
            try {
              const source = await api<Document>(versionPath(projectId, latest.id) + "/files/" + starting.source.id);
              if (activeProject.current === projectId) openDraft(source, starting.evidence, starting.handoff);
            } catch (e) {
              if (activeProject.current === projectId) {
                setStarting(undefined);
                setError(e instanceof ApiError && e.status === 404 ? "This file was removed from the latest version. Reopen the historical file to edit it." : errorText(e));
              }
            } finally { setBusy(false); }
          }}>Open latest file</button>
        </div>
      </dialog>}
    </div>
  </div>;
}
