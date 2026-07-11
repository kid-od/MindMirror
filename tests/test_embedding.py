import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.embedding import EmbeddingService


class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[float(len(text))] for text in texts]


class EmbeddingServiceTests(unittest.TestCase):
    def test_dense_model_is_loaded_lazily_and_only_once(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            fake_embedder = FakeEmbedder()
            with patch("backend.embedding._create_dense_embedder", return_value=fake_embedder) as factory:
                service = EmbeddingService(state_path=Path(raw_dir) / "bm25.json")
                factory.assert_not_called()

                self.assertEqual(service.get_embeddings(["one"]), [[3.0]])
                self.assertEqual(service.get_embeddings(["three"]), [[5.0]])

                factory.assert_called_once_with()
                self.assertEqual(fake_embedder.calls, 2)

    def test_empty_input_does_not_load_model(self):
        with tempfile.TemporaryDirectory() as raw_dir:
            with patch("backend.embedding._create_dense_embedder") as factory:
                service = EmbeddingService(state_path=Path(raw_dir) / "bm25.json")
                self.assertEqual(service.get_embeddings([]), [])
                factory.assert_not_called()
