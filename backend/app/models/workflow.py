"""工作流数据模型"""
from datetime import datetime
from enum import Enum
from typing import Any, Optional, List
from pydantic import BaseModel, Field


class NodeType(str, Enum):
    LLM = "llm"
    TOOL = "tool"
    ROUTER = "router"
    AGGREGATOR = "aggregator"
    CONDITION = "condition"
    PARALLEL = "parallel"
    MCP_TOOL = "mcp_tool"


class PatternType(str, Enum):
    CHAIN = "chain"
    ROUTER = "router"
    MAP_REDUCE = "map_reduce"
    REFLEXION = "reflexion"
    DEBATE = "debate"
    SUPERVISOR = "supervisor"


class NodeModel(BaseModel):
    """节点模型"""
    id: str
    node_type: NodeType
    name: str = ""
    prompt: str = ""
    config: dict = Field(default_factory=dict)
    dependencies: List[str] = Field(default_factory=list)


class EdgeModel(BaseModel):
    """边模型"""
    source: str
    target: str
    condition: Optional[str] = None


class WorkflowModel(BaseModel):
    """工作流定义模型"""
    id: str
    name: str
    pattern: PatternType
    description: str = ""
    nodes: List[NodeModel] = []
    edges: List[EdgeModel] = []
    entry_node: str = ""
    exit_node: str = ""
    max_iterations: int = 1


class WorkflowRunRequest(BaseModel):
    """工作流执行请求（预设范式）"""
    pattern: PatternType
    input: str = Field(..., description="输入文本")
    params: dict = Field(default_factory=dict, description="额外参数")
    session_id: str = Field(default="default", description="会话ID，用于记忆系统")


class CustomNodeData(BaseModel):
    """自定义节点数据（前端拖拽编排）"""
    id: str
    node_type: NodeType
    name: str = ""
    prompt: str = ""
    config: dict = Field(default_factory=dict)
    dependencies: List[str] = Field(default_factory=list)


class CustomEdgeData(BaseModel):
    """自定义边数据"""
    source: str
    target: str
    condition: Optional[str] = None


class CustomWorkflowRunRequest(BaseModel):
    """自定义工作流执行请求（前端编排后提交）"""
    input: str = Field(..., description="输入文本")
    nodes: List[CustomNodeData]
    edges: List[CustomEdgeData]
    entry_node: str = ""
    exit_node: str = ""
    max_iterations: int = 1
    session_id: str = Field(default="default", description="会话ID，用于记忆系统")


class NodeResult(BaseModel):
    """节点执行结果"""
    node_id: str
    node_type: NodeType
    output: str
    latency_ms: float = 0.0
    status: str = "success"
    error: str = ""


class WorkflowRunResult(BaseModel):
    """工作流执行结果"""
    run_id: str
    pattern: str
    input: str
    final_output: str
    node_results: List[NodeResult] = []
    total_latency_ms: float = 0.0
    total_tokens: int = 0
    timestamp: datetime = Field(default_factory=datetime.now)


class WorkflowDAG(BaseModel):
    """工作流DAG可视化数据"""
    pattern: PatternType
    pattern_name: str
    description: str
    nodes: List[dict] = Field(default_factory=list, description="节点列表含位置坐标")
    edges: List[dict] = Field(default_factory=list)