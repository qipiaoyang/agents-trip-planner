"""记忆管理 API 路由"""
from fastapi import APIRouter, HTTPException
from app.models.memory import MemoryCreateRequest, MemoryQueryRequest, MemoryResponse
from app.services.memory_service import memory_service

router = APIRouter(prefix="/memory", tags=["记忆系统"])


@router.post("/short-term", summary="添加短期记忆")
async def add_short_term(session_id: str, role: str, content: str, agent_id: str = "default"):
    """添加一条短期记忆（对话消息）"""
    msg = memory_service.add_short_term(session_id, role, content, agent_id)
    return {"success": True, "message": msg}


@router.get("/short-term/{session_id}", summary="获取短期记忆")
async def get_short_term(session_id: str):
    """获取指定会话的短期记忆"""
    messages = memory_service.get_short_term(session_id)
    return {"session_id": session_id, "messages": messages, "count": len(messages)}


@router.delete("/short-term/{session_id}", summary="清除短期记忆")
async def clear_short_term(session_id: str):
    """清除指定会话的短期记忆"""
    count = memory_service.clear_short_term(session_id)
    return {"success": True, "cleared": count}


@router.post("/long-term", summary="添加长期记忆")
async def add_long_term(req: MemoryCreateRequest):
    """添加长期记忆（向量化存储）"""
    memory_id = memory_service.add_long_term(
        content=req.content,
        session_id=req.session_id,
        agent_id=req.agent_id,
        metadata=req.metadata
    )
    return {"success": True, "memory_id": memory_id}


@router.post("/long-term/search", summary="检索长期记忆")
async def search_long_term(req: MemoryQueryRequest):
    """向量相似度检索长期记忆"""
    results = memory_service.search_long_term(
        query=req.query,
        session_id=req.session_id,
        agent_id=req.agent_id,
        top_k=req.top_k
    )
    return {"results": [r.model_dump() for r in results], "count": len(results)}


@router.get("/context/{session_id}", summary="获取组装上下文")
async def build_context(session_id: str, query: str, agent_id: str = "default"):
    """组装完整上下文（短期+长期记忆）"""
    context = memory_service.build_context(session_id, query, agent_id)
    return {"context": context}


@router.get("/working/{session_id}", summary="获取工作记忆")
async def get_working(session_id: str, key: str = None):
    """获取工作记忆"""
    value = memory_service.get_working(session_id, key)
    return {"session_id": session_id, "key": key, "value": value}


@router.post("/working/{session_id}", summary="设置工作记忆")
async def set_working(session_id: str, key: str, value: str):
    """设置工作记忆"""
    memory_service.set_working(session_id, key, value)
    return {"success": True, "session_id": session_id, "key": key}