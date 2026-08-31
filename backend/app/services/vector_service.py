"""向量数据库服务 - 基于 ChromaDB"""
import os
import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions
from app.config import config


# ChromaDB 默认嵌入模型 (all-MiniLM-L6-v2, 384维, 本地运行无需外部 API)
_default_ef = embedding_functions.DefaultEmbeddingFunction()


class VectorService:
    """向量数据库服务，提供存储和检索功能"""

    def __init__(self):
        os.makedirs(config.CHROMA_PERSIST_DIR, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=config.CHROMA_PERSIST_DIR,
            settings=Settings(anonymized_telemetry=False)
        )
        # 股票数据集合（使用默认嵌入模型）
        self.stock_collection = self.client.get_or_create_collection(
            name=config.CHROMA_COLLECTION_STOCK,
            embedding_function=_default_ef,
            metadata={"hnsw:space": "cosine"}
        )
        # 智能体记忆集合
        self.memory_collection = self.client.get_or_create_collection(
            name=config.CHROMA_COLLECTION_MEMORY,
            embedding_function=_default_ef,
            metadata={"hnsw:space": "cosine"}
        )

    def add_stock_data(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
        embeddings: list[list[float]] = None
    ) -> int:
        """存入股票数据"""
        self.stock_collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )
        return len(ids)

    def search_stock_data(
        self,
        query: str,
        where: dict = None,
        top_k: int = 5
    ) -> list[dict]:
        """检索股票数据"""
        results = self.stock_collection.query(
            query_texts=[query],
            n_results=top_k,
            where=where
        )
        return self._format_results(results)

    def add_memory(
        self,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict],
        embeddings: list[list[float]] = None
    ) -> int:
        """存入记忆数据"""
        self.memory_collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
        )
        return len(ids)

    def search_memory(
        self,
        query: str,
        where: dict = None,
        top_k: int = 5
    ) -> list[dict]:
        """检索记忆"""
        results = self.memory_collection.query(
            query_texts=[query],
            n_results=top_k,
            where=where
        )
        return self._format_results(results)

    def _format_results(self, results: dict) -> list[dict]:
        """格式化 ChromaDB 返回结果"""
        formatted = []
        if not results["ids"] or not results["ids"][0]:
            return formatted
        for i in range(len(results["ids"][0])):
            formatted.append({
                "id": results["ids"][0][i],
                "content": results["documents"][0][i],
                "metadata": results["metadatas"][0][i],
                "score": 1 - results["distances"][0][i]  # 距离转相似度
            })
        return formatted

    def get_collection_stats(self) -> dict:
        """获取集合统计信息"""
        return {
            "stock_data_count": self.stock_collection.count(),
            "memory_count": self.memory_collection.count()
        }


vector_service = VectorService()