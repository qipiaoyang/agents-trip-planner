"""MCP Server API - 暴露 Model Context Protocol 工具端点"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Any, Dict, List, Optional
from app.services.mcp_service import mcp_server

router = APIRouter(prefix="/mcp", tags=["MCP 工具服务"])


class ToolCallRequest(BaseModel):
    name: str
    arguments: Optional[Dict[str, Any]] = Field(default_factory=dict)


@router.get("/tools", summary="列出所有 MCP 工具")
async def list_tools():
    """返回所有已注册的 MCP 工具列表"""
    tools = mcp_server.list_tools()
    return {
        "tools": tools,
    }


@router.post("/call", summary="调用 MCP 工具")
async def call_tool(req: ToolCallRequest):
    """调用指定的 MCP 工具，返回结果"""
    result = mcp_server.call_tool(req.name, req.arguments or {})
    return result


@router.get("/health", summary="MCP Server 健康检查")
async def health():
    return {
        "status": "ok",
        "tool_count": len(mcp_server.tools),
        "tool_names": list(mcp_server.tools.keys()),
    }
