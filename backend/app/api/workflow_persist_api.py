"""工作流持久化 API - 保存/加载/删除工作流编排"""
import json
import uuid
from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.workflow_entity import WorkflowEntity

router = APIRouter(prefix="/workflow/saved", tags=["工作流持久化"])


class SaveWorkflowRequest(BaseModel):
    """保存工作流请求"""
    id: Optional[str] = None  # 为空时新建，有值时更新
    name: str = Field(default="未命名工作流")
    description: str = Field(default="")
    nodes: List[dict] = Field(default_factory=list)
    edges: List[dict] = Field(default_factory=list)
    entry_node: str = ""
    exit_node: str = ""
    max_iterations: int = 1


class SavedWorkflow(BaseModel):
    """保存的工作流响应"""
    id: str
    name: str
    description: str
    nodes: List[dict]
    edges: List[dict]
    entry_node: str
    exit_node: str
    max_iterations: int
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


@router.get("", summary="列出所有保存的工作流")
async def list_saved_workflows(db: Session = Depends(get_db)):
    entities = db.query(WorkflowEntity).order_by(WorkflowEntity.updated_at.desc()).all()
    return {"workflows": [e.to_dict() for e in entities]}


@router.get("/{workflow_id}", summary="获取单个工作流")
async def get_saved_workflow(workflow_id: str, db: Session = Depends(get_db)):
    entity = db.query(WorkflowEntity).filter(WorkflowEntity.id == workflow_id).first()
    if not entity:
        raise HTTPException(status_code=404, detail=f"工作流不存在: {workflow_id}")
    return entity.to_dict()


@router.post("", summary="保存/更新工作流")
async def save_workflow(req: SaveWorkflowRequest, db: Session = Depends(get_db)):
    """有 id 则更新，无 id 则新建"""
    nodes_json = json.dumps(req.nodes, ensure_ascii=False)
    edges_json = json.dumps(req.edges, ensure_ascii=False)

    if req.id:
        # 更新
        entity = db.query(WorkflowEntity).filter(WorkflowEntity.id == req.id).first()
        if not entity:
            raise HTTPException(status_code=404, detail=f"工作流不存在: {req.id}")
        entity.name = req.name
        entity.description = req.description
        entity.nodes_json = nodes_json
        entity.edges_json = edges_json
        entity.entry_node = req.entry_node
        entity.exit_node = req.exit_node
        entity.max_iterations = req.max_iterations
        entity.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(entity)
        return {"message": "更新成功", "workflow": entity.to_dict()}
    else:
        # 新建
        wf_id = f"wf_{uuid.uuid4().hex[:12]}"
        entity = WorkflowEntity(
            id=wf_id,
            name=req.name,
            description=req.description,
            nodes_json=nodes_json,
            edges_json=edges_json,
            entry_node=req.entry_node,
            exit_node=req.exit_node,
            max_iterations=req.max_iterations,
        )
        db.add(entity)
        db.commit()
        db.refresh(entity)
        return {"message": "保存成功", "workflow": entity.to_dict()}


@router.delete("/{workflow_id}", summary="删除工作流")
async def delete_workflow(workflow_id: str, db: Session = Depends(get_db)):
    entity = db.query(WorkflowEntity).filter(WorkflowEntity.id == workflow_id).first()
    if not entity:
        raise HTTPException(status_code=404, detail=f"工作流不存在: {workflow_id}")
    db.delete(entity)
    db.commit()
    return {"message": "删除成功", "id": workflow_id}
