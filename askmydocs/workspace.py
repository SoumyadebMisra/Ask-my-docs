"""A session's copy of the uploaded source files."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from askmydocs.uploads import MAX_BYTES, document_path, save_documents


class Workspace:
    def __init__(self, documents, *, max_bytes: int = MAX_BYTES, allow_empty: bool = False):
        self.max_bytes = max_bytes
        self._directory = TemporaryDirectory(prefix="ask-docs-")
        self.root = Path(self._directory.name)
        try:
            count = save_documents(documents, self.root, max_bytes=max_bytes)
            if count == 0 and not allow_empty:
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

    def archive(self) -> bytes:
        data = BytesIO()
        with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
            for source in self.files():
                content = self.file(source).read_bytes()
                archive.writestr(source, content)
        return data.getvalue()

    def close(self) -> None:
        self._directory.cleanup()
