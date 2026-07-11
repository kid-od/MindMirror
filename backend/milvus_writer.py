"""文档向量化并写入 Milvus - 支持密集+稀疏向量"""
try:
    from embedding import EmbeddingService, embedding_service as _default_embedding_service
    from milvus_client import MilvusManager
    from upload_progress import build_upload_progress_event
except ModuleNotFoundError:
    from backend.embedding import EmbeddingService, embedding_service as _default_embedding_service
    from backend.milvus_client import MilvusManager
    from backend.upload_progress import build_upload_progress_event


class MilvusWriter:
    """文档向量化并写入 Milvus 服务 - 支持混合检索"""

    def __init__(self, embedding_service: EmbeddingService = None, milvus_manager: MilvusManager = None):
        self.embedding_service = embedding_service or _default_embedding_service
        self.milvus_manager = milvus_manager or MilvusManager()

    def write_documents(self, documents: list[dict], batch_size: int = 50, progress_callback=None):
        """
        批量写入文档到 Milvus（同时生成密集和稀疏向量）
        :param documents: 文档列表
        :param batch_size: 批次大小
        """
        if not documents:
            return
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")

        self.milvus_manager.init_collection()

        all_texts = [doc["text"] for doc in documents]
        self.embedding_service.increment_add_documents(all_texts)

        total = len(documents)
        total_batches = max(1, (total + batch_size - 1) // batch_size)
        inserted_count = 0
        try:
            for i in range(0, total, batch_size):
                batch = documents[i:i + batch_size]
                texts = [doc["text"] for doc in batch]
                batch_no = i // batch_size + 1

                if progress_callback:
                    progress_callback(
                        build_upload_progress_event(
                            "embedding",
                            detail=f"正在处理第 {batch_no}/{total_batches} 批，共 {len(batch)} 个叶子分块",
                        )
                    )

                dense_embeddings, sparse_embeddings = self.embedding_service.get_all_embeddings(texts)
                if len(dense_embeddings) != len(batch) or len(sparse_embeddings) != len(batch):
                    raise RuntimeError("embedding result count does not match document batch")

                insert_data = [
                    {
                        "dense_embedding": dense_emb,
                        "sparse_embedding": sparse_emb,
                        "text": doc["text"],
                        "filename": doc["filename"],
                        "file_type": doc["file_type"],
                        "file_path": doc.get("file_path", ""),
                        "page_number": doc.get("page_number", 0),
                        "chunk_idx": doc.get("chunk_idx", 0),
                        "chunk_id": doc.get("chunk_id", ""),
                        "parent_chunk_id": doc.get("parent_chunk_id", ""),
                        "root_chunk_id": doc.get("root_chunk_id", ""),
                        "chunk_level": doc.get("chunk_level", 0),
                        "visibility": doc.get("visibility", "public"),
                        "owner_id": doc.get("owner_id", ""),
                        "document_domain": doc.get("document_domain", "knowledge_base"),
                    }
                    for doc, dense_emb, sparse_emb in zip(batch, dense_embeddings, sparse_embeddings)
                ]

                self.milvus_manager.insert(insert_data)
                inserted_count += len(batch)
        except Exception:
            remaining_texts = all_texts[inserted_count:]
            if remaining_texts:
                try:
                    self.embedding_service.increment_remove_documents(remaining_texts)
                except Exception:
                    pass
            raise
