"""工作流执行引擎 - LangGraph 版本"""
import time
import uuid
import asyncio
from typing import List, Optional, Callable
from app.models.workflow import WorkflowRunResult, NodeResult
from app.agents.workflow.langgraph_adapter import dag_to_langgraph, run_langgraph_workflow


class WorkflowExecutor:
    """工作流执行器：基于 LangGraph 的执行引擎"""

    def __init__(self):
        self.history: List[dict] = []

    async def run(self, workflow, input_text: str, params: dict = None,
                  event_callback=None, session_id: str = "default") -> WorkflowRunResult:
        """执行工作流，支持事件回调（流式输出）"""
        # 从 Workflow 对象提取 DAG 数据
        nodes = [node.to_dict() for node in workflow.nodes.values()]
        edges = [
            {"source": e.source, "target": e.target, "condition": e.condition}
            for e in workflow.edges
        ]

        # 构建 LangGraph
        graph = dag_to_langgraph(
            workflow_id=workflow.id,
            nodes=nodes,
            edges=edges,
            entry_node=workflow.entry_node,
            exit_node=workflow.exit_node,
            max_iterations=workflow.max_iterations,
        )

        # 执行并转换结果格式
        result = await run_langgraph_workflow(
            graph=graph,
            input_text=input_text,
            event_callback=event_callback,
            params=params,
            session_id=session_id,
        )

        node_results = [
            NodeResult(
                node_id=nr["node_id"],
                node_type="llm",
                output=nr["output"],
                latency_ms=0,
                status=nr["status"],
            )
            for nr in result["node_results"]
        ]

        final_result = WorkflowRunResult(
            run_id=result["run_id"],
            pattern=workflow.id,
            input=input_text,
            final_output=result["final_output"],
            node_results=node_results,
            total_latency_ms=result["total_latency_ms"],
            total_tokens=result["total_tokens"],
        )

        self.history.append(final_result.model_dump())
        return final_result

    def get_history(self, limit: int = 20) -> List[dict]:
        """获取执行历史"""
        return self.history[-limit:]


workflow_executor = WorkflowExecutor()
