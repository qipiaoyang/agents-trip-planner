"""开盘啦爬取服务 - 基于移动端 API 爬取数据并存入向量数据库"""
import httpx
import uuid
from datetime import datetime, timedelta
from langchain_text_splitters import RecursiveCharacterTextSplitter
from app.config import config
from app.models.stock_data import StockDataType, CrawlResult
from app.services.vector_service import vector_service


API_BASE = "https://applhb.longhuvip.com/w1/api/index.php"

BASE_PARAMS = {
    "apiv": "w41",
    "PhoneOSNew": "1",
    "DeviceID": "00000000-2ede-46a9-ffff-fffff1f387a9",
    "VerSion": "5.20.0.2",
    "Token": "0",
    "UserID": "0",
}

HEADERS = {
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "User-Agent": "Dalvik/2.1.0 (Linux; U; Android 7.1.2; ASUS_I003DD Build/N2G48H)",
}


class CrawlerService:
    """开盘啦数据爬取服务（移动端 API）"""

    def __init__(self):
        self.timeout = config.CRAWLER_TIMEOUT
        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=config.CHUNK_SIZE,
            chunk_overlap=config.CHUNK_OVERLAP,
            separators=["\n\n", "\n", "。", "；", "，", " ", ""]
        )
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                verify=False,
                headers=HEADERS,
            )
        return self._client

    async def crawl(self, data_type: StockDataType, date: str = None) -> CrawlResult:
        """执行爬取任务"""
        if date is None:
            date = datetime.now().strftime("%Y-%m-%d")

        crawler_map = {
            StockDataType.DRAGON_TIGER: self._crawl_dragon_tiger,
        }

        crawler_fn = crawler_map.get(data_type)
        if not crawler_fn:
            return CrawlResult(
                success=False,
                data_type=data_type,
                message=f"暂不支持的数据类型: {data_type.value}（已支持: 龙虎榜）",
                errors=[f"未实现的爬取类型: {data_type.value}"]
            )

        try:
            items = await crawler_fn(date)
            if not items:
                return CrawlResult(
                    success=False,
                    data_type=data_type,
                    message=f"{date} 无数据（可能是非交易日）",
                    errors=["空数据"]
                )
            stored = await self._store_to_vector_db(items, data_type, date)
            return CrawlResult(
                success=True,
                data_type=data_type,
                total_crawled=len(items),
                total_stored=stored,
                message=f"成功爬取 {len(items)} 条数据，存入 {stored} 个向量块"
            )
        except Exception as e:
            return CrawlResult(
                success=False,
                data_type=data_type,
                message=f"爬取失败: {str(e)}",
                errors=[str(e)]
            )

    async def _post_api(self, params: dict) -> dict:
        """调用开盘啦 API"""
        client = self._get_client()
        data = {**BASE_PARAMS, **params}
        resp = await client.post(API_BASE, data=data)
        resp.raise_for_status()
        j = resp.json()
        errcode = j.get("errcode", 0)
        if str(errcode) != "0":
            raise Exception(f"API错误: errcode={errcode}, errmsg={j.get('errmsg', '')}")
        return j

    # ── 龙虎榜 ──────────────────────────────

    async def _crawl_dragon_tiger(self, date: str) -> list[dict]:
        """爬取龙虎榜数据（机构买卖、游资等）"""
        all_items = []

        # Type=1: 个股列表; Index 分页
        index = 0
        st = 500
        while True:
            data = await self._post_api({
                "a": "GetStockList",
                "c": "LongHuBang",
                "Type": "1",
                "Time": date,
                "Index": str(index),
                "st": str(st),
            })
            stock_list = data.get("list", [])
            if not stock_list:
                break

            for stock in stock_list:
                code = stock.get("ID", "")
                name = stock.get("Name", "")
                # 组装结构化文本
                content_lines = [
                    f"【龙虎榜】{name}({code}) {date}",
                    f"股票代码: {code}",
                    f"股票名称: {name}",
                    f"涨跌幅: {stock.get('IncreaseAmount', '')}",
                    f"机构买入: {stock.get('BuyIn', '')}",
                    f"参与机构数: {stock.get('JoinNum', '')}",
                    f"成交额: {stock.get('Turnover', '')}",
                    f"流通市值: {stock.get('CircPrice', '')}",
                    f"振幅: {stock.get('Amplitude', '')}",
                    f"换手率: {stock.get('TurnoverRatio', '')}",
                    f"总市值: {stock.get('Capitalization', '')}",
                ]
                all_items.append({
                    "stock_code": code,
                    "stock_name": name,
                    "title": f"龙虎榜-{name}-{date}",
                    "content": "\n".join(content_lines),
                    "url": API_BASE,
                    "raw": stock,
                })

            # 如果返回数量 < st，说明是最后一页
            if len(stock_list) < st:
                break
            index += st

        return all_items

    # ── 向量入库 ──────────────────────────────

    async def _store_to_vector_db(
        self,
        items: list[dict],
        data_type: StockDataType,
        date: str
    ) -> int:
        """将爬取数据分块后存入向量数据库"""
        ids = []
        documents = []
        metadatas = []
        total_chunks = 0

        for item in items:
            content = item["content"]
            chunks = self.splitter.split_text(content)

            for i, chunk in enumerate(chunks):
                chunk_id = f"pankaila_{data_type.value}_{item.get('stock_code', 'market')}_{date}_{i}_{uuid.uuid4().hex[:8]}"
                ids.append(chunk_id)
                documents.append(chunk)
                metadatas.append({
                    "source": "pankaila",
                    "data_type": data_type.value,
                    "stock_code": item.get("stock_code", ""),
                    "stock_name": item.get("stock_name", ""),
                    "date": date,
                    "url": item.get("url", ""),
                    "chunk_index": i,
                })
                total_chunks += 1

        if ids:
            vector_service.add_stock_data(
                ids=ids,
                documents=documents,
                metadatas=metadatas
            )
        return total_chunks


crawler_service = CrawlerService()
