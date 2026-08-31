"""记忆系统服务 - 三层记忆模型：短期/工作/长期"""
import uuid
from datetime import datetime
from collections import defaultdict
from typing import Optional
from app.config import config
from app.models.memory import MemoryType, MemoryResponse
from app.services.vector_service import vector_service


class MemoryService:
    """三层记忆管理服务"""

    def __init__(self):
        # 短期记忆：内存字典，按 session_id 分组
        # {session_id: [{role, content, timestamp}, ...]}
        self.short_term: dict[str, list[dict]] = defaultdict(list)
        # 工作记忆：任务状态缓存
        self.working: dict[str, dict] = {}

    # ── 短期记忆 ──────────────────────────────────────

    def add_short_term(
        self,
        session_id: str,
        role: str,
        content: str,
        agent_id: str = "default"
    ) -> dict:
        """添加短期记忆（当前对话上下文）"""
        message = {
            "role": role,
            "content": content,
            "agent_id": agent_id,
            "timestamp": datetime.now().isoformat()
        }
        self.short_term[session_id].append(message)

        # 超过最大轮数时，触发长期记忆归档
        if len(self.short_term[session_id]) >= config.LONG_TERM_SUMMARY_THRESHOLD:
            self._archive_to_long_term(session_id, agent_id)

        return message

    def get_short_term(self, session_id: str) -> list[dict]:
        """获取短期记忆（最近对话）"""
        messages = self.short_term.get(session_id, [])
        # 只返回最近 N 条
        max_msgs = config.SHORT_TERM_MAX_MESSAGES
        if len(messages) > max_msgs:
            return messages[-max_msgs:]
        return list(messages)

    def clear_short_term(self, session_id: str) -> int:
        """清除指定会话的短期记忆"""
        count = len(self.short_term.get(session_id, []))
        self.short_term.pop(session_id, None)
        return count

    # ── 工作记忆 ──────────────────────────────────────

    def set_working(self, session_id: str, key: str, value: any) -> None:
        """设置工作记忆（任务状态、中间变量）"""
        if session_id not in self.working:
            self.working[session_id] = {}
        self.working[session_id][key] = {
            "value": value,
            "updated_at": datetime.now().isoformat()
        }

    def get_working(self, session_id: str, key: str = None) -> any:
        """获取工作记忆"""
        data = self.working.get(session_id, {})
        if key:
            return data.get(key, {}).get("value")
        return {k: v["value"] for k, v in data.items()}

    def clear_working(self, session_id: str) -> None:
        """清除工作记忆"""
        self.working.pop(session_id, None)

    # ── 长期记忆 ──────────────────────────────────────

    def add_long_term(
        self,
        content: str,
        session_id: str,
        agent_id: str = "default",
        metadata: dict = None
    ) -> str:
        """添加长期记忆（向量化存入 ChromaDB）"""
        memory_id = f"mem_{agent_id}_{uuid.uuid4().hex[:12]}"
        meta = {
            "session_id": session_id,
            "agent_id": agent_id,
            "memory_type": MemoryType.LONG_TERM.value,
            "created_at": datetime.now().isoformat(),
            **(metadata or {})
        }
        vector_service.add_memory(
            ids=[memory_id],
            documents=[content],
            metadatas=[meta]
        )
        return memory_id

    def search_long_term(
        self,
        query: str,
        session_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        top_k: int = None
    ) -> list[MemoryResponse]:
        """检索长期记忆（向量相似度搜索）"""
        conditions = [{"memory_type": MemoryType.LONG_TERM.value}]
        if session_id:
            conditions.append({"session_id": session_id})
        if agent_id:
            conditions.append({"agent_id": agent_id})
        where = conditions[0] if len(conditions) == 1 else {"$and": conditions}

        results = vector_service.search_memory(
            query=query,
            where=where,
            top_k=top_k or config.MEMORY_RETRIEVAL_TOP_K
        )
        return [
            MemoryResponse(
                id=r["id"],
                content=r["content"],
                summary=str(r["metadata"].get("summary")) if r["metadata"].get("summary") is not None else None,
                metadata=r["metadata"],
                score=r["score"],
                created_at=datetime.fromisoformat(
                    r["metadata"].get("created_at", datetime.now().isoformat())
                )
            )
            for r in results
        ]

    # ── 记忆归档 ──────────────────────────────────────

    def _archive_to_long_term(self, session_id: str, agent_id: str) -> None:
        """将短期记忆归档为长期记忆摘要"""
        messages = self.short_term.get(session_id, [])
        if not messages:
            return

        # 拼接对话文本作为摘要存入
        summary_text = "\n".join(
            f"[{m['role']}] {m['content']}" for m in messages
        )
        self.add_long_term(
            content=summary_text,
            session_id=session_id,
            agent_id=agent_id,
            metadata={"summary": True, "archived_from": "short_term"}
        )

    # ── 上下文组装 ────────────────────────────────────

    def build_context(self, session_id: str, query: str, agent_id: str = "default") -> str:
        """组装完整上下文：短期记忆 + 长期记忆检索"""
        # 1. 获取短期记忆
        short_term_msgs = self.get_short_term(session_id)
        short_term_text = "\n".join(
            f"[{m['role']}] {m['content']}" for m in short_term_msgs
        )

        # 2. 检索长期记忆
        long_term_results = self.search_long_term(query, session_id, agent_id)
        long_term_text = "\n".join(
            f"- {r.content[:200]}" for r in long_term_results
        )

        # 3. 拼装上下文
        context_parts = []
        if long_term_text:
            context_parts.append(f"## 相关历史记忆\n{long_term_text}")
        if short_term_text:
            context_parts.append(f"## 当前对话上下文\n{short_term_text}")

        return "\n\n".join(context_parts) if context_parts else ""


memory_service = MemoryService()