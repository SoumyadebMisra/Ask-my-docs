import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type Version } from "./api";

export type FileAction = { operation: "add"; folder: string } |
  { operation: "replace" | "remove"; path: string };
export type FileUpdate = { operation: FileAction["operation"]; path: string; text?: string; note?: string };
export type SavedVersion = { version: Version; base: Version; index: "ready" | "failed" };

const titles = { add: "Add file", replace: "Replace file", remove: "Remove file" };

export function FileUpdateDialog({ action, revision, notes, close, save, refresh }: {
  action: FileAction; revision: number; notes: boolean; close: () => void;
  save: (update: FileUpdate) => Promise<void>; refresh: () => Promise<void>;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<Error>();
  const conflict = problem instanceof ApiError && problem.status === 409;

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || conflict) return;
    const fields = new FormData(event.currentTarget);
    let path = action.operation === "add" ? action.folder : action.path;
    let text: string | undefined;
    setProblem(undefined);
    setBusy(true);
    try {
      if (action.operation !== "remove") {
        const file = fields.get("file");
        if (!(file instanceof File) || !/\.(md|txt)$/i.test(file.name)) {
          throw new Error("Choose a Markdown or text file.");
        }
        if (file.size > 2 * 1024 * 1024) throw new Error("Choose a file up to 2 MiB.");
        try {
          text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
        } catch (error) {
          if (error instanceof TypeError) throw new Error("Save the file as UTF-8 text and try again.");
          throw error;
        }
        if (action.operation === "add") path = [path, file.name].filter(Boolean).join("/");
      }
      await save({ operation: action.operation, path, text, note: notes ? String(fields.get("note") ?? "") : undefined });
    } catch (error) {
      setProblem(error instanceof Error ? error : new Error("The file could not be saved."));
    } finally {
      setBusy(false);
    }
  }

  return <dialog ref={dialog} aria-labelledby="file-action-title" onCancel={event => {
    event.preventDefault();
    if (!busy) close();
  }}>
    <form onSubmit={submit}>
      <h2 id="file-action-title">{titles[action.operation]}</h2>
      <p>{action.operation === "add" ? action.folder || "Project root" : action.path}</p>
      {action.operation !== "remove" && <label>{action.operation === "add" ? "File to add" : "Replacement file"}
        <input type="file" name="file" accept=".md,.txt" required disabled={busy} />
      </label>}
      <p>{action.operation === "remove" ? "The file will be removed from the new version. Earlier versions keep their copy."
        : action.operation === "replace" ? "The replacement keeps the existing file path." : "The file will be included in the new version."}</p>
      {notes && <label>Version note (optional)<input name="note" maxLength={240} disabled={busy} /></label>}
      {problem && <p role="alert">{problem.message}</p>}
      <div className="dialog-actions">
        <button type="button" onClick={close} disabled={busy}>Cancel</button>
        {conflict ? <button type="button" disabled={busy} onClick={async () => {
          setBusy(true);
          try { await refresh(); } catch { setProblem(new ApiError("Could not open the latest version. Try again.", 409)); }
          finally { setBusy(false); }
        }}>Open latest version</button> :
          <button type="submit" className="primary" disabled={busy}>{busy ? "Saving…" : `Save as v${revision + 1}`}</button>}
      </div>
    </form>
  </dialog>;
}
