"""智能体 API 路由"""
import time
import uuid
from fastapi import APIRouter
from pydantic import BaseModel
from openai import OpenAI
from app.config import config
from app.agents.analysis_agent import analysis_agent
from app.agents.memory_agent import memory_agent
from app.services.memory_service import memory_service
from app.utils.disaster_recovery import disaster_recovery
from app.utils.logger_utils import agent_logger, request_logger
from app.utils.agent_tracer import agent_tracer

router = APIRouter(prefix="/agent", tags=["智能体"])


class AnalysisRequest(BaseModel):
    query: str
    session_id: str = "default"
    date: str = None


class ArchiveRequest(BaseModel):
    session_id: str
    agent_id: str = "default"


class ChatRequest(BaseModel):
    message: str
    history: list[dict] = []
    session_id: str = "default"


class ChatResponse(BaseModel):
    reply: str
    latency_ms: float
    backend: str = "unknown"


@router.post("/chat", summary="基础对话")
async def chat(req: ChatRequest):
    """与 LLM 进行基础对话（接入记忆系统+容灾机制+日志追踪）"""
    t0 = time.time()
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    session_id = req.session_id

    request_logger.info(f"Chat request received", **{
        "request_id": request_id,
        "session_id": session_id,
        "message_length": len(req.message),
        "history_length": len(req.history),
    })

    agent_logger.log_input(req.message, session_id=session_id, request_id=request_id)

    trace = agent_tracer.start_trace(
        request_id=request_id,
        session_id=session_id,
        input_text=req.message,
    )

    memory_context = memory_service.build_context(session_id, req.message)

    system_content = "你是一个专业的A股市场分析助手，请用中文回答。"
    if memory_context:
        system_content += f"\n\n## 历史记忆\n{memory_context}"
        agent_logger.log_context("memory", memory_context[:500], source="memory_service")

    messages = [{"role": "system", "content": system_content}]
    messages.extend(req.history)
    messages.append({"role": "user", "content": req.message})

    async def call_llm(backend):
        client = OpenAI(
            api_key=backend.api_key,
            base_url=backend.base_url
        )
        return client.chat.completions.create(
            model=backend.model,
            messages=messages,
            max_tokens=2000
        )

    fallback_response = disaster_recovery.generate_fallback_response(req.message)
    
    try:
        result = await disaster_recovery.try_backends(
            call_llm,
            fallback_response=fallback_response
        )
        if isinstance(result, tuple) and len(result) == 2:
            resp, backend_name = result
        else:
            resp = result
            backend_name = "unknown"
        
        if isinstance(resp, str):
            reply = resp
        else:
            reply = resp.choices[0].message.content
            if "</think>" in reply:
                reply = reply.split("</think>")[-1].strip()
        
        request_logger.info(f"Chat request completed", **{
            "request_id": request_id,
            "backend": backend_name,
            "reply_length": len(reply),
        })
    except Exception as e:
        request_logger.error(f"Chat request failed", **{
            "request_id": request_id,
            "error": str(e),
        })
        reply = fallback_response
        backend_name = "fallback"

    try:
        memory_service.add_short_term(session_id, "user", req.message)
        memory_service.add_short_term(session_id, "assistant", reply)
    except Exception as e:
        request_logger.warning(f"Failed to save memory", **{
            "request_id": request_id,
            "error": str(e),
        })

    agent_logger.log_output(reply, session_id=session_id, request_id=request_id)

    agent_tracer.finish_trace(
        trace_id=trace.trace_id,
        final_output=reply,
        context=memory_context,
    )

    latency = (time.time() - t0) * 1000
    return ChatResponse(reply=reply, latency_ms=round(latency, 1), backend=backend_name)


@router.post("/analyze", summary="RAG 分析问答")
async def analyze(req: AnalysisRequest):
    """基于开盘啦数据的 RAG 问答"""
    result = analysis_agent.answer(
        query=req.query,
        session_id=req.session_id,
        date=req.date
    )
    return result


@router.post("/memory/archive", summary="自动归档记忆")
async def auto_archive(req: ArchiveRequest):
    """触发记忆自动归档"""
    result = memory_agent.auto_archive(req.session_id, req.agent_id)
    return {"message": result}