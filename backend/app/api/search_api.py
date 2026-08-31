"""向量检索 API 路由"""
from fastapi import APIRouter
from app.models.stock_data import SearchRequest, SearchResult
from app.services.vector_service import vector_service

router = APIRouter(prefix="/search", tags=["向量检索"])


@router.post("/", summary="检索股票数据")
async def search_stock_data(req: SearchRequest):
    """向量相似度检索开盘啦数据"""
    where = {}
    if req.data_type:
        where["data_type"] = req.data_type.value
    if req.stock_code:
        where["stock_code"] = req.stock_code
    if req.date:
        where["date"] = req.date

    results = vector_service.search_stock_data(
        query=req.query,
        where=where if where else None,
        top_k=req.top_k
    )
    return {
        "query": req.query,
        "results": results,
        "count": len(results)
    }


@router.get("/suggestions", summary="获取搜索建议")
async def get_suggestions(q: str):
    """根据查询文本获取搜索建议"""
    results = vector_service.search_stock_data(query=q, top_k=3)
    suggestions = [
        {
            "text": r["content"][:100],
            "metadata": r["metadata"]
        }
        for r in results
    ]
    return {"query": q, "suggestions": suggestions}