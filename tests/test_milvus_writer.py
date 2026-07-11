import unittest

from backend.milvus_writer import MilvusWriter


class FakeEmbeddingService:
    def __init__(self, mismatch: bool = False):
        self.mismatch = mismatch
        self.added: list[list[str]] = []
        self.removed: list[list[str]] = []

    def increment_add_documents(self, texts: list[str]) -> None:
        self.added.append(list(texts))

    def increment_remove_documents(self, texts: list[str]) -> None:
        self.removed.append(list(texts))

    def get_all_embeddings(self, texts: list[str]):
        count = max(0, len(texts) - 1) if self.mismatch else len(texts)
        return [[1.0] for _ in range(count)], [{0: 1.0} for _ in range(len(texts))]


class FakeMilvusManager:
    def __init__(self, fail_on_insert: int | None = None):
        self.fail_on_insert = fail_on_insert
        self.insert_calls = 0
        self.inserted: list[list[dict]] = []

    def init_collection(self) -> None:
        return None

    def insert(self, documents: list[dict]) -> None:
        self.insert_calls += 1
        if self.insert_calls == self.fail_on_insert:
            raise RuntimeError("insert failed")
        self.inserted.append(documents)


def build_documents(count: int) -> list[dict]:
    return [
        {
            "text": f"text-{index}",
            "filename": "notes.md",
            "file_type": "MARKDOWN",
        }
        for index in range(count)
    ]


class MilvusWriterTests(unittest.TestCase):
    def test_failed_batch_rolls_back_only_uninserted_bm25_stats(self):
        embedding = FakeEmbeddingService()
        milvus = FakeMilvusManager(fail_on_insert=2)
        writer = MilvusWriter(embedding_service=embedding, milvus_manager=milvus)
        documents = build_documents(5)

        with self.assertRaisesRegex(RuntimeError, "insert failed"):
            writer.write_documents(documents, batch_size=2)

        self.assertEqual(embedding.added, [[doc["text"] for doc in documents]])
        self.assertEqual(embedding.removed, [["text-2", "text-3", "text-4"]])
        self.assertEqual(len(milvus.inserted), 1)

    def test_embedding_count_mismatch_is_rejected_before_insert(self):
        embedding = FakeEmbeddingService(mismatch=True)
        milvus = FakeMilvusManager()
        writer = MilvusWriter(embedding_service=embedding, milvus_manager=milvus)

        with self.assertRaisesRegex(RuntimeError, "embedding result count"):
            writer.write_documents(build_documents(2), batch_size=2)

        self.assertEqual(embedding.removed, [["text-0", "text-1"]])
        self.assertEqual(milvus.inserted, [])

    def test_rejects_invalid_batch_size_before_mutating_stats(self):
        embedding = FakeEmbeddingService()
        writer = MilvusWriter(embedding_service=embedding, milvus_manager=FakeMilvusManager())

        with self.assertRaisesRegex(ValueError, "batch_size"):
            writer.write_documents(build_documents(1), batch_size=0)

        self.assertEqual(embedding.added, [])
