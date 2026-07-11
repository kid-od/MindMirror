import tempfile
import unittest
from pathlib import Path

from backend.upload_files import (
    UploadTooLargeError,
    resolve_max_upload_size_bytes,
    save_upload_file,
)


class FakeUpload:
    def __init__(self, content: bytes):
        self.content = content
        self.offset = 0
        self.read_sizes: list[int] = []

    async def read(self, size: int) -> bytes:
        self.read_sizes.append(size)
        chunk = self.content[self.offset:self.offset + size]
        self.offset += len(chunk)
        return chunk


class UploadFileTests(unittest.IsolatedAsyncioTestCase):
    async def test_streams_upload_and_replaces_destination(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            upload_dir = Path(raw_dir)
            destination = upload_dir / "notes.md"
            destination.write_bytes(b"old")
            upload = FakeUpload(b"abcdefgh")

            path, size = await save_upload_file(
                upload,
                destination.name,
                upload_dir,
                max_size_bytes=20,
                chunk_size=3,
            )

            self.assertEqual(path, destination)
            self.assertEqual(size, 8)
            self.assertEqual(destination.read_bytes(), b"abcdefgh")
            self.assertGreater(len(upload.read_sizes), 1)
            self.assertEqual(list(upload_dir.iterdir()), [destination])

    async def test_oversized_upload_preserves_existing_file_and_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            upload_dir = Path(raw_dir)
            destination = upload_dir / "notes.md"
            destination.write_bytes(b"keep-me")

            with self.assertRaises(UploadTooLargeError):
                await save_upload_file(
                    FakeUpload(b"0123456789"),
                    destination.name,
                    upload_dir,
                    max_size_bytes=5,
                    chunk_size=3,
                )

            self.assertEqual(destination.read_bytes(), b"keep-me")
            self.assertEqual(list(upload_dir.iterdir()), [destination])

    def test_invalid_config_falls_back_to_safe_default(self):
        self.assertEqual(resolve_max_upload_size_bytes("invalid"), 50 * 1024 * 1024)
        self.assertEqual(resolve_max_upload_size_bytes("0"), 50 * 1024 * 1024)
        self.assertEqual(resolve_max_upload_size_bytes("2"), 2 * 1024 * 1024)
