"""MCP Server 服务 - 基于 HTTP 传输的 Model Context Protocol 实现

MCP 协议 HTTP 传输:
- GET  /mcp/sse          -> SSE 长连接，服务端推送消息
- POST /mcp/messages     -> 客户端发送 JSON-RPC 消息

工具调用流程:
  client -> POST /mcp/messages (JSON-RPC request)
  server -> 返回结果 (SSE 或 POST response)

为简化实现，本 MCP Server 采用同步 HTTP 请求-响应模式：
- POST /mcp/call  直接调用工具，返回结果
- GET  /mcp/tools 列出所有可用工具
"""
import json
import time
import uuid
import requests
from typing import Any, Callable, Dict, List, Optional
from app.config import config


class MCPTool:
    """MCP 工具定义"""

    def __init__(self, name: str, description: str, input_schema: dict, handler: Callable):
        self.name = name
        self.description = description
        self.input_schema = input_schema  # JSON Schema
        self.handler = handler

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


class MCPServer:
    """MCP Server - 管理工具注册和调用"""

    def __init__(self):
        self.tools: Dict[str, MCPTool] = {}
        self._register_default_tools()

    def register_tool(self, name: str, description: str, input_schema: dict, handler: Callable):
        """注册一个 MCP 工具"""
        tool = MCPTool(name, description, input_schema, handler)
        self.tools[name] = tool
        return tool

    def list_tools(self) -> List[dict]:
        """列出所有工具"""
        return [t.to_dict() for t in self.tools.values()]

    def call_tool(self, name: str, arguments: dict = None) -> dict:
        """调用工具，返回 MCP 格式的结果"""
        if name not in self.tools:
            return {
                "content": [{"type": "text", "text": f"工具未找到: {name}"}],
                "isError": True,
            }
        tool = self.tools[name]
        try:
            result = tool.handler(**(arguments or {}))
            # 结果可以是 str 或 dict
            if isinstance(result, str):
                content = [{"type": "text", "text": result}]
            elif isinstance(result, dict):
                content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}]
            else:
                content = [{"type": "text", "text": str(result)}]
            return {"content": content, "isError": False}
        except Exception as e:
            return {
                "content": [{"type": "text", "text": f"工具调用失败: {str(e)}"}],
                "isError": True,
            }

    def _register_default_tools(self):
        """注册默认工具"""
        # ── 批量回测工具 ──
        def batch_backtest(codes: list, **kwargs):
            """调用 localhost:5600 批量回测接口，返回完整回测数据"""
            url = getattr(config, 'BACKTEST_API_URL', 'http://localhost:5600/api/backtest')
            resp = requests.post(url, json={"codes": codes}, timeout=60)
            resp.raise_for_status()
            return resp.json()

        self.register_tool(
            name="batch_backtest",
            description="批量回测多只股票的表现。传入股票代码列表，返回各股票的完整回测结果（收益率、最大回撤、夏普比率、卦象等）。",
            input_schema={
                "type": "object",
                "properties": {
                    "codes": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "股票代码列表，如 [\"300001\", \"300002\"]",
                    }
                },
                "required": ["codes"],
            },
            handler=batch_backtest,
        )

        # ── RAG 检索工具 ──
        def search_stock_data(query: str, top_k: int = 5, **kwargs):
            """从向量库检索股票数据"""
            from app.services.vector_service import vector_service
            results = vector_service.search_stock_data(query, top_k=top_k)
            lines = []
            for i, r in enumerate(results, 1):
                lines.append(f"[{i}] {r.get('content', '')}")
            return "\n\n".join(lines) if lines else "未检索到相关数据"

        self.register_tool(
            name="search_stock_data",
            description="从向量数据库中检索股票相关数据（龙虎榜、资金流向、题材等）。输入查询文本，返回最相关的top_k条数据。",
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索查询文本"},
                    "top_k": {"type": "integer", "description": "返回结果数量，默认5", "default": 5},
                },
                "required": ["query"],
            },
            handler=search_stock_data,
        )


mcp_server = MCPServer()
