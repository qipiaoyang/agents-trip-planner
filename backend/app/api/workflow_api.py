"""工作流 API 路由"""
import json
import asyncio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from app.models.workflow import (
    WorkflowRunRequest, PatternType,
    CustomWorkflowRunRequest, NodeType
)
from app.agents.workflow.base import Workflow, WorkflowState
from app.agents.workflow.nodes import LLMNode, RouterNode, AggregatorNode, ConditionNode, ToolNode, MCPToolNode
from app.agents.workflow.executor import workflow_executor
from app.agents.workflow.presets import PRESET_WORKFLOWS, PATTERN_METADATA

router = APIRouter(prefix="/workflow", tags=["工作流编排"])


# ── DAG 布局计算 ──────────────────────────────────

def _compute_dag_layout(pattern: str) -> dict:
    """计算工作流DAG的可视化布局（节点坐标）"""
    wf = PRESET_WORKFLOWS.get(pattern)
    if not wf:
        return {"nodes": [], "edges": []}

    # 简单网格布局
    dag = wf.to_dag()
    nodes_out = []
    edges_out = dag["edges"]

    # 按范式类型计算节点位置
    if pattern == "chain":
        # 水平排列
        for i, node in enumerate(dag["nodes"]):
            nodes_out.append({
                **node,
                "x": 80 + i * 220,
                "y": 120,
                "w": 180,
                "h": 60
            })
    elif pattern == "router":
        # 路由节点居中，分支向下
        for i, node in enumerate(dag["nodes"]):
            if node["id"] == "classifier":
                nodes_out.append({**node, "x": 400, "y": 80, "w": 180, "h": 60})
            else:
                idx = i - 1
                nodes_out.append({
                    **node,
                    "x": 80 + idx * 220,
                    "y": 220,
                    "w": 180,
                    "h": 60
                })
    elif pattern in ("debate", "supervisor"):
        # 扇形布局
        center_node = dag["nodes"][0]
        nodes_out.append({**center_node, "x": 400, "y": 80, "w": 180, "h": 60})
        for i, node in enumerate(dag["nodes"][1:-1]):
            nodes_out.append({
                **node,
                "x": 80 + i * 220,
                "y": 220,
                "w": 180,
                "h": 60
            })
        last = dag["nodes"][-1]
        nodes_out.append({**last, "x": 400, "y": 360, "w": 180, "h": 60})
    elif pattern == "reflexion":
        # 循环布局
        for i, node in enumerate(dag["nodes"]):
            if i < 3:
                nodes_out.append({**node, "x": 80 + i * 220, "y": 120, "w": 180, "h": 60})
            else:
                nodes_out.append({**node, "x": 80 + (i-3) * 220, "y": 260, "w": 180, "h": 60})
    elif pattern == "map_reduce":
        for i, node in enumerate(dag["nodes"]):
            nodes_out.append({**node, "x": 120 + i * 220, "y": 160, "w": 180, "h": 60})
    else:
        for i, node in enumerate(dag["nodes"]):
            nodes_out.append({**node, "x": 120 + i * 220, "y": 160, "w": 180, "h": 60})

    # 为边添加标签
    for edge in edges_out:
        if edge.get("condition"):
            edge["label"] = edge["condition"]

    return {"nodes": nodes_out, "edges": edges_out}


# ── API 接口 ──────────────────────────────────────

@router.get("/patterns", summary="获取所有工作流范式")
async def get_patterns():
    """列出六大范式及其元数据"""
    result = []
    for key, meta in PATTERN_METADATA.items():
        dag = _compute_dag_layout(key)
        result.append({
            "pattern": key,
            "name": meta["name"],
            "description": meta["description"],
            "icon": meta["icon"],
            "color": meta["color"],
            "dag": dag
        })
    return {"patterns": result}


@router.get("/dag/{pattern}", summary="获取工作流DAG可视化数据")
async def get_dag(pattern: str):
    """获取指定范式的DAG布局数据"""
    if pattern not in PRESET_WORKFLOWS:
        return {"error": f"未知范式: {pattern}"}
    dag = _compute_dag_layout(pattern)
    meta = PATTERN_METADATA.get(pattern, {})
    return {
        "pattern": pattern,
        "pattern_name": meta.get("name", ""),
        "description": meta.get("description", ""),
        "nodes": dag["nodes"],
        "edges": dag["edges"]
    }


@router.post("/run", summary="执行工作流")
async def run_workflow(req: WorkflowRunRequest):
    """执行指定范式的工作流"""
    pattern = req.pattern.value
    wf = PRESET_WORKFLOWS.get(pattern)
    if not wf:
        return {"error": f"未知范式: {pattern}"}

    result = await workflow_executor.run(
        workflow=wf,
        input_text=req.input,
        params=req.params,
        session_id=req.session_id,
    )
    return result.model_dump()


@router.get("/history", summary="获取执行历史")
async def get_history(limit: int = 20):
    """获取工作流执行历史"""
    return {"history": workflow_executor.get_history(limit)}


# ── 自定义工作流（前端拖拽编排后执行） ──────────────

def _build_workflow_from_dag(req: CustomWorkflowRunRequest) -> Workflow:
    """将前端 DAG 数据转换为可执行的 Workflow 对象"""
    wf = Workflow("custom", "自定义工作流")
    wf.max_iterations = req.max_iterations

    # 根据边自动计算依赖
    dep_map: dict[str, list[str]] = {}
    for edge in req.edges:
        dep_map.setdefault(edge.target, []).append(edge.source)

    # 创建节点
    for node_data in req.nodes:
        deps = node_data.dependencies or dep_map.get(node_data.id, [])
        common = {
            "node_id": node_data.id,
            "name": node_data.name,
            "prompt": node_data.prompt,
        }
        if node_data.node_type == NodeType.LLM:
            node = LLMNode(**common, system_prompt=node_data.config.get("system_prompt", "你是一个专业的A股市场分析助手。"))
        elif node_data.node_type == NodeType.ROUTER:
            routes = node_data.config.get("routes", {})
            node = RouterNode(**common, routes=routes)
        elif node_data.node_type == NodeType.AGGREGATOR:
            node = AggregatorNode(**common, dependencies=deps)
        elif node_data.node_type == NodeType.CONDITION:
            cond_desc = node_data.config.get("condition_desc", node_data.prompt)
            node = ConditionNode(**common, condition_desc=cond_desc)
        elif node_data.node_type == NodeType.TOOL:
            # 工具节点无实际工具函数时使用占位
            node = ToolNode(**common, tool_fn=lambda s: s.get_last_output())
        elif node_data.node_type.value == "mcp_tool":
            # MCP 工具节点
            tool_name = node_data.config.get("tool_name", "")
            tool_args = node_data.config.get("tool_args", {})
            extract_from_input = node_data.config.get("extract_from_input", False)
            mcp_base_url = node_data.config.get("mcp_base_url", "")
            use_remote = node_data.config.get("use_remote", False)
            node = MCPToolNode(
                **common,
                tool_name=tool_name,
                tool_args=tool_args,
                extract_from_input=extract_from_input,
                mcp_base_url=mcp_base_url,
            )
            node.use_remote = use_remote
        else:
            node = LLMNode(**common)

        node.dependencies = deps
        wf.add_node(node)

    # 创建边
    for edge in req.edges:
        wf.add_edge(edge.source, edge.target, edge.condition)

    # 确定入口和出口节点
    all_targets = {e.target for e in req.edges}
    all_sources = {e.source for e in req.edges}

    if req.entry_node and req.entry_node in wf.nodes:
        wf.entry_node = req.entry_node
    else:
        # 入口：没有入边的节点
        entry_candidates = [n for n in wf.nodes if n not in all_targets]
        wf.entry_node = entry_candidates[0] if entry_candidates else (list(wf.nodes.keys())[0] if wf.nodes else "")

    if req.exit_node and req.exit_node in wf.nodes:
        wf.exit_node = req.exit_node
    else:
        # 出口：没有出边的节点
        exit_candidates = [n for n in wf.nodes if n not in all_sources]
        wf.exit_node = exit_candidates[0] if exit_candidates else (list(wf.nodes.keys())[-1] if wf.nodes else "")

    return wf


@router.post("/run/custom", summary="执行自定义工作流")
async def run_custom_workflow(req: CustomWorkflowRunRequest):
    """执行前端拖拽编排的自定义工作流"""
    if not req.nodes:
        return {"error": "工作流节点为空"}

    wf = _build_workflow_from_dag(req)
    if not wf.entry_node or not wf.exit_node:
        return {"error": "无法确定入口/出口节点"}

    result = await workflow_executor.run(
        workflow=wf,
        input_text=req.input,
        session_id=req.session_id,
    )
    return result.model_dump()


@router.post("/run/stream", summary="流式执行工作流 (SSE)")
async def stream_workflow(req: CustomWorkflowRunRequest):
    """SSE 流式推送工作流执行过程，实时返回节点状态"""
    import threading
    import queue

    q: queue.Queue = queue.Queue()

    def _emit(event: str, data: dict):
        q.put((event, data))

    def runner():
        import asyncio

        async def _work():
            try:
                wf = _build_workflow_from_dag(req)
                if not wf.entry_node or not wf.exit_node:
                    _emit("error", {"message": "无法确定入口/出口节点"})
                    return

                async def _cb(event: str, data: dict):
                    _emit(event, data)

                await workflow_executor.run(
                    workflow=wf,
                    input_text=req.input,
                    event_callback=_cb,
                    session_id=req.session_id,
                )
            except Exception as e:
                _emit("error", {"message": str(e)})

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(_work())
        finally:
            loop.close()

    def gen():
        t = threading.Thread(target=runner, daemon=True)
        t.start()

        while True:
            try:
                item = q.get(timeout=30.0)
            except queue.Empty:
                yield ": ping\n\n"
                continue

            event, data = item
            payload = json.dumps(data, ensure_ascii=False, default=str)
            yield f"event: {event}\ndata: {payload}\n\n"
            if event in ("done", "error"):
                break

        t.join(timeout=2.0)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "Content-Encoding": "identity",
        }
    )