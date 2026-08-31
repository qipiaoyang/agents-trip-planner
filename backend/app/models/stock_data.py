"""股票数据模型"""
from datetime import datetime
from enum import Enum
from typing import Optional, List
from pydantic import BaseModel, Field


class StockDataType(str, Enum):
    """开盘啦数据类型"""
    DRAGON_TIGER = "龙虎榜"          # 龙虎榜数据
    LIMIT_UP = "涨停分析"            # 涨停板复盘
    MARKET_SENTIMENT = "市场情绪"     # 情绪指数
    HOT_THEMES = "热点题材"           # 题材挖掘
    STOCK_DIAGNOSIS = "个股诊断"      # 个股分析


class StockData(BaseModel):
    """股票数据单元"""
    id: str = Field(..., description="数据ID")
    data_type: StockDataType = Field(..., description="数据类型")
    stock_code: Optional[str] = Field(None, description="股票代码")
    stock_name: Optional[str] = Field(None, description="股票名称")
    title: str = Field(..., description="标题")
    content: str = Field(..., description="原始内容")
    url: Optional[str] = Field(None, description="来源URL")
    date: str = Field(..., description="数据日期 YYYY-MM-DD")
    metadata: dict = Field(default_factory=dict, description="额外元数据")
    created_at: datetime = Field(default_factory=datetime.now)


class CrawlRequest(BaseModel):
    """爬取请求"""
    data_type: StockDataType = Field(..., description="要爬取的数据类型")
    date: Optional[str] = Field(None, description="指定日期 YYYY-MM-DD，默认今天")
    stock_codes: Optional[List[str]] = Field(None, description="指定股票代码列表")


class CrawlResult(BaseModel):
    """爬取结果"""
    success: bool
    data_type: StockDataType
    total_crawled: int = 0
    total_stored: int = 0
    message: str = ""
    errors: List[str] = []


class SearchRequest(BaseModel):
    """向量检索请求"""
    query: str = Field(..., description="查询文本")
    data_type: Optional[StockDataType] = None
    stock_code: Optional[str] = None
    date: Optional[str] = None
    top_k: int = 5


class SearchResult(BaseModel):
    """检索结果"""
    id: str
    content: str
    metadata: dict
    score: float
    data_type: Optional[str] = None
    stock_code: Optional[str] = None
    date: Optional[str] = None