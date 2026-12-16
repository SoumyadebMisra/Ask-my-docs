"""Read small UTF-8 document folders and ZIP files into a workspace."""

from io import BytesIO
from pathlib import Path, PurePosixPath, PureWindowsPath
from stat import S_ISLNK
from zipfile import BadZipFile, ZipFile

from askmydocs.ingestion import SUPPORTED_EXTENSIONS

MAX_FILES = 100
MAX_BYTES = 2 * 1024 * 1024


def document_path(name: str) -> PurePosixPath | None:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return None
    if path.is_absolute() or ".." in path.parts or PureWindowsPath(name).drive:
        raise ValueError("The upload contains an unsafe file path.")
    if any(part.startswith(".") or part == "__MACOSX" for part in path.parts):
        return None
    return path


def save_documents(files, destination: Path) -> int:
    """Write validated (relative filename, bytes) pairs into destination."""
    written = set()
    total_bytes = 0
    for name, content in files:
        path = document_path(name)
        if path is None:
            continue
        if path in written:
            raise ValueError(f"The upload has duplicate paths: {path}")
        total_bytes += len(content)
        if len(written) >= MAX_FILES or total_bytes > MAX_BYTES:
            raise ValueError("Upload up to 100 text files with 2 MB of text in total.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError(f"Save {path} as UTF-8 text and try again.") from error
        target = destination.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.add(path)
    return len(written)


def zipped_documents(data: bytes, *, max_archive_bytes: int = MAX_BYTES):
    if len(data) > max_archive_bytes:
        raise ValueError("The ZIP must be 2 MB or smaller.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            for member in archive.infolist():
                if member.is_dir() or document_path(member.filename) is None:
                    continue
                if S_ISLNK(member.external_attr >> 16):
                    raise ValueError("The ZIP contains a symbolic link.")
                with archive.open(member) as file:
                    yield member.filename, file.read(MAX_BYTES + 1)
    except (BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ValueError("Upload a readable, unencrypted ZIP file.") from error
