"""Upload file helpers shared by API handlers."""

import os
import tempfile
from pathlib import Path

SUPPORTED_UPLOAD_EXTENSIONS = (
    ".pdf",
    ".docx",
    ".doc",
    ".xlsx",
    ".xls",
    ".md",
    ".markdown",
)

DEFAULT_MAX_UPLOAD_SIZE_MB = 50
UPLOAD_CHUNK_SIZE = 1024 * 1024


class UploadTooLargeError(ValueError):
    def __init__(self, max_size_bytes: int):
        self.max_size_bytes = max_size_bytes
        super().__init__(f"upload exceeds {max_size_bytes} bytes")


def resolve_max_upload_size_bytes(value: str | None = None) -> int:
    """Resolve the upload limit while keeping a safe limit for bad configuration."""
    raw_value = value if value is not None else os.getenv("MAX_UPLOAD_SIZE_MB")
    try:
        size_mb = int(raw_value) if raw_value is not None else DEFAULT_MAX_UPLOAD_SIZE_MB
    except (TypeError, ValueError):
        size_mb = DEFAULT_MAX_UPLOAD_SIZE_MB
    if size_mb <= 0:
        size_mb = DEFAULT_MAX_UPLOAD_SIZE_MB
    return size_mb * 1024 * 1024


def validate_upload_filename(filename: str) -> str:
    cleaned = (filename or "").strip()
    file_lower = cleaned.lower()
    if not cleaned:
        raise ValueError("文件名不能为空")
    if "/" in cleaned or "\\" in cleaned or cleaned in {".", ".."}:
        raise ValueError("文件名不能包含路径")
    if not file_lower.endswith(SUPPORTED_UPLOAD_EXTENSIONS):
        raise ValueError("仅支持 PDF、Word、Excel 和 Markdown 文档")
    return file_lower


def collect_upload_files(file=None, files=None) -> list:
    collected = []
    if files:
        collected.extend(item for item in files if item is not None)
    if file is not None:
        collected.append(file)
    return collected


async def save_upload_file(
    file,
    filename: str,
    upload_dir: Path,
    *,
    max_size_bytes: int | None = None,
    chunk_size: int = UPLOAD_CHUNK_SIZE,
) -> tuple[Path, int]:
    """Stream an upload to disk and atomically replace the destination on success."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")

    size_limit = max_size_bytes if max_size_bytes is not None else resolve_max_upload_size_bytes()
    if size_limit <= 0:
        raise ValueError("max_size_bytes must be positive")

    upload_dir.mkdir(parents=True, exist_ok=True)
    destination = upload_dir / filename
    temporary_path: Path | None = None
    temporary_fd: int | None = None

    try:
        temporary_fd, raw_path = tempfile.mkstemp(prefix=".upload-", suffix=".part", dir=upload_dir)
        temporary_path = Path(raw_path)
        stream = os.fdopen(temporary_fd, "wb")
        temporary_fd = None

        total_size = 0
        with stream:
            while True:
                chunk = await file.read(chunk_size)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > size_limit:
                    raise UploadTooLargeError(size_limit)
                stream.write(chunk)

        os.replace(temporary_path, destination)
        return destination, total_size
    except BaseException:
        if temporary_fd is not None:
            os.close(temporary_fd)
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
