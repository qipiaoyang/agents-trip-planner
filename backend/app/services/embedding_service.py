"""嵌入模型服务 - 使用 ChromaDB 内置嵌入模型（all-MiniLM-L6-v2，无需外部 API）"""
from chromadb.utils import embedding_functions


class EmbeddingService:
    """嵌入服务：使用 ChromaDB 默认嵌入模型 (all-MiniLM-L6-v2, 384维)"""

    def __init__(self):
        self._ef = embedding_functions.DefaultEmbeddingFunction()

    def embed(self, text: str) -> list[float]:
        """将单条文本转换为向量"""
        result = self._ef([text])
        return result[0]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量文本向量化"""
        if not texts:
            return []
        return self._ef(texts)


embedding_service = EmbeddingService()
