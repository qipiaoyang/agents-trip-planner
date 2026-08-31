"""RAG 评估 API 路由"""
from fastapi import APIRouter, BackgroundTasks
from app.models.eval import EvalRunRequest
from app.services.eval_service import eval_service

router = APIRouter(prefix="/eval", tags=["RAG评估"])


@router.post("/run", summary="执行RAG评估")
async def run_eval(req: EvalRunRequest):
    """执行 RAG 评估（同步，等待全部完成）"""
    report = eval_service.run_eval(
        difficulty=req.difficulty,
        tags=req.tags,
        case_ids=req.case_ids,
        top_k=req.top_k
    )
    return report.model_dump()


@router.post("/run/async", summary="异步执行RAG评估")
async def run_eval_async(req: EvalRunRequest, background_tasks: BackgroundTasks):
    """后台异步执行 RAG 评估"""
    background_tasks.add_task(
        eval_service.run_eval,
        difficulty=req.difficulty,
        tags=req.tags,
        case_ids=req.case_ids,
        top_k=req.top_k
    )
    return {"message": "评估任务已提交，正在后台执行", "status": "running"}


@router.get("/dataset", summary="查看测试数据集")
async def get_dataset():
    """获取当前测试数据集"""
    cases = eval_service.load_dataset()
    return {
        "total": len(cases),
        "cases": [
            {
                "id": c.id,
                "question": c.question,
                "difficulty": c.difficulty,
                "tags": c.tags,
                "expected_data_type": c.expected_data_type
            }
            for c in cases
        ]
    }


@router.get("/reports", summary="列出所有评估报告")
async def list_reports():
    """列出所有历史评估报告"""
    return {"reports": eval_service.list_reports()}


@router.get("/report/{eval_id}", summary="获取指定评估报告")
async def get_report(eval_id: str):
    """获取指定评估报告详情"""
    return eval_service.load_report(eval_id)