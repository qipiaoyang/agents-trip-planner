"""爬虫 API 路由"""
from fastapi import APIRouter, BackgroundTasks
from app.models.stock_data import CrawlRequest, CrawlResult, StockDataType
from app.services.crawler_service import crawler_service
from app.services.vector_service import vector_service

router = APIRouter(prefix="/crawler", tags=["数据爬取"])


@router.post("/crawl", summary="执行爬取任务")
async def crawl(req: CrawlRequest):
    """触发爬取任务，爬取开盘啦数据并存入向量数据库"""
    result = await crawler_service.crawl(req.data_type, req.date)
    return result.model_dump()


@router.post("/crawl/async", summary="异步爬取任务")
async def crawl_async(req: CrawlRequest, background_tasks: BackgroundTasks):
    """后台异步执行爬取任务"""
    background_tasks.add_task(crawler_service.crawl, req.data_type, req.date)
    return {"message": f"爬取任务已提交: {req.data_type.value}", "status": "running"}


@router.get("/types", summary="获取支持的数据类型")
async def get_crawl_types():
    """获取所有支持的爬取数据类型"""
    return {
        "types": [
            {"value": t.value, "label": t.value}
            for t in StockDataType
        ]
    }


@router.get("/stats", summary="获取向量数据库统计")
async def get_stats():
    """获取向量数据库中存储的数据统计"""
    stats = vector_service.get_collection_stats()
    return stats