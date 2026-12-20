import { useEffect, useRef, useState } from "react";
import { BookOpen, FileText, FolderClosed, GitBranch, History, LogOut, MessageSquare, Pencil, Plus, SunMoon } from "lucide-react";
import { Query } from "./Query";
import { zipSync } from "fflate";
import { api, post, projectPath, versionPath, type Actor, type Citation, type Catalog, type Document, type FileRef, type Project, type Session, type Version } from "./api";

export const errorText = (error: unknown) => error instanceof Error ? error.message : "Something went wrong.";

function Avatar({ actor, signOut }: { actor: Actor; signOut: () => void }) {
  const [failed, setFailed] = useState(false);
  const image = /^https:\/\/lh\d+\.googleusercontent\.com\/\S+$/.test(actor.picture);
  return <details className="account">
    <summary className="avatar" aria-label="Account menu">
      {image && !failed ? <img alt="" src={actor.picture} referrerPolicy="no-referrer" onError={() => setFailed(true)} /> : Array.from(actor.name.trim())[0]?.toUpperCase() || "?"}
    </summary>
    <div className="account-menu"><strong>{actor.name}</strong><button onClick={signOut}><LogOut size={16} /> Sign out</button></div>
  </details>;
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

export function Preview({ document, citation, close }: { document: Document; citation?: Citation; close: () => void }) {
  const highlighted = useRef<HTMLSpanElement>(null);
  useEffect(() => { highlighted.current?.scrollIntoView({ block: "nearest" }); }, [document, citation]);
  return <aside className="preview" aria-label="File preview">
    <div className="panel-heading"><div><span className="chip">{document.version.label}</span><h2>{document.path}</h2></div><button className="quiet" onClick={close} aria-label="Close preview">×</button></div>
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
  const [mode, setMode] = useState<"Query" | "Edit">("Query");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [importing, setImporting] = useState(false);
  const [theme, setTheme] = useState(localStorage.getItem("ask-docs-theme") || "system");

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
      setProjectId(""); setProjects([]); setMode("Query");
    } catch (e) { setError(errorText(e)); }
    finally { setBusy(false); }
  }

  async function open(file: FileRef, evidence?: Citation) {
    const snapshot = evidence?.version_id || version?.id;
    if (!snapshot) return;
    setError("");
    try {
      const source = await api<Document>(versionPath(projectId, snapshot) + "/files/" + file.id);
      if (activeProject.current === projectId) { setDocument(source); setCitation(evidence); }
    } catch (e) { if (activeProject.current === projectId) setError(errorText(e)); }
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
      <select aria-label="Project" value={projectId} onChange={e => { setProjectId(e.target.value); setError(""); }}>
        <option value="" disabled>Select a project</option>{projects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
      </select>
      <span className="saved-version"><GitBranch size={15} /> {catalog ? `Saved v${catalog.project.revision}` : "No project"}</span>
      <nav className="mode" aria-label="Workspace mode">
        <button aria-pressed={mode === "Query"} onClick={() => setMode("Query")}><MessageSquare size={15} /> Query</button>
        <button disabled={!session.actor.member} aria-pressed={mode === "Edit"} onClick={() => setMode("Edit")}><Pencil size={15} /> Edit</button>
      </nav>
      <div className="top-actions"><button className="quiet icon" aria-label={`Theme: ${theme}`} title={`Theme: ${theme}`} onClick={() => setTheme(theme === "system" ? "light" : theme === "light" ? "dark" : "system")}><SunMoon size={19} /></button><Avatar actor={session.actor} signOut={() => changeSession("/session/logout")} /></div>
    </header>

    {error && <div className="error" role="alert">{error}<button className="quiet" aria-label="Dismiss error" onClick={() => setError("")}>×</button></div>}
    <div className={`work-area ${document ? "with-preview" : ""}`}>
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
        {catalog && mode === "Query" ? <Query key={projectId} project={projectId} versions={catalog.versions} cite={item => void open({ id: item.file_id, path: item.path }, item)} /> : <div className="empty">
          <span className="empty-icon">{mode === "Query" ? <MessageSquare size={25} /> : <Pencil size={25} />}</span>
          <h1>{loading ? "Opening project…" : mode === "Query" ? "Ask about your documents" : "Choose a file"}</h1>
          <p>{catalog ? "Browse the file tree and version history to open the source." : "Import a folder or ZIP of Markdown and text files to start."}</p>
          {!catalog && <button className="primary" onClick={() => setImporting(true)}><Plus size={17} /> Import project</button>}
        </div>}
      </main>
      {document && <Preview document={document} citation={citation} close={() => setDocument(undefined)} />}
    </div>
  </div>;
}
