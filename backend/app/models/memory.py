"""记忆系统数据模型"""
from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class MemoryType(str, Enum):
    SHORT_TERM = "short"       # 短期记忆：当前对话上下文
    WORKING = "working"        # 工作记忆：任务状态、中间结果
    LONG_TERM = "long"         # 长期记忆：向量化后的历史摘要


class Memory(BaseModel):
    """记忆单元模型"""
    id: str = Field(..., description="记忆ID")
    session_id: str = Field(..., description="会话ID")
    agent_id: str = Field(default="default", description="智能体ID")
    memory_type: MemoryType = Field(..., description="记忆类型")
    content: str = Field(..., description="记忆内容")
    summary: Optional[str] = Field(None, description="摘要（长期记忆用）")
    metadata: dict = Field(default_factory=dict, description="元数据")
    created_at: datetime = Field(default_factory=datetime.now)
    expires_at: Optional[datetime] = Field(None, description="过期时间（短期记忆）")


class MemoryCreateRequest(BaseModel):
    """创建记忆请求"""
    session_id: str
    agent_id: str = "default"
    memory_type: MemoryType
    content: str
    metadata: dict = {}


class MemoryQueryRequest(BaseModel):
    """检索记忆请求"""
    query: str = Field(..., description="查询文本")
    session_id: Optional[str] = None
    agent_id: Optional[str] = None
    memory_type: Optional[MemoryType] = None
    top_k: int = 5


class MemoryResponse(BaseModel):
    """记忆检索响应"""
    id: str
    content: str
    summary: Optional[str]
    metadata: dict
    score: Optional[float] = None
    created_at: datetime