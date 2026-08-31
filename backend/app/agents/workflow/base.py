"""工作流核心基类 - Node/Edge/Workflow/State"""
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Optional, List, Dict
from dataclasses import dataclass, field
import time


class NodeType(str, Enum):
    LLM = "llm"
    TOOL = "tool"
    ROUTER = "router"
    AGGREGATOR = "aggregator"
    CONDITION = "condition"
    PARALLEL = "parallel"
    MCP_TOOL = "mcp_tool"


class WorkflowState:
    """工作流全局状态，在节点间传递"""

    def __init__(self, input_text: str = "", params: dict = None):
        self.input: str = input_text
        self.outputs: Dict[str, Any] = {}       # {node_id: output}
        self.metadata: Dict[str, Any] = params or {}
        self.errors: List[dict] = []
        self.current_iteration: int = 0         # 反思循环计数

    def get_output(self, node_id: str) -> Any:
        """获取某节点的输出"""
        return self.outputs.get(node_id)

    def get_last_output(self) -> Any:
        """获取最后一个节点的输出"""
        if not self.outputs:
            return self.input
        last_key = list(self.outputs.keys())[-1]
        return self.outputs[last_key]

    def set_output(self, node_id: str, value: Any) -> None:
        """设置节点输出"""
        self.outputs[node_id] = value

    def get_context_chain(self, exclude: List[str] = None) -> str:
        """获取所有已完成节点的输出链（拼接为文本）"""
        exclude = exclude or []
        parts = []
        for nid, out in self.outputs.items():
            if nid not in exclude and out:
                parts.append(f"[{nid}] {out}")
        return "\n\n".join(parts)


class Node(ABC):
    """工作流节点基类"""

    def __init__(
        self,
        node_id: str,
        node_type: NodeType,
        name: str = "",
        prompt: str = "",
        config: dict = None,
        dependencies: List[str] = None
    ):
        self.id = node_id
        self.node_type = node_type
        self.name = name or node_id
        self.prompt = prompt
        self.config = config or {}
        self.dependencies = dependencies or []

    @abstractmethod
    async def execute(self, state: WorkflowState) -> Any:
        """执行节点逻辑，返回输出"""
        ...

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "node_type": self.node_type.value,
            "name": self.name,
            "prompt": self.prompt,
            "config": self.config,
            "dependencies": self.dependencies
        }


@dataclass
class Edge:
    """工作流边（流转关系）"""
    source: str                              # 源节点ID
    target: str                              # 目标节点ID
    condition: Optional[str] = None          # 条件（路由/条件节点用）


class Workflow:
    """工作流定义"""

    def __init__(self, workflow_id: str, name: str = ""):
        self.id = workflow_id
        self.name = name
        self.nodes: Dict[str, Node] = {}
        self.edges: List[Edge] = []
        self.entry_node: str = ""
        self.exit_node: str = ""
        self.max_iterations: int = 1

    def add_node(self, node: Node) -> "Workflow":
        """添加节点"""
        self.nodes[node.id] = node
        if not self.entry_node:
            self.entry_node = node.id
        self.exit_node = node.id
        return self

    def add_edge(self, source: str, target: str, condition: str = None) -> "Workflow":
        """添加边"""
        self.edges.append(Edge(source=source, target=target, condition=condition))
        return self

    def set_entry(self, node_id: str) -> "Workflow":
        self.entry_node = node_id
        return self

    def set_exit(self, node_id: str) -> "Workflow":
        self.exit_node = node_id
        return self

    def set_max_iterations(self, n: int) -> "Workflow":
        self.max_iterations = n
        return self

    def get_next_nodes(self, current_id: str, state: WorkflowState) -> List[str]:
        """获取下一个要执行的节点（支持条件路由）"""
        next_ids = []
        for edge in self.edges:
            if edge.source == current_id:
                if edge.condition is None:
                    next_ids.append(edge.target)
                else:
                    # 条件边：检查 condition 对应的 state 输出
                    cond_result = state.get_output(edge.source)
                    if isinstance(cond_result, str) and cond_result == edge.condition:
                        next_ids.append(edge.target)
                    elif isinstance(cond_result, dict) and cond_result.get("route") == edge.condition:
                        next_ids.append(edge.target)
        return next_ids

    def to_dag(self) -> dict:
        """转换为DAG可视化数据"""
        return {
            "nodes": [node.to_dict() for node in self.nodes.values()],
            "edges": [
                {"source": e.source, "target": e.target, "condition": e.condition}
                for e in self.edges
            ]
        }