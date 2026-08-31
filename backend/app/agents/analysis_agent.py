"""分析智能体 - 基于RAG的问答智能体"""
from openai import OpenAI
from app.config import config
from app.services.memory_service import memory_service
from app.services.vector_service import vector_service


class AnalysisAgent:
    """分析智能体：检索增强生成 (RAG) 问答"""

    def __init__(self):
        self.client = OpenAI(
            api_key=config.OPENAI_API_KEY,
            base_url=config.OPENAI_API_BASE
        )
        self.model = config.LLM_MODEL

    def retrieve_context(self, query: str, date: str = None, top_k: int = 5) -> list[dict]:
        """检索相关股票数据"""
        where = {}
        if date:
            where["date"] = date
        return vector_service.search_stock_data(
            query=query,
            where=where if where else None,
            top_k=top_k
        )

    def answer(self, query: str, session_id: str = "default", date: str = None) -> dict:
        """RAG 问答：检索 + 生成"""
        # 1. 检索相关数据
        results = self.retrieve_context(query, date)
        if not results:
            return {
                "answer": "未找到相关数据，请先爬取对应日期的数据。",
                "sources": []
            }

        # 2. 组装检索上下文
        context = "\n\n".join(
            f"【{r['metadata'].get('data_type', '')}】{r['content']}"
            for r in results
        )

        # 3. 获取记忆上下文
        memory_context = memory_service.build_context(session_id, query)

        # 4. 构造 Prompt
        system_prompt = (
            "你是一个专业的A股市场分析助手。基于以下检索到的开盘啦数据回答用户问题。\n"
            "请严格基于提供的数据进行分析，不要编造信息。\n"
            "如果数据不足以回答，请说明。"
        )
        if memory_context:
            system_prompt += f"\n\n## 历史记忆\n{memory_context}"

        user_prompt = f"## 检索数据\n{context}\n\n## 用户问题\n{query}"

        # 5. LLM 生成
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ]
        )

        answer = response.choices[0].message.content

        # 6. 记录到短期记忆
        memory_service.add_short_term(session_id, "user", query)
        memory_service.add_short_term(session_id, "assistant", answer)

        return {
            "answer": answer,
            "sources": [
                {
                    "data_type": r["metadata"].get("data_type"),
                    "stock_code": r["metadata"].get("stock_code"),
                    "date": r["metadata"].get("date"),
                    "score": r["score"]
                }
                for r in results
            ]
        }


analysis_agent = AnalysisAgent()