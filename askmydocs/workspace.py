"""A session's copy of the uploaded source files."""

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from askmydocs.uploads import document_path, save_documents


class Workspace:
    def __init__(self, documents):
        self.id = uuid4().hex
        self._directory = TemporaryDirectory(prefix="ask-docs-")
        self.root = Path(self._directory.name)
        try:
            if not save_documents(documents, self.root):
                raise ValueError("No Markdown or text files were found in that folder.")
        except Exception:
            self.close()
            raise

    def files(self) -> list[str]:
        return sorted(path.relative_to(self.root).as_posix()
                      for path in self.root.rglob("*") if path.is_file())

    def file(self, source: str) -> Path:
        relative = document_path(source)
        path = self.root.joinpath(*relative.parts) if relative is not None else None
        if path is None or not path.is_file():
            raise ValueError("Select a file in the current project.")
        return path

    def close(self) -> None:
        self._directory.cleanup()
