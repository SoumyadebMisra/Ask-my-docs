"""Read small UTF-8 document folders and ZIP files into a workspace."""

from io import BytesIO
from pathlib import Path, PurePosixPath, PureWindowsPath
from stat import S_ISLNK
from zipfile import BadZipFile, ZipFile

from askmydocs.ingestion import SUPPORTED_EXTENSIONS

MAX_FILES = 100
MAX_BYTES = 2 * 1024 * 1024
GUEST_MAX_BYTES = 512 * 1024


def size_label(size: int) -> str:
    if size % (1024 * 1024) == 0 and size:
        return f"{size // (1024 * 1024)} MiB"
    return f"{size / 1024:g} KiB"


def upload_budget(*, member: bool) -> int:
    return MAX_BYTES if member else GUEST_MAX_BYTES


def check_upload_size(size: int, max_bytes: int) -> None:
    if size > max_bytes:
        raise ValueError(f"This project exceeds the {size_label(max_bytes)} upload limit.")


def document_path(name: str) -> PurePosixPath | None:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return None
    if path.is_absolute() or ".." in path.parts or PureWindowsPath(name).drive:
        raise ValueError("The upload contains an unsafe file path.")
    if any(part.startswith(".") or part == "__MACOSX" for part in path.parts):
        return None
    return path


def save_documents(files, destination: Path, *, max_bytes: int = MAX_BYTES) -> int:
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
        check_upload_size(total_bytes, max_bytes)
        if len(written) >= MAX_FILES:
            raise ValueError(f"Upload up to {MAX_FILES} text files per project.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError(f"Save {path} as UTF-8 text and try again.") from error
        target = destination.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.add(path)
    return len(written)


def zipped_documents(
    data: bytes, *, max_archive_bytes: int = MAX_BYTES, max_bytes: int = MAX_BYTES,
):
    check_upload_size(len(data), max_archive_bytes)
    remaining = max_bytes
    try:
        with ZipFile(BytesIO(data)) as archive:
            for member in archive.infolist():
                if member.is_dir() or document_path(member.filename) is None:
                    continue
                if S_ISLNK(member.external_attr >> 16):
                    raise ValueError("The ZIP contains a symbolic link.")
                check_upload_size(max_bytes - remaining + member.file_size, max_bytes)
                with archive.open(member) as file:
                    content = file.read(remaining + 1)
                check_upload_size(max_bytes - remaining + len(content), max_bytes)
                remaining -= len(content)
                yield member.filename, content
    except (BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ValueError("Upload a readable, unencrypted ZIP file.") from error
