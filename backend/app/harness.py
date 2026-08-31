"""LangGraph Harness 应用入口

将现有工作流注册为 LangGraph Agent，提供标准化的 Agent API。

使用方式：
- 开发模式: langgraph dev
- 生产模式: langgraph serve

集成功能：
- 重试机制：指数退避、超时控制
- 容灾机制：多LLM后端切换、熔断机制、降级策略
"""
import os
import sys
import logging
from typing import TypedDict, Literal, Annotated
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import ToolNode

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.config import config
from app.services.memory_service import memory_service
from app.services.vector_service import vector_service
from app.services.mcp_service import mcp_server
from app.agents.workflow.langgraph_adapter import dag_to_langgraph, run_langgraph_workflow
from app.agents.workflow.presets import PRESET_WORKFLOWS
from app.agents.workflow.base import Workflow
from app.utils.retry_utils import retry, LLM_RETRY_CONFIG, RetryError
from app.utils.disaster_recovery import disaster_recovery, init_disaster_recovery
from app.utils.logger_utils import agent_logger, llm_logger
from app.utils.sandbox_utils import sandbox_manager, SandboxResult

logger = logging.getLogger(__name__)

# 初始化容灾系统
init_disaster_recovery(config)


# ── LangGraph Harness Agent 定义 ──

class StockAnalysisState(TypedDict):
    """股票分析 Agent 状态"""
    messages: Annotated[list, ...]
    session_id: str
    output: str


# ── Agent 节点函数 ──

def retrieve_context(state: StockAnalysisState) -> StockAnalysisState:
    """RAG 检索节点：从向量库检索股票数据"""
    messages = state["messages"]
    last_msg = messages[-1]
    
    if isinstance(last_msg, HumanMessage):
        query = last_msg.content
    else:
        query = str(last_msg)

    # 检索股票数据
    context = _retrieve_rag_context(query)
    
    # 将检索结果作为系统消息添加
    if context:
        messages.append(SystemMessage(content=f"## 检索到的数据\n{context}"))
    
    # 检索记忆
    session_id = state.get("session_id", "default")
    try:
        memory_context = memory_service.build_context(session_id, query)
        if memory_context:
            messages.append(SystemMessage(content=f"## 历史记忆\n{memory_context}"))
    except Exception:
        pass

    return {"messages": messages, "session_id": session_id}


async def analyze(state: StockAnalysisState) -> StockAnalysisState:
    """分析节点：调用 LLM 生成分析报告（带重试、容灾和日志追踪）"""
    from openai import OpenAI
    
    messages = state["messages"]
    session_id = state.get("session_id", "default")
    
    last_user_msg = [m for m in messages if isinstance(m, HumanMessage)][-1]
    user_input = last_user_msg.content
    
    llm_logger.info(f"Harness analyze node executing", **{
        "session_id": session_id,
        "input_length": len(user_input),
    })
    
    system_prompt = SystemMessage(content="""你是一个专业的A股市场分析助手。
请基于提供的检索数据和历史记忆，对用户问题进行专业分析。
请严格基于数据进行分析，不要编造信息。
如果数据不足以回答，请明确说明。""")
    
    llm_messages = [system_prompt]
    llm_messages.extend(messages)
    
    llm_input_messages = [
        {"role": msg.type, "content": msg.content}
        for msg in llm_messages
    ]
    
    async def call_llm(backend):
        client = OpenAI(
            api_key=backend.api_key,
            base_url=backend.base_url
        )
        response = client.chat.completions.create(
            model=backend.model,
            messages=llm_input_messages,
            max_tokens=2000
        )
        return response
    
    fallback_response = disaster_recovery.generate_fallback_response(user_input)
    
    try:
        response, backend_name = await disaster_recovery.try_backends(
            call_llm,
            fallback_response=fallback_response
        )
        
        if isinstance(response, str):
            result = response
        else:
            result = response.choices[0].message.content
            if "</think>" in result:
                result = result.split("</think>")[-1].strip()
        
        llm_logger.info(f"Harness LLM call successful", **{
            "session_id": session_id,
            "backend": backend_name,
            "output_length": len(result),
        })
    except Exception as e:
        llm_logger.error(f"Harness LLM call failed", **{
            "session_id": session_id,
            "error": str(e),
        })
        result = fallback_response
    
    try:
        memory_service.add_short_term(session_id, "user", user_input)
        memory_service.add_short_term(session_id, "assistant", result)
    except Exception as e:
        agent_logger.log_error(e, "harness memory save")
    
    agent_logger.log_output(result, session_id=session_id)
    
    messages.append(AIMessage(content=result))
    
    return {"messages": messages, "session_id": session_id, "output": result}


def _retrieve_rag_context(user_input: str) -> str:
    """RAG 检索：从用户输入中提取股票代码，精确查询向量库"""
    if not user_input:
        return ""

    import re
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


# ── 构建 Agent Graph ──

def create_stock_analysis_agent():
    """创建股票分析 Agent（基于 LangGraph）"""
    workflow = StateGraph(StockAnalysisState)
    
    workflow.add_node("retrieve", retrieve_context)
    workflow.add_node("analyze", analyze)
    
    workflow.add_edge(START, "retrieve")
    workflow.add_edge("retrieve", "analyze")
    workflow.add_edge("analyze", END)
    
    # 使用内存检查点保存状态
    memory = MemorySaver()
    app = workflow.compile(checkpointer=memory)
    
    return app


# ── 注册 Agent ──

stock_analysis_agent = create_stock_analysis_agent()

# 将预置工作流转换为 LangGraph Agent
preset_agents = {}
for pattern_id, wf in PRESET_WORKFLOWS.items():
    nodes = [node.to_dict() for node in wf.nodes.values()]
    edges = [
        {"source": e.source, "target": e.target, "condition": e.condition}
        for e in wf.edges
    ]
    try:
        graph = dag_to_langgraph(
            workflow_id=pattern_id,
            nodes=nodes,
            edges=edges,
            entry_node=wf.entry_node,
            exit_node=wf.exit_node,
            max_iterations=wf.max_iterations,
        )
        preset_agents[pattern_id] = graph
    except Exception as e:
        print(f"Failed to compile preset {pattern_id}: {e}")


# ── 定义 Harness 应用 ──

def get_agent_info():
    """返回 Agent 信息"""
    return {
        "name": "stock-analysis-agent",
        "description": "专业的A股市场分析助手，支持RAG检索、MCP工具调用和记忆管理",
        "patterns": list(preset_agents.keys()),
    }


async def _execute_agent_workflow(pattern: str, input_text: str, session_id: str) -> dict:
    """在沙箱内执行 Agent 工作流"""
    if pattern in preset_agents:
        graph = preset_agents[pattern]
        result = await run_langgraph_workflow(
            graph=graph,
            input_text=input_text,
            session_id=session_id,
        )
        return result
    else:
        return {"error": f"Unknown pattern: {pattern}"}


async def run_agent(pattern: str, input_text: str, session_id: str = "default"):
    """运行指定的 Agent（带沙箱隔离）"""
    logger.info(f"Running agent with sandbox isolation", **{
        "pattern": pattern,
        "session_id": session_id,
        "sandbox_enabled": config.SANDBOX_ENABLED,
    })
    
    if config.SANDBOX_ENABLED:
        try:
            sandbox_result: SandboxResult = await sandbox_manager.arun_in_session(
                session_id=session_id,
                func=_execute_agent_workflow,
                pattern=pattern,
                input_text=input_text,
                session_id=session_id,
            )
            
            if sandbox_result.success:
                logger.info(f"Agent execution completed in sandbox", **{
                    "session_id": session_id,
                    "sandbox_id": sandbox_result.sandbox_id,
                    "execution_time": sandbox_result.execution_time,
                })
                return sandbox_result.result
            else:
                logger.error(f"Agent execution failed in sandbox", **{
                    "session_id": session_id,
                    "sandbox_id": sandbox_result.sandbox_id,
                    "error": sandbox_result.error,
                })
                return {"error": sandbox_result.error}
        
        except Exception as e:
            logger.error(f"Sandbox execution error", **{
                "session_id": session_id,
                "error": str(e),
            })
            return {"error": f"沙箱执行错误: {e}"}
    else:
        return await _execute_agent_workflow(pattern, input_text, session_id)


# ── LangGraph Harness 导出 ──

# 导出给 LangGraph CLI 使用
__all__ = ["stock_analysis_agent", "preset_agents", "get_agent_info", "run_agent"]
