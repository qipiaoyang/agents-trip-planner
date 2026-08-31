"""工作流持久化 ORM 模型"""
from datetime import datetime
from sqlalchemy import Column, String, Text, DateTime, Integer
from app.database import Base


class WorkflowEntity(Base):
    """保存的工作流编排（前端拖拽 DAG）"""
    __tablename__ = "saved_workflows"

    id = Column(String(64), primary_key=True)  # UUID
    name = Column(String(128), nullable=False, default="未命名工作流")
    description = Column(Text, default="")
    nodes_json = Column(Text, nullable=False, default="[]")    # DAG 节点 JSON
    edges_json = Column(Text, nullable=False, default="[]")    # DAG 边 JSON
    entry_node = Column(String(64), default="")
    exit_node = Column(String(64), default="")
    max_iterations = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self) -> dict:
        import json
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "nodes": json.loads(self.nodes_json or "[]"),
            "edges": json.loads(self.edges_json or "[]"),
            "entry_node": self.entry_node,
            "exit_node": self.exit_node,
            "max_iterations": self.max_iterations,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
