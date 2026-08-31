"""工作流节点实现 - LLM/Tool/Router/Aggregator/Condition"""
import time
import json
import re
from typing import Any, List, Callable
from openai import OpenAI
from app.config import config
from app.agents.workflow.base import Node, NodeType, WorkflowState
from app.services.vector_service import vector_service


def _strip_think(text: str) -> str:
    """过滤 DeepSeek R1 的 <think>...</think> 思考标签"""
    if not text:
        return ""
    # 移除 think 标签及其内容
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    # 如果没有闭合标签，截取 </think> 之后的内容
    if "</think>" in text:
        text = text.split("</think>")[-1]
    return text.strip()


class LLMNode(Node):
    """LLM调用节点 - 调用本地DeepSeek模型"""

    _client = None

    def __init__(self, node_id: str, prompt: str = "", name: str = "", **kwargs):
        super().__init__(node_id, NodeType.LLM, name, prompt, kwargs)
        if LLMNode._client is None:
            LLMNode._client = OpenAI(
                api_key=config.DEEPSEEK_API_KEY,
                base_url=config.DEEPSEEK_API_BASE
            )
        self.model = config.DEEPSEEK_MODEL
        self.system_prompt = kwargs.get("system_prompt", "你是一个专业的A股市场分析助手。")
        self.max_tokens = kwargs.get("max_tokens", 2000)

    async def execute(self, state: WorkflowState) -> str:
        """执行LLM调用，将上游输出作为输入。会先查向量库（RAG检索），把检索结果作为上下文喂给LLM。"""
        # 获取上游节点的输出作为上下文
        context = state.get_context_chain(exclude=[self.id])
        user_input = state.get_last_output()

        full_prompt = self.prompt

        # ── RAG 检索：从用户输入中提取股票代码，精确查询向量库 ──
        rag_context = self._retrieve_rag_context(user_input)
        if rag_context:
            full_prompt += f"\n\n## 检索到的数据（来自向量库）\n{rag_context}"

        if context:
            full_prompt += f"\n\n## 上游上下文\n{context}"
        full_prompt += f"\n\n## 当前输入\n{user_input}"

        resp = self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": full_prompt}
            ],
            max_tokens=self.max_tokens
        )
        result = resp.choices[0].message.content
        # 过滤 R1 推理模型的思考标签
        result = _strip_think(result)
        # 记录token消耗
        if hasattr(resp, "usage") and resp.usage:
            state.metadata[f"{self.id}_tokens"] = resp.usage.total_tokens
        return result

    def _retrieve_rag_context(self, user_input: str) -> str:
        """从向量库检索与用户输入相关的数据，返回格式化后的上下文文本。

        策略：
        1. 从输入中提取6位股票代码。如果提取到，对每个代码用 where 条件精确查询。
        2. 如果精确查询没有结果，回退到语义检索（用用户输入作为查询）。
        3. 如果语义检索也没有结果，返回提示信息。
        """
        if not user_input:
            return ""

        codes = re.findall(r"(?<!\d)(00\d{4}|30\d{4}|60\d{4}|68\d{4}|88\d{4})(?!\d)", user_input)
        codes = list(dict.fromkeys(codes))

        retrieved = []
        if codes:
            for code in codes:
                try:
                    hits = vector_service.search_stock_data(
                        "资金流向", where={"stock_code": code}, top_k=5
                    )
                    retrieved.extend(hits)
                except Exception as e:
                    retrieved.append({
                        "content": f"[查询 {code} 失败: {e}]",
                        "metadata": {},
                        "score": 0.0,
                        "id": ""
                    })

            if not retrieved:
                try:
                    retrieved = vector_service.search_stock_data(user_input, top_k=5)
                except Exception as e:
                    return f"[向量检索失败: {e}]"
        else:
            try:
                retrieved = vector_service.search_stock_data(user_input, top_k=5)
            except Exception as e:
                return f"[向量检索失败: {e}]"

        if not retrieved:
            return "[未检索到相关数据]。提示：如果查询的股票未出现在当日龙虎榜中，可能无法获取资金流向数据。"

        lines = []
        for i, r in enumerate(retrieved, 1):
            doc = r.get("content", "") or ""
            meta = r.get("metadata", {}) or {}
            score = r.get("score", 0.0)
            stock_code = meta.get("stock_code", "")
            stock_name = meta.get("stock_name", "")
            date = meta.get("date", "")
            header = f"[{i}] "
            if stock_code:
                header += f"{stock_code} {stock_name} "
            if date:
                header += f"({date}) "
            header += f"相似度={score:.3f}"
            lines.append(f"{header}\n{doc}")
        return "\n\n".join(lines)


class ToolNode(Node):
    """工具调用节点 - 调用自定义函数"""

    def __init__(self, node_id: str, tool_fn: Callable, name: str = "", **kwargs):
        super().__init__(node_id, NodeType.TOOL, name, "", kwargs)
        self.tool_fn = tool_fn

    async def execute(self, state: WorkflowState) -> Any:
        """执行工具函数"""
        return self.tool_fn(state)


class RouterNode(Node):
    """路由节点 - LLM分类后选择路径"""

    _client = None

    def __init__(self, node_id: str, routes: dict, prompt: str = "", name: str = "", **kwargs):
        super().__init__(node_id, NodeType.ROUTER, name, prompt, kwargs)
        self.routes = routes  # {"路由标签": "目标节点ID"}
        if RouterNode._client is None:
            RouterNode._client = OpenAI(
                api_key=config.DEEPSEEK_API_KEY,
                base_url=config.DEEPSEEK_API_BASE
            )
        self.model = config.DEEPSEEK_MODEL

    async def execute(self, state: WorkflowState) -> dict:
        """LLM判断路由方向"""
        route_keys = list(self.routes.keys())
        user_input = state.get_last_output()

        prompt = self.prompt or f"""请分析以下问题，判断它属于哪个类别。
可选类别: {route_keys}

用户输入: {user_input}

只输出类别名称，不要其他内容。"""

        resp = self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "你是分类助手，只输出类别名称。"},
                {"role": "user", "content": prompt}
            ],
            max_tokens=500
        )
        route_label = _strip_think(resp.choices[0].message.content)

        # 模糊匹配
        matched = None
        for key in route_keys:
            if key in route_label or route_label in key:
                matched = key
                break
        if not matched:
            matched = route_keys[0]

        return {"route": matched, "target": self.routes[matched]}


class AggregatorNode(Node):
    """聚合节点 - 合并多个上游节点的输出"""

    def __init__(self, node_id: str, agg_fn: Callable = None, prompt: str = "", name: str = "", **kwargs):
        super().__init__(node_id, NodeType.AGGREGATOR, name, prompt, kwargs)
        self.agg_fn = agg_fn  # 自定义聚合函数（可选）
        # 如果没有自定义函数，用LLM聚合
        if not self.agg_fn:
            self._client = OpenAI(
                api_key=config.DEEPSEEK_API_KEY,
                base_url=config.DEEPSEEK_API_BASE
            )
            self.model = config.DEEPSEEK_MODEL

    async def execute(self, state: WorkflowState) -> str:
        """聚合上游所有输出"""
        # 收集所有依赖节点的输出
        inputs = []
        for dep_id in self.dependencies:
            out = state.get_output(dep_id)
            if out:
                inputs.append(f"## {dep_id}\n{out}")

        if not inputs:
            return "无可聚合数据"

        combined = "\n\n".join(inputs)

        # 自定义聚合函数
        if self.agg_fn:
            return self.agg_fn(combined, state)

        # LLM聚合
        prompt = self.prompt or f"请综合以下多个分析结果，给出统一的结论：\n\n{combined}"
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "你是综合分析助手，请整合多方面信息。"},
                {"role": "user", "content": prompt}
            ],
            max_tokens=2000
        )
        return _strip_think(resp.choices[0].message.content)


class ConditionNode(Node):
    """条件判断节点 - 评估上游输出是否满足条件"""

    _client = None

    def __init__(self, node_id: str, condition_desc: str = "", prompt: str = "", name: str = "", **kwargs):
        super().__init__(node_id, NodeType.CONDITION, name, prompt, kwargs)
        self.condition_desc = condition_desc
        if ConditionNode._client is None:
            ConditionNode._client = OpenAI(
                api_key=config.DEEPSEEK_API_KEY,
                base_url=config.DEEPSEEK_API_BASE
            )
        self.model = config.DEEPSEEK_MODEL

    async def execute(self, state: WorkflowState) -> str:
        """评估条件，返回 'pass' 或 'fail'"""
        last_output = state.get_last_output()
        condition = self.condition_desc or self.prompt

        prompt = f"""请评估以下内容是否满足条件。

## 评估条件
{condition}

## 待评估内容
{last_output}

满足条件输出 pass，不满足输出 fail。只输出一个词。"""

        resp = self._client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": "你是评估助手，只输出 pass 或 fail。"},
                {"role": "user", "content": prompt}
            ],
            max_tokens=500
        )
        result = _strip_think(resp.choices[0].message.content).strip().lower()
        return "pass" if "pass" in result else "fail"


class MCPToolNode(Node):
    """MCP 工具节点 - 调用 MCP Server 上的工具

    支持两种模式:
    1. 静态参数: 在节点配置中直接指定工具名和参数
    2. 动态参数: 从上游输出/用户输入中提取参数
    """

    def __init__(
        self,
        node_id: str,
        tool_name: str = "",
        tool_args: dict = None,
        name: str = "",
        prompt: str = "",
        extract_from_input: bool = False,
        mcp_base_url: str = "",
        **kwargs
    ):
        config = kwargs.copy()
        config['tool_name'] = tool_name
        config['tool_args'] = tool_args or {}
        config['extract_from_input'] = extract_from_input
        config['mcp_base_url'] = mcp_base_url or getattr(config, 'MCP_BASE_URL', 'http://localhost:8000/mcp')
        super().__init__(node_id, NodeType.MCP_TOOL, name, prompt, config)
        self.tool_name = tool_name
        self.tool_args = tool_args or {}
        self.extract_from_input = extract_from_input
        self.mcp_base_url = mcp_base_url or getattr(config, 'MCP_BASE_URL', 'http://localhost:8000/mcp')

    async def execute(self, state: WorkflowState) -> str:
        """调用 MCP 工具

        优先使用进程内的 mcp_server 实例直接调用（不走 HTTP，更高效可靠）。
        只有当 use_remote=True 时才通过 HTTP 调用远程 MCP Server。
        """
        tool_name = self.tool_name
        tool_args = dict(self.tool_args)

        # 如果配置了从输入中提取参数，则用 LLM 从用户输入中提取
        if self.extract_from_input:
            user_input = state.get_last_output()
            extracted = self._extract_args_with_llm(user_input, tool_name)
            if extracted:
                tool_args.update(extracted)

        # 优先走本地 mcp_server 实例
        use_remote = getattr(self, 'use_remote', False)
        try:
            if use_remote:
                import requests as req_lib
                resp = req_lib.post(
                    f"{self.mcp_base_url}/call",
                    json={"name": tool_name, "arguments": tool_args},
                    timeout=120,
                )
                resp.raise_for_status()
                result = resp.json()
            else:
                from app.services.mcp_service import mcp_server
                result = mcp_server.call_tool(tool_name, tool_args)

            if result.get("isError"):
                error_text = self._extract_text(result)
                return f"[MCP工具调用失败] {error_text}"

            return self._extract_text(result)
        except Exception as e:
            return f"[MCP工具调用异常] {str(e)}"

    def _extract_text(self, mcp_result: dict) -> str:
        """从 MCP 结果中提取文本内容"""
        content = mcp_result.get("content", [])
        texts = []
        for item in content:
            if item.get("type") == "text":
                texts.append(item.get("text", ""))
        return "\n".join(texts)

    def _extract_args_with_llm(self, user_input: str, tool_name: str) -> dict:
        """用 LLM 从用户输入中提取工具参数，返回参数字典"""
        # 先获取工具的 schema（优先本地）
        use_remote = getattr(self, 'use_remote', False)
        try:
            if use_remote:
                import requests as req_lib
                tools_resp = req_lib.get(f"{self.mcp_base_url}/tools", timeout=10)
                tools_resp.raise_for_status()
                tools_data = tools_resp.json().get("tools", [])
            else:
                from app.services.mcp_service import mcp_server
                tools_data = mcp_server.list_tools()
            tool_info = next((t for t in tools_data if t["name"] == tool_name), None)
            if not tool_info:
                return {}
            schema = tool_info.get("inputSchema", {})
        except Exception:
            return {}

        # 用 LLM 提取参数
        schema_str = json.dumps(schema, ensure_ascii=False, indent=2)
        prompt = f"""请从以下用户输入中提取调用工具「{tool_name}」所需的参数。

## 工具参数Schema
{schema_str}

## 用户输入
{user_input}

## 输出要求
只输出JSON格式的参数字典，不要其他内容。例如:
{{"codes": ["300001", "300002"]}}"""

        try:
            resp = LLMNode._client.chat.completions.create(
                model=config.DEEPSEEK_MODEL,
                messages=[
                    {"role": "system", "content": "你是参数提取助手，只输出JSON。"},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0,
            )
            text = _strip_think(resp.choices[0].message.content).strip()
            # 尝试解析 JSON
            if text.startswith("```"):
                text = text.strip("`")
                if text.startswith("json"):
                    text = text[4:]
                text = text.strip()
            return json.loads(text)
        except Exception:
            return {}
