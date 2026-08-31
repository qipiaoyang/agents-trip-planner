"""LangGraph 适配器 - 将 DAG JSON 转换为 LangGraph StateGraph

设计原则：
1. 保持前端拖拽编排和数据库持久化不变（DAG JSON格式不变）
2. 只替换后端执行引擎为 LangGraph
3. 通过适配器层实现 DAG → LangGraph 的翻译
4. 保留所有原有功能：RAG检索、MCP工具调用、条件路由、反思循环
"""
import asyncio
import re
import json
import time
from typing import TypedDict, Dict, Any, List, Optional, Callable
from openai import OpenAI
from langgraph.graph import StateGraph, END
from langgraph.graph.state import CompiledStateGraph

from app.config import config
from app.services.vector_service import vector_service
from app.services.mcp_service import mcp_server
from app.services.memory_service import memory_service
from app.utils.disaster_recovery import disaster_recovery
from app.utils.logger_utils import agent_logger, workflow_logger, llm_logger, rag_logger
from app.utils.agent_tracer import agent_tracer


# ── LangGraph State 定义 ──

class WorkflowState(TypedDict):
    """LangGraph 工作流状态"""
    input_text: str
    outputs: Dict[str, Any]
    metadata: Dict[str, Any]
    errors: List[dict]
    current_iteration: int
    session_id: str


# ── 核心节点函数 ──

# LLM 客户端单例
_llm_client = None


def _get_llm_client():
    global _llm_client
    if _llm_client is None:
        _llm_client = OpenAI(
            api_key=config.DEEPSEEK_API_KEY,
            base_url=config.DEEPSEEK_API_BASE
        )
    return _llm_client


def _strip_think(text: str) -> str:
    """过滤 DeepSeek R1 的思考标签"""
    if not text:
        return ""
    import re
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    if "</think>" in text:
        text = text.split("</think>")[-1]
    return text.strip()


def _retrieve_rag_context(user_input: str) -> str:
    """RAG 检索：从用户输入中提取股票代码，精确查询向量库

    策略：
    1. 从输入中提取6位股票代码。如果提取到，对每个代码用 where 条件精确查询。
    2. 如果精确查询没有结果，回退到语义检索（用用户输入作为查询）。
    3. 如果语义检索也没有结果，返回提示信息。
    """
    if not user_input:
        return ""

    codes = re.findall(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|68\d{4}|88\d{4})(?!\d)", user_input)
    codes = list(dict.fromkeys(codes))

    retrieved = []
    if codes:
        for code in codes:
            try:
                hits = vector_service.search_stock_data(
                    "资金流向", where={"stock_code": code}, top_k=5
                )
                retrieved.extend(hits)
            except Exception as e:
                retrieved.append({
                    "content": f"[查询 {code} 失败: {e}]",
                    "metadata": {},
                    "score": 0.0,
                    "id": ""
                })

        if not retrieved:
            try:
                retrieved = vector_service.search_stock_data(user_input, top_k=5)
            except Exception as e:
                return f"[向量检索失败: {e}]"
    else:
        try:
            retrieved = vector_service.search_stock_data(user_input, top_k=5)
        except Exception as e:
            return f"[向量检索失败: {e}]"

    if not retrieved:
        return "[未检索到相关数据]。提示：如果查询的股票未出现在当日龙虎榜中，可能无法获取资金流向数据。"

    lines = []
    for i, r in enumerate(retrieved, 1):
        doc = r.get("content", "") or ""
        meta = r.get("metadata", {}) or {}
        score = r.get("score", 0.0)
        stock_code = meta.get("stock_code", "")
        stock_name = meta.get("stock_name", "")
        date = meta.get("date", "")
        header = f"[{i}] "
        if stock_code:
            header += f"{stock_code} {stock_name} "
        if date:
            header += f"({date}) "
        header += f"相似度={score:.3f}"
        lines.append(f"{header}\n{doc}")
    return "\n\n".join(lines)


def create_llm_node(node_id: str, prompt: str = "", system_prompt: str = "", max_tokens: int = 2000):
    """创建 LLM 节点函数（带重试、容灾、日志和轨迹追踪）"""
    from openai import OpenAI
    
    async def llm_node(state: WorkflowState) -> WorkflowState:
        outputs = state.get("outputs", {})
        user_input = outputs.get(list(outputs.keys())[-1]) if outputs else state.get("input_text", "")
        session_id = state.get("session_id", "default")
        trace_id = state.get("trace_id")

        llm_logger.info(f"LLM node executing: {node_id}", **{
            "node_id": node_id,
            "session_id": session_id,
            "input_length": len(user_input),
        })

        if trace_id:
            agent_tracer.add_step(
                trace_id=trace_id,
                step_type="llm_call",
                input=user_input[:500],
                context={"node_id": node_id, "prompt": prompt[:200]},
            )

        full_prompt = prompt
        all_context = []

        rag_context = _retrieve_rag_context(user_input)
        if rag_context:
            full_prompt += f"\n\n## 检索到的数据（来自向量库）\n{rag_context}"
            all_context.append(rag_context)
            rag_logger.info(f"RAG context loaded for node {node_id}", **{
                "node_id": node_id,
                "context_length": len(rag_context),
            })

        try:
            memory_context = memory_service.build_context(session_id, user_input)
            if memory_context:
                full_prompt += f"\n\n## 历史记忆\n{memory_context}"
                all_context.append(memory_context)
        except Exception as e:
            agent_logger.log_error(e, f"memory retrieval for {node_id}")

        context_chain = "\n\n".join([f"[{nid}] {out}" for nid, out in outputs.items() if out])
        if context_chain:
            full_prompt += f"\n\n## 上游上下文\n{context_chain}"
            all_context.append(context_chain)
        full_prompt += f"\n\n## 当前输入\n{user_input}"

        async def call_llm(backend):
            client = OpenAI(
                api_key=backend.api_key,
                base_url=backend.base_url
            )
            return client.chat.completions.create(
                model=backend.model,
                messages=[
                    {"role": "system", "content": system_prompt or "你是一个专业的A股市场分析助手。"},
                    {"role": "user", "content": full_prompt}
                ],
                max_tokens=max_tokens
            )

        fallback_response = disaster_recovery.generate_fallback_response(user_input)
        
        try:
            resp, backend_name = await disaster_recovery.try_backends(
                call_llm,
                fallback_response=fallback_response
            )
            
            if isinstance(resp, str):
                result = resp
            else:
                result = _strip_think(resp.choices[0].message.content)
            
            llm_logger.info(f"LLM call successful via backend: {backend_name}", **{
                "node_id": node_id,
                "backend": backend_name,
                "output_length": len(result),
            })
        except Exception as e:
            result = fallback_response
            llm_logger.error(f"LLM call failed, using fallback", **{
                "node_id": node_id,
                "error": str(e),
            })

        try:
            memory_service.add_short_term(session_id, "user", user_input)
            memory_service.add_short_term(session_id, "assistant", result)
        except Exception as e:
            agent_logger.log_error(e, f"memory save for {node_id}")

        combined_context = "\n".join(all_context)
        agent_logger.log_output(result, session_id=session_id)

        if trace_id:
            agent_tracer.add_step(
                trace_id=trace_id,
                step_type="llm_output",
                output=result[:500],
                context={
                    "node_id": node_id,
                    "backend": backend_name,
                    "context_length": len(combined_context),
                },
            )

        new_outputs = dict(outputs)
        new_outputs[node_id] = result

        new_metadata = dict(state.get("metadata", {}))
        if not isinstance(resp, str) and hasattr(resp, "usage") and resp.usage:
            new_metadata[f"{node_id}_tokens"] = resp.usage.total_tokens

        return {
            **state,
            "outputs": new_outputs,
            "metadata": new_metadata,
        }
    llm_node.__name__ = node_id
    return llm_node


def create_mcp_node(node_id: str, tool_name: str, tool_args: dict = None, extract_from_input: bool = False):
    """创建 MCP 工具节点函数"""
    async def mcp_node(state: WorkflowState) -> WorkflowState:
        outputs = state.get("outputs", {})
        user_input = outputs.get(list(outputs.keys())[-1]) if outputs else state.get("input_text", "")

        # 校验工具名称
        if not tool_name or not tool_name.strip():
            new_outputs = dict(outputs)
            new_outputs[node_id] = "[MCP工具调用失败] 未配置工具名称，请在节点配置中选择工具。"
            return {**state, "outputs": new_outputs}

        args = dict(tool_args or {})

        if extract_from_input:
            extracted = _extract_args_with_llm(user_input, tool_name)
            if extracted:
                args.update(extracted)

        result = mcp_server.call_tool(tool_name, args)

        new_outputs = dict(outputs)
        if result.get("isError"):
            text = "\n".join([c.get("text", "") for c in result.get("content", [])])
            new_outputs[node_id] = f"[MCP工具调用失败] {text}"
        else:
            text = "\n".join([c.get("text", "") for c in result.get("content", [])])
            new_outputs[node_id] = text

        return {
            **state,
            "outputs": new_outputs,
        }
    mcp_node.__name__ = node_id
    return mcp_node


def _extract_args_with_llm(user_input: str, tool_name: str) -> dict:
    """用 LLM 从用户输入中提取工具参数"""
    try:
        tools_data = mcp_server.list_tools()
        tool_info = next((t for t in tools_data if t["name"] == tool_name), None)
        if not tool_info:
            return {}
        schema = tool_info.get("inputSchema", {})
    except Exception:
        return {}

    client = _get_llm_client()
    schema_str = json.dumps(schema, ensure_ascii=False, indent=2)
    prompt = f"""请从以下用户输入中提取调用工具「{tool_name}」所需的参数。

## 工具参数Schema
{schema_str}

## 用户输入
{user_input}

## 输出要求
只输出JSON格式的参数字典，不要其他内容。"""

    try:
        resp = client.chat.completions.create(
            model=config.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": "你是参数提取助手，只输出JSON。"},
                {"role": "user", "content": prompt}
            ],
            max_tokens=500,
            temperature=0,
        )
        text = _strip_think(resp.choices[0].message.content).strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()
        return json.loads(text)
    except Exception:
        return {}


def create_router_node(node_id: str, routes: dict, prompt: str = ""):
    """创建路由节点函数"""
    async def router_node(state: WorkflowState) -> WorkflowState:
        client = _get_llm_client()
        outputs = state.get("outputs", {})
        user_input = outputs.get(list(outputs.keys())[-1]) if outputs else state.get("input_text", "")
        route_keys = list(routes.keys())

        prompt_text = prompt or f"""请分析以下问题，判断它属于哪个类别。
可选类别: {route_keys}

用户输入: {user_input}

只输出类别名称，不要其他内容。"""

        resp = client.chat.completions.create(
            model=config.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": "你是分类助手，只输出类别名称。"},
                {"role": "user", "content": prompt_text}
            ],
            max_tokens=500
        )
        route_label = _strip_think(resp.choices[0].message.content)

        matched = None
        for key in route_keys:
            if key in route_label or route_label in key:
                matched = key
                break
        if not matched:
            matched = route_keys[0]

        new_outputs = dict(outputs)
        new_outputs[node_id] = {"route": matched, "target": routes[matched]}

        return {
            **state,
            "outputs": new_outputs,
        }
    router_node.__name__ = node_id
    return router_node


def create_condition_node(node_id: str, condition_desc: str = ""):
    """创建条件节点函数"""
    async def condition_node(state: WorkflowState) -> WorkflowState:
        client = _get_llm_client()
        outputs = state.get("outputs", {})
        last_output = outputs.get(list(outputs.keys())[-1]) if outputs else ""

        prompt_text = f"""请评估以下内容是否满足条件。

## 评估条件
{condition_desc}

## 待评估内容
{last_output}

满足条件输出 pass，不满足输出 fail。只输出一个词。"""

        resp = client.chat.completions.create(
            model=config.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": "你是评估助手，只输出 pass 或 fail。"},
                {"role": "user", "content": prompt_text}
            ],
            max_tokens=500
        )
        result = _strip_think(resp.choices[0].message.content).strip().lower()
        result = "pass" if "pass" in result else "fail"

        new_outputs = dict(outputs)
        new_outputs[node_id] = result

        return {
            **state,
            "outputs": new_outputs,
        }
    condition_node.__name__ = node_id
    return condition_node


def create_aggregator_node(node_id: str, prompt: str = ""):
    """创建聚合节点函数"""
    async def aggregator_node(state: WorkflowState) -> WorkflowState:
        client = _get_llm_client()
        outputs = state.get("outputs", {})

        inputs = []
        for nid, out in outputs.items():
            if out:
                inputs.append(f"## {nid}\n{out}")

        if not inputs:
            new_outputs = dict(outputs)
            new_outputs[node_id] = "无可聚合数据"
            return {**state, "outputs": new_outputs}

        combined = "\n\n".join(inputs)
        prompt_text = prompt or f"请综合以下多个分析结果，给出统一的结论：\n\n{combined}"

        resp = client.chat.completions.create(
            model=config.DEEPSEEK_MODEL,
            messages=[
                {"role": "system", "content": "你是综合分析助手，请整合多方面信息。"},
                {"role": "user", "content": prompt_text}
            ],
            max_tokens=2000
        )
        result = _strip_think(resp.choices[0].message.content)

        new_outputs = dict(outputs)
        new_outputs[node_id] = result

        return {
            **state,
            "outputs": new_outputs,
        }
    aggregator_node.__name__ = node_id
    return aggregator_node


# ── DAG → LangGraph 转换器 ──

def dag_to_langgraph(
    workflow_id: str,
    nodes: List[dict],
    edges: List[dict],
    entry_node: str,
    exit_node: str,
    max_iterations: int = 1
) -> CompiledStateGraph:
    """将 DAG JSON 转换为 LangGraph StateGraph

    Args:
        workflow_id: 工作流ID
        nodes: DAG 节点列表
        edges: DAG 边列表
        entry_node: 入口节点ID
        exit_node: 出口节点ID
        max_iterations: 最大迭代次数（反思循环）

    Returns:
        CompiledStateGraph: 编译后的 LangGraph 图
    """
    workflow = StateGraph(WorkflowState)

    # 1. 构建节点函数映射
    node_funcs: Dict[str, Callable] = {}
    router_nodes: List[str] = []
    condition_nodes: List[str] = []

    for node in nodes:
        node_id = node.get("id", "")
        node_type = node.get("node_type", "llm")
        name = node.get("name", "")
        prompt = node.get("prompt", "")
        config = node.get("config", {})

        if node_type == "llm":
            node_funcs[node_id] = create_llm_node(
                node_id,
                prompt=prompt,
                system_prompt=config.get("system_prompt", ""),
                max_tokens=config.get("max_tokens", 2000),
            )
        elif node_type == "mcp_tool":
            node_funcs[node_id] = create_mcp_node(
                node_id,
                tool_name=config.get("tool_name", ""),
                tool_args=config.get("tool_args", {}),
                extract_from_input=config.get("extract_from_input", False),
            )
        elif node_type == "router":
            node_funcs[node_id] = create_router_node(
                node_id,
                routes=config.get("routes", {}),
                prompt=prompt,
            )
            router_nodes.append(node_id)
        elif node_type == "condition":
            node_funcs[node_id] = create_condition_node(
                node_id,
                condition_desc=config.get("condition_desc", prompt),
            )
            condition_nodes.append(node_id)
        elif node_type == "aggregator":
            node_funcs[node_id] = create_aggregator_node(node_id, prompt=prompt)
        else:
            node_funcs[node_id] = create_llm_node(node_id, prompt=prompt)

    # 2. 添加节点到图
    for node_id, func in node_funcs.items():
        workflow.add_node(node_id, func)

    # 3. 添加边
    # 普通边（无条件）
    for edge in edges:
        source = edge.get("source", "")
        target = edge.get("target", "")
        condition = edge.get("condition")
        if source and target and condition is None:
            workflow.add_edge(source, target)

    # 4. 添加条件边（路由节点）
    for router_node_id in router_nodes:
        routes = {}
        for edge in edges:
            if edge.get("source") == router_node_id:
                routes[edge.get("condition", "")] = edge.get("target", "")
        if routes:
            def _router_route(state):
                output = state["outputs"].get(router_node_id, {})
                if isinstance(output, dict):
                    return output.get("route", list(routes.keys())[0])
                return list(routes.keys())[0]
            workflow.add_conditional_edges(router_node_id, _router_route, routes)

    # 5. 添加条件边（条件节点）
    for cond_node_id in condition_nodes:
        routes = {}
        for edge in edges:
            if edge.get("source") == cond_node_id:
                routes[edge.get("condition", "")] = edge.get("target", "")
        if routes:
            def _cond_route(state, node_id=cond_node_id):
                output = state["outputs"].get(node_id, "")
                return str(output).strip().lower() if output else "fail"
            workflow.add_conditional_edges(cond_node_id, _cond_route, routes)

    # 6. 设置入口和出口
    workflow.set_entry_point(entry_node)
    workflow.set_finish_point(exit_node)

    # 7. 添加反思循环控制（如果需要）
    if max_iterations > 1:
        def _should_continue(state) -> str:
            outputs = state["outputs"]
            current_iter = state.get("current_iteration", 0)
            if current_iter >= max_iterations - 1:
                return END
            # 检查是否有条件节点返回 fail
            for nid in condition_nodes:
                if str(outputs.get(nid, "")).strip().lower() == "fail":
                    # 找到指向重试节点的边
                    for edge in edges:
                        if edge.get("source") == exit_node and edge.get("condition") == "fail":
                            state["current_iteration"] = current_iter + 1
                            return edge.get("target")
            return END

        workflow.add_conditional_edges(exit_node, _should_continue, {END: END})

    # 编译图（支持流式）
    return workflow.compile()


# ── 执行包装 ──

async def run_langgraph_workflow(
    graph: CompiledStateGraph,
    input_text: str,
    event_callback: Optional[Callable] = None,
    params: dict = None,
    session_id: str = "default",
) -> dict:
    """执行 LangGraph 工作流，支持事件回调和轨迹追踪"""
    import uuid
    run_id = f"run_{uuid.uuid4().hex[:12]}"
    trace_id = f"trace_{uuid.uuid4().hex[:12]}"
    t0 = time.time()
    total_tokens = 0

    workflow_logger.info(f"Workflow starting: {run_id}", **{
        "run_id": run_id,
        "trace_id": trace_id,
        "session_id": session_id,
        "input_length": len(input_text),
    })

    trace = agent_tracer.start_trace(
        request_id=run_id,
        session_id=session_id,
        input_text=input_text,
    )

    initial_state: WorkflowState = {
        "input_text": input_text,
        "outputs": {},
        "metadata": params or {},
        "errors": [],
        "current_iteration": 0,
        "session_id": session_id,
        "trace_id": trace_id,
    }

    async def emit(event: str, data: dict):
        if event_callback:
            await event_callback(event, data)

    await emit("start", {"run_id": run_id, "input": input_text, "trace_id": trace_id})

    node_results = []
    visited_nodes = set()

    async for event in graph.astream(initial_state, stream_mode="values"):
        if isinstance(event, dict):
            outputs = event.get("outputs", {})
            for nid, output in outputs.items():
                if nid not in visited_nodes:
                    visited_nodes.add(nid)
                    node_results.append({
                        "node_id": nid,
                        "output": str(output) if output else "",
                        "status": "success",
                    })
                    workflow_logger.info(f"Node completed: {nid}", **{
                        "run_id": run_id,
                        "node_id": nid,
                        "output_length": len(str(output)) if output else 0,
                    })
                    await emit("node_end", {
                        "node_id": nid,
                        "output": str(output) if output else "",
                        "status": "success",
                    })

    total_latency = (time.time() - t0) * 1000
    final_output = node_results[-1]["output"] if node_results else ""

    for nr in node_results:
        total_tokens += initial_state["metadata"].get(f"{nr['node_id']}_tokens", 0)

    result = {
        "run_id": run_id,
        "trace_id": trace_id,
        "final_output": final_output,
        "node_results": node_results,
        "total_latency_ms": round(total_latency, 1),
        "total_tokens": total_tokens,
    }

    workflow_logger.info(f"Workflow completed: {run_id}", **{
        "run_id": run_id,
        "trace_id": trace_id,
        "latency_ms": round(total_latency, 1),
        "tokens": total_tokens,
        "node_count": len(node_results),
    })

    await emit("done", result)
    return result
