"""记忆管理智能体 - 负责记忆的自动归档和上下文管理"""
from openai import OpenAI
from app.config import config
from app.services.memory_service import memory_service


class MemoryAgent:
    """记忆管理智能体：自动摘要、归档、上下文组装"""

    def __init__(self):
        self.client = OpenAI(
            api_key=config.OPENAI_API_KEY,
            base_url=config.OPENAI_API_BASE
        )
        self.model = config.LLM_MODEL

    def summarize_conversation(self, messages: list[dict]) -> str:
        """对对话历史进行摘要"""
        conversation = "\n".join(
            f"[{m['role']}] {m['content']}" for m in messages
        )
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "你是一个记忆管理助手。请将以下对话总结为简洁的摘要，保留关键信息和用户偏好。"},
                {"role": "user", "content": f"请总结以下对话：\n{conversation}"}
            ],
            max_tokens=500
        )
        return response.choices[0].message.content

    def extract_key_info(self, text: str) -> dict:
        """从文本中提取关键信息"""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "你是一个信息提取助手。请从文本中提取关键信息，以JSON格式返回，包含 keywords(关键词列表)、entities(实体)、sentiment(情感) 字段。"},
                {"role": "user", "content": text}
            ],
            response_format={"type": "json_object"}
        )
        import json
        return json.loads(response.choices[0].message.content)

    def auto_archive(self, session_id: str, agent_id: str = "default") -> str:
        """自动归档：对短期记忆进行摘要后存入长期记忆"""
        messages = memory_service.get_short_term(session_id)
        if not messages:
            return "无需归档"

        summary = self.summarize_conversation(messages)
        memory_id = memory_service.add_long_term(
            content=summary,
            session_id=session_id,
            agent_id=agent_id,
            metadata={"summary": True, "archived_by": "memory_agent"}
        )
        return f"已归档摘要到长期记忆，ID: {memory_id}"


memory_agent = MemoryAgent()