"""LangGraph Harness API 路由

提供标准化的 Agent API，兼容 LangGraph Platform 规范。

接口规范：
- GET /harness/info - 获取 Agent 信息
- POST /harness/run - 运行 Agent（同步）
- POST /harness/stream - 流式运行 Agent
- POST /harness/batch - 批量运行 Agent
"""
import time
import uuid
from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional, List, Dict, Any
from app.harness import stock_analysis_agent, preset_agents, get_agent_info, run_agent
from app.utils.disaster_recovery import disaster_recovery

router = APIRouter(prefix="/harness", tags=["LangGraph Harness"])


class AgentInfoResponse(BaseModel):
    """Agent 信息响应"""
    name: str
    description: str
    patterns: List[str]


class RunRequest(BaseModel):
    """运行 Agent 请求"""
    pattern: str = "stock_analysis"
    input: str
    session_id: Optional[str] = None


class RunResponse(BaseModel):
    """运行 Agent 响应"""
    run_id: str
    output: str
    latency_ms: float


class StreamResponse(BaseModel):
    """流式响应"""
    event: str
    data: Dict[str, Any]


class BatchRequest(BaseModel):
    """批量运行请求"""
    items: List[Dict[str, str]]


class BatchResponse(BaseModel):
    """批量运行响应"""
    results: List[Dict[str, Any]]


@router.get("/info", summary="获取 Agent 信息")
async def get_info():
    """获取 Agent 的元信息，包括支持的模式列表"""
    return AgentInfoResponse(**get_agent_info())


@router.post("/run", summary="运行 Agent（同步）")
async def run(req: RunRequest):
    """同步运行指定的 Agent，返回最终结果"""
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    t0 = time.time()

    if req.session_id is None:
        req.session_id = f"session_{uuid.uuid4().hex[:12]}"

    if req.pattern in preset_agents:
        result = await run_agent(req.pattern, req.input, req.session_id)
        latency = (time.time() - t0) * 1000
        return RunResponse(
            run_id=run_id,
            output=result.get("final_output", ""),
            latency_ms=round(latency, 1),
        )
    else:
        return {"error": f"Unknown pattern: {req.pattern}", "available_patterns": list(preset_agents.keys())}


@router.post("/stream", summary="流式运行 Agent")
async def stream(req: RunRequest):
    """流式运行 Agent，实时返回节点执行状态"""
    import asyncio
    from fastapi.responses import StreamingResponse

    run_id = f"run_{uuid.uuid4().hex[:12]}"
    t0 = time.time()

    if req.session_id is None:
        req.session_id = f"session_{uuid.uuid4().hex[:12]}"

    async def event_generator():
        if req.pattern in preset_agents:
            graph = preset_agents[req.pattern]
            
            initial_state = {
                "input_text": req.input,
                "outputs": {},
                "metadata": {},
                "errors": [],
                "current_iteration": 0,
                "session_id": req.session_id,
            }

            async for event in graph.astream(initial_state, stream_mode="values"):
                if isinstance(event, dict):
                    outputs = event.get("outputs", {})
                    for nid, output in outputs.items():
                        yield f"data: {{'event': 'node_end', 'node_id': '{nid}', 'output': '{output[:200]}'}}\n\n"

            latency = (time.time() - t0) * 1000
            yield f"data: {{'event': 'done', 'run_id': '{run_id}', 'latency_ms': {latency}}}\n\n"
        else:
            yield f"data: {{'event': 'error', 'message': 'Unknown pattern: {req.pattern}'}}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/batch", summary="批量运行 Agent")
async def batch(req: BatchRequest):
    """批量运行多个 Agent 请求"""
    results = []
    for item in req.items:
        pattern = item.get("pattern", "stock_analysis")
        input_text = item.get("input", "")
        session_id = item.get("session_id", f"session_{uuid.uuid4().hex[:12]}")

        if pattern in preset_agents:
            result = await run_agent(pattern, input_text, session_id)
            results.append({
                "input": input_text,
                "output": result.get("final_output", ""),
                "success": True,
            })
        else:
            results.append({
                "input": input_text,
                "error": f"Unknown pattern: {pattern}",
                "success": False,
            })

    return BatchResponse(results=results)


@router.get("/patterns", summary="获取支持的模式列表")
async def get_patterns():
    """获取所有可用的工作流模式"""
    return {"patterns": list(preset_agents.keys())}


@router.get("/status", summary="获取容灾系统状态")
async def get_status():
    """获取容灾系统状态，包括后端健康状态和熔断器状态"""
    return disaster_recovery.get_status()


@router.post("/health-check", summary="执行健康检查")
async def health_check():
    """执行所有后端的健康检查"""
    await disaster_recovery.health_check()
    return {"message": "Health check completed", "status": disaster_recovery.get_status()}
