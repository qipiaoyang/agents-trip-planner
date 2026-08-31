# 后端功能文档

## 系统架构图

![系统架构图](architecture.png)

## 技术栈

- **框架**: FastAPI
- **LLM**: DeepSeek (API 或本地 Ollama 部署)
- **工作流引擎**: LangGraph (StateGraph + 节点函数 + 条件边)
- **向量数据库**: ChromaDB
- **嵌入模型**: ChromaDB 默认 (all-MiniLM-L6-v2)
- **爬虫**: httpx + 开盘啦移动端 API
- **MCP**: 自定义 HTTP 传输的 Model Context Protocol 服务
- **数据库**: SQLite (SQLAlchemy ORM，工作流持久化)

## 目录结构

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                        # FastAPI 入口，注册所有路由
│   ├── config.py                      # 全局配置（LLM/嵌入/向量DB/爬虫/记忆/评估/工作流）
│   ├── database.py                    # 数据库基础设施 (SQLAlchemy)
│   ├── harness.py                     # LangGraph Harness 测试入口
│   ├── agents/                        # 智能体层
│   │   ├── __init__.py
│   │   ├── memory_agent.py            # 记忆管理智能体（摘要归档）
│   │   ├── analysis_agent.py          # RAG 分析智能体（检索+生成）
│   │   └── workflow/                  # 模型工作流编排框架
│   │       ├── __init__.py
│   │       ├── base.py                # 核心基类: Node/Edge/Workflow/WorkflowState
│   │       ├── nodes.py               # 节点实现: LLM/MCPTool/Router/Aggregator/Condition
│   │       ├── executor.py            # 执行引擎 (LangGraph 适配器调用)
│   │       ├── langgraph_adapter.py   # LangGraph 适配器: DAG JSON → StateGraph
│   │       ├── patterns.py            # 六大范式构造器 + 元数据
│   │       └── presets/
│   │           ├── __init__.py
│   │           └── stock_analysis.py  # A股场景的六大预置工作流
│   ├── api/                           # API 路由层
│   │   ├── __init__.py
│   │   ├── memory_api.py              # 记忆管理接口
│   │   ├── crawler_api.py             # 爬虫触发接口
│   │   ├── search_api.py              # 向量检索接口
│   │   ├── agent_api.py               # 智能体调用接口
│   │   ├── eval_api.py                # RAG 评估接口
│   │   ├── mcp_api.py                 # MCP 工具服务接口
│   │   ├── workflow_api.py            # 工作流编排接口
│   │   └── workflow_persist_api.py    # 工作流持久化接口 (保存/加载/删除)
│   ├── models/                        # 数据模型层
│   │   ├── __init__.py
│   │   ├── memory.py                  # 记忆数据模型（短期/工作/长期）
│   │   ├── stock_data.py              # 股票数据模型
│   │   ├── eval.py                    # 评估数据模型
│   │   ├── workflow.py                # 工作流数据模型 (Pydantic)
│   │   └── workflow_entity.py         # 工作流持久化 ORM 实体
│   ├── services/                      # 服务层
│   │   ├── __init__.py
│   │   ├── memory_service.py          # 三层记忆系统核心服务
│   │   ├── crawler_service.py         # 开盘啦爬取服务
│   │   ├── vector_service.py          # 向量数据库服务 (ChromaDB)
│   │   ├── embedding_service.py       # 嵌入模型服务
│   │   ├── mcp_service.py             # MCP Server 服务 (工具注册与调用)
│   │   └── eval_service.py            # RAG 评估服务
│   └── utils/                         # 工具层
│       ├── __init__.py
│       ├── retry_utils.py             # 重试机制（指数退避、超时控制、重试装饰器）
│       ├── disaster_recovery.py       # 容灾机制（多LLM后端、熔断、降级、健康检查）
│       ├── logger_utils.py            # 结构化日志系统（JSON格式、日志轮转、多级别）
│       └── agent_tracer.py            # Agent执行轨迹追踪（输入/输出/上下文/幻觉检测）
├── data/
│   ├── test_dataset.json              # RAG 评估测试数据集
│   ├── chroma/                        # ChromaDB 持久化目录
│   └── eval_reports/                  # 评估报告存储目录
├── logs/                              # 日志输出目录（自动生成）
│   ├── agent.stock_analysis.log       # Agent 日志
│   ├── workflow.log                   # 工作流日志
│   ├── llm.log                        # LLM 调用日志
│   ├── rag.log                        # RAG 检索日志
│   ├── memory.log                     # 记忆系统日志
│   └── request.log                    # API 请求日志
├── traces/                            # 轨迹文件目录（自动生成）
│   └── trace_xxxxxxxxxxxx.json        # 执行轨迹文件
├── .env.example                       # 环境变量模板
├── .env                               # 环境变量配置
└── requirements.txt                   # Python 依赖
```

## 功能模块

### 1. 记忆系统

三层记忆模型，支持智能体上下文管理。

| 层级 | 存储 | 生命周期 | 用途 |
|------|------|---------|------|
| 短期记忆 (Short-Term) | 内存字典 | 会话结束清除 | 当前对话上下文 |
| 工作记忆 (Working) | 内存 | 任务完成归档 | 任务状态、中间结果 |
| 长期记忆 (Long-Term) | ChromaDB | 永久 | 向量化的历史对话摘要 |

**API 接口:**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/memory/short-term` | 添加短期记忆 |
| GET | `/memory/short-term/{session_id}` | 获取短期记忆 |
| POST | `/memory/long-term` | 添加长期记忆 |
| POST | `/memory/long-term/search` | 向量检索长期记忆 |
| GET | `/memory/context/{session_id}` | 组装上下文 |

### 2. 开盘啦数据爬取

爬取开盘啦网站数据，清洗后向量化存入 ChromaDB。

**数据类型:**

| 类型 | 说明 | 更新频率 |
|------|------|---------|
| 龙虎榜 | 机构买卖明细 | 每日收盘后 |
| 涨停分析 | 涨停原因、连板数 | 每日收盘后 |
| 市场情绪 | 涨跌家数、封板率 | 盘中实时 |
| 热点题材 | 题材关联个股 | 每日 |
| 个股诊断 | 资金流向、技术面 | 按需 |

**API 接口:**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/crawler/crawl` | 执行爬取任务 |
| POST | `/crawler/crawl/async` | 异步爬取 |
| GET | `/crawler/stats` | 数据库统计 |

### 3. 向量检索服务 (RAG)

基于 ChromaDB 的向量检索，支持 RAG 问答。

**检索策略:**

1. 从用户输入中提取 6 位股票代码
2. 如果提取到代码，对每只股票用 `where` 条件精确查询
3. 如果精确查询无结果，回退到语义检索（用用户输入作为查询）
4. 如果语义检索也无结果，返回友好提示

**API 接口:**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/search/` | 向量检索股票数据 |
| POST | `/agent/analyze` | RAG 问答 |
| POST | `/agent/memory/archive` | 自动归档记忆 |

**RAG 流程:**

```
用户提问 → 提取股票代码 → 精确查询(where条件) → 有结果? → 是 → 组装上下文 → LLM 生成
                                 ↓ 否
                             语义检索(top_k) → 组装上下文 → LLM 生成
```

### 4. RAG 评估系统

使用本地 DeepSeek 模型作为 LLM-as-Judge，评估 RAG 系统质量。

**评估维度:**

| 类别 | 指标 | 说明 |
|------|------|------|
| 检索质量 | Context Precision | 检索结果中相关文档比例 |
| | Context Recall | 相关文档被检索到的比例 |
| | MRR | 第一个相关文档的倒数排名 |
| | Hit Rate | 检索命中率 |
| 生成质量 | Faithfulness | 回答是否基于检索上下文 |
| | Answer Relevance | 回答是否切中用户问题 |
| | Answer Correctness | 回答是否与标准答案一致 |
| | Completeness | 是否覆盖所有关键要点 |
| 系统性能 | Latency | 检索/生成/端到端延迟 |
| | Token Cost | Token 消耗量 |

**API 接口:**

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/eval/run` | 同步执行 RAG 评估 |
| POST | `/eval/run/async` | 异步执行评估 |
| GET | `/eval/dataset` | 查看测试数据集 |
| GET | `/eval/reports` | 列出历史评估报告 |
| GET | `/eval/report/{eval_id}` | 获取指定评估报告 |

### 5. MCP 工具服务

基于 HTTP 传输的 Model Context Protocol 实现，提供工具注册与调用能力。

**传输协议:**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/mcp/tools` | 列出所有可用工具 |
| POST | `/mcp/call` | 调用指定工具 |
| GET | `/mcp/sse` | SSE 长连接（可选） |
| POST | `/mcp/messages` | JSON-RPC 消息（可选） |

**内置工具:**

| 工具名 | 说明 |
|--------|------|
| `search_stock_data` | 从向量数据库检索股票相关数据（龙虎榜、资金流向、题材等） |
| `batch_backtest` | 批量回测多只股票的表现（调用 localhost:5600 回测接口） |

**工具调用方式:**

- 进程内直接调用：通过 `mcp_server.call_tool(name, args)` 直接调用（不走 HTTP，更高效）
- HTTP 远程调用：通过 `POST /mcp/call` 调用远程 MCP Server

### 6. 模型工作流编排框架 (LangGraph)

基于 **LangGraph StateGraph** 的可视化工作流编排，支持六大经典范式。
前端拖拽编排 → DAG JSON → LangGraph 适配器 → StateGraph 执行。

**六大范式:**

| 范式 | 说明 | 适用场景 |
|------|------|---------|
| Chain (链式) | A→B→C 串行执行 | 问答流水线、摘要生成 |
| Router (路由) | 根据输入动态选择路径 | 多类型问题分类 |
| Map-Reduce (映射归约) | 拆分子任务并行+归约 | 长文档摘要、批量分析 |
| Reflexion (反思) | 生成-评估-修正循环 | 高质量回答、投资策略 |
| Debate (辩论) | 多视角辩论+裁判综合 | 投资决策、多空分析 |
| Supervisor (监督者) | 监督者分配任务给工作Agent | 复杂任务编排 |

**节点类型:**

| 类型 | 节点类 | 说明 |
|------|--------|------|
| LLM 节点 | `LLMNode` | 调用 LLM + RAG 检索增强 |
| MCP 工具节点 | `MCPToolNode` | 调用 MCP Server 上的工具 |
| 路由节点 | `RouterNode` | LLM 分类路由（条件边） |
| 条件节点 | `ConditionNode` | LLM 条件评估 (pass/fail) |
| 聚合节点 | `AggregatorNode` | 多输入结果聚合 |
| 并行节点 | `ParallelNode` | 并行执行多个子任务 |

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| WorkflowState | `langgraph_adapter.py` | TypedDict 状态定义 (LangGraph 用) |
| WorkflowState (旧) | `base.py` | 传统状态类 (兼容用) |
| Node | `base.py` | 节点基类 |
| Workflow | `base.py` | 工作流定义 |
| dag_to_langgraph() | `langgraph_adapter.py` | DAG JSON → LangGraph StateGraph 转换器 |
| run_langgraph_workflow() | `langgraph_adapter.py` | LangGraph 流式执行器 |
| WorkflowExecutor | `executor.py` | 执行器入口，调用 LangGraph 适配器 |
| PatternBuilder | `patterns.py` | 六大范式快捷构造器 |

**LangGraph 执行流程:**

```
前端 DAG (nodes + edges)
    ↓
_build_workflow_from_dag()
    ↓
创建 Workflow 对象 (Node + Edge)
    ↓
workflow_executor.run()
    ↓
dag_to_langgraph()  →  StateGraph 编译
    ↓
graph.astream()  →  节点事件流 (start/end/done)
    ↓
SSE 推送到前端
```

**API 接口:**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/workflow/patterns` | 获取六大范式 + DAG 可视化数据 |
| GET | `/workflow/dag/{pattern}` | 获取指定范式 DAG 布局 |
| POST | `/workflow/run` | 执行预设范式工作流 |
| POST | `/workflow/run/stream` | SSE 流式执行预设范式 |
| POST | `/workflow/run/custom` | 执行前端拖拽编排的自定义工作流 |
| POST | `/workflow/run/custom/stream` | SSE 流式执行自定义工作流 |
| GET | `/workflow/history` | 获取执行历史 |

**SSE 事件类型:**

| 事件 | 说明 | 数据字段 |
|------|------|---------|
| `start` | 工作流开始 | `workflow_id` |
| `node_start` | 节点开始执行 | `node_id`, `node_type` |
| `node_end` | 节点执行完成 | `node_id`, `output` |
| `token` | Token 流式输出 | `node_id`, `delta` |
| `error` | 节点执行错误 | `node_id`, `error` |
| `done` | 工作流完成 | `final_output`, `total_tokens`, `latency_ms` |

### 7. 工作流持久化

基于 SQLite + SQLAlchemy，保存前端拖拽编排的工作流 DAG。

**API 接口:**

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/workflow/saved` | 获取所有已保存的工作流列表 |
| GET | `/workflow/saved/{workflow_id}` | 获取指定工作流详情 |
| POST | `/workflow/saved` | 保存新工作流 |
| PUT | `/workflow/saved/{workflow_id}` | 更新已有工作流 |
| DELETE | `/workflow/saved/{workflow_id}` | 删除工作流 |

**数据模型:**

```python
WorkflowEntity:
  - id: UUID (主键)
  - name: 工作流名称
  - description: 描述
  - nodes_json: DAG 节点 JSON 数组
  - edges_json: DAG 边 JSON 数组
  - entry_node: 入口节点ID
  - exit_node: 出口节点ID
  - max_iterations: 最大迭代次数
  - created_at: 创建时间
  - updated_at: 更新时间
```

### 8. 重试机制

基于指数退避的重试机制，支持同步和异步函数，提高系统稳定性。

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| `RetryConfig` | `retry_utils.py` | 重试配置类（最大重试次数、初始延迟、乘数、最大延迟、超时） |
| `retry` | `retry_utils.py` | 重试装饰器（支持同步和异步） |
| `LLM_RETRY_CONFIG` | `retry_utils.py` | LLM 调用默认重试配置 |

**重试策略:**

| 策略 | 说明 |
|------|------|
| 指数退避 | 延迟时间 = `initial_delay * multiplier^retry_count` |
| 最大延迟上限 | 延迟时间不超过 `max_delay` |
| 超时控制 | 每次调用有独立的 `timeout` 限制 |
| 异常过滤 | 可指定只在特定异常类型时重试 |
| HTTP状态码重试 | 可指定只在特定 HTTP 状态码时重试 |
| 回调通知 | 每次重试时可调用回调函数记录日志 |

**默认配置:**

```python
LLM_RETRY_CONFIG = RetryConfig(
    max_retries=3,
    initial_delay=1.0,      # 初始延迟 1 秒
    multiplier=2.0,         # 指数乘数
    max_delay=30.0,         # 最大延迟 30 秒
    timeout=60.0,           # 单次超时 60 秒
)
```

**使用方式:**

```python
from app.utils.retry_utils import retry, LLM_RETRY_CONFIG

# 方式1：使用默认配置装饰器
@retry(**LLM_RETRY_CONFIG.to_dict())
async def call_llm(prompt):
    # LLM 调用逻辑
    pass

# 方式2：自定义配置
@retry(max_retries=5, initial_delay=2.0)
def fetch_data(url):
    # 数据获取逻辑
    pass
```

**重试流程:**

```
调用函数 → 成功 → 返回结果
    ↓ 失败
判断是否可重试 → 否 → 抛出异常
    ↓ 是
等待指数退避时间 → 重试（最多 max_retries 次）
    ↓ 全部失败
抛出 RetryError（包含所有重试异常）
```

### 9. 容灾机制

多LLM后端切换、熔断机制和降级策略，保障系统高可用性。

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| `LLMBackend` | `disaster_recovery.py` | LLM 后端配置（名称、API Key、Base URL、模型名称） |
| `CircuitBreaker` | `disaster_recovery.py` | 熔断器（状态机：closed/open/half-open） |
| `DisasterRecovery` | `disaster_recovery.py` | 容灾管理器（后端管理、健康检查、降级策略） |

**熔断机制:**

| 状态 | 说明 | 触发条件 | 恢复条件 |
|------|------|---------|---------|
| closed | 正常状态 | 失败率 < 50% | - |
| open | 熔断状态 | 失败率 ≥ 50% 且连续失败 ≥ 3次 | 等待 60 秒后进入 half-open |
| half-open | 半开状态 | 熔断超时后 | 成功一次则恢复 closed，失败则重回 open |

**后端配置:**

```python
LLM_BACKENDS = [
    LLMBackend(
        name="deepseek",
        api_key="your-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-v4-flash",
    ),
    LLMBackend(
        name="ollama",
        api_key="ollama",
        base_url="http://localhost:11434/v1",
        model="deepseek-chat",
    ),
]
```

**容灾流程:**

```
请求 → 尝试主后端 → 成功 → 返回结果
    ↓ 失败（记录失败）
检查熔断状态 → 已熔断 → 跳过该后端
    ↓ 未熔断
尝试下一个后端 → 成功 → 返回结果
    ↓ 全部失败
使用降级响应（fallback） → 返回兜底回复
```

**降级响应生成:**

当所有后端都不可用时，系统会生成降级响应：
- 基于用户输入生成友好的提示信息
- 说明当前服务暂时不可用
- 建议用户稍后重试
- 记录降级事件到日志

**健康检查:**

定时检查后端可用性，自动更新熔断状态：
- 每隔 30 秒执行一次健康检查
- 检查方式：发送简单的测试请求
- 更新后端的健康状态和响应时间

### 10. 日志系统

结构化日志系统，支持 JSON 格式输出、多级别日志和日志轮转。

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| `JsonFormatter` | `logger_utils.py` | JSON 格式日志格式化器 |
| `StructuredLogger` | `logger_utils.py` | 结构化日志记录器基类 |
| `RequestLogger` | `logger_utils.py` | 请求级日志记录器 |
| `AgentLogger` | `logger_utils.py` | Agent 专用日志记录器 |

**日志记录器:**

| 名称 | 用途 | 日志文件 |
|------|------|---------|
| `agent_logger` | Agent 输入/输出/上下文 | `logs/agent.stock_analysis.log` |
| `workflow_logger` | 工作流执行状态 | `logs/workflow.log` |
| `llm_logger` | LLM 调用（后端、Token、耗时） | `logs/llm.log` |
| `rag_logger` | RAG 检索结果 | `logs/rag.log` |
| `memory_logger` | 记忆系统操作 | `logs/memory.log` |
| `request_logger` | API 请求日志 | `logs/request.log` |

**日志特性:**

| 特性 | 说明 |
|------|------|
| JSON 格式 | 便于日志分析和检索 |
| 日志轮转 | 按大小轮转（10MB/文件，保留5个备份） |
| 多级别 | DEBUG/INFO/WARNING/ERROR/CRITICAL |
| 结构化数据 | 支持额外字段（request_id、session_id、backend等） |
| 控制台输出 | 同时输出到控制台（简化格式） |

**日志字段:**

```json
{
  "timestamp": "2026-07-26T10:30:00.000000",
  "level": "INFO",
  "logger": "agent.stock_analysis",
  "message": "Chat request received",
  "module": "agent_api",
  "function": "chat",
  "line": 48,
  "thread_id": 14000,
  "process_id": 12345,
  "request_id": "req_abc123",
  "session_id": "user_001",
  "message_length": 50
}
```

**AgentLogger 专用方法:**

| 方法 | 说明 |
|------|------|
| `log_input(input_text, **kwargs)` | 记录输入 |
| `log_output(output_text, **kwargs)` | 记录输出 |
| `log_context(context_type, content, **kwargs)` | 记录上下文来源 |
| `log_error(error, source, **kwargs)` | 记录错误 |

### 11. Agent 执行轨迹追踪

完整的执行轨迹记录，支持输入/输出/上下文追踪和幻觉检测。

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| `TraceStep` | `agent_tracer.py` | 轨迹步骤（步骤ID、类型、时间戳、输入/输出/上下文） |
| `ExecutionTrace` | `agent_tracer.py` | 执行轨迹（轨迹ID、请求ID、会话ID、步骤列表、耗时） |
| `HallucinationDetector` | `agent_tracer.py` | 幻觉检测器（基于关键词、上下文匹配度、数字验证） |
| `AgentTracer` | `agent_tracer.py` | 轨迹追踪器（创建轨迹、添加步骤、完成轨迹、保存轨迹） |

**轨迹步骤类型:**

| 类型 | 说明 |
|------|------|
| `input` | 用户输入 |
| `llm_call` | LLM 调用 |
| `llm_output` | LLM 输出 |
| `tool_call` | 工具调用 |
| `tool_result` | 工具结果 |
| `rag_retrieval` | RAG 检索 |
| `memory_retrieval` | 记忆检索 |
| `hallucination_check` | 幻觉检测 |

**幻觉检测算法:**

| 检测项 | 权重 | 说明 |
|--------|------|------|
| 不确定性关键词 | +0.1/个 | 可能、也许、大概、据称等 |
| 上下文匹配度低 | +0.3 | 输出与上下文字符重叠 < 30% |
| 数字未在上下文出现 | +0.1/个 | 如股票代码、金额等 |
| 未验证断言 | +0.15/个 | 经分析、研究表明、数据显示等 |
| 输出过短 | +0.2 | 少于50字符 |

**判定规则:**
- 分数 > 0.5：疑似幻觉（记录 WARNING 日志）
- 分数 > 0.8：高度疑似幻觉（记录 ERROR 日志）

**轨迹文件结构:**

```json
{
  "trace_id": "trace_40215e34d551",
  "request_id": "req_abc123",
  "session_id": "user_001",
  "agent_name": "stock_analysis",
  "start_time": "2026-07-26T10:30:00.000Z",
  "end_time": "2026-07-26T10:30:02.500Z",
  "total_duration_ms": 2500.0,
  "steps": [
    {"step_id": "step_input", "step_type": "input", "input": "...", "timestamp": "..."},
    {"step_id": "step_llm_1", "step_type": "llm_call", "input": "...", "context": {"backend": "deepseek"}},
    {"step_id": "step_output", "step_type": "llm_output", "output": "...", "context": {"token_count": 150}}
  ],
  "final_output": "最终回答内容",
  "hallucination_score": 0.3,
  "confidence_score": 0.7,
  "metadata": {"total_tokens": 200, "latency_ms": 2500}
}
```

**使用方式:**

```python
from app.utils.agent_tracer import agent_tracer

# 开始轨迹
trace = agent_tracer.start_trace(
    request_id="req_abc123",
    session_id="user_001",
    input_text="用户问题",
)

# 添加步骤
agent_tracer.add_step(
    trace_id=trace.trace_id,
    step_type="llm_call",
    input="输入内容",
    output="输出内容",
    context={"backend": "deepseek"},
)

# 完成轨迹
agent_tracer.finish_trace(
    trace_id=trace.trace_id,
    final_output="最终回答",
    context="上下文信息",
)
```

### 12. 沙箱隔离机制

提供完整的执行环境隔离，确保 Agent 执行的安全性和稳定性。

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| `SandboxConfig` | `sandbox_utils.py` | 沙箱配置（超时、内存、路径、网络等） |
| `SandboxResult` | `sandbox_utils.py` | 沙箱执行结果（成功/失败、结果、错误、耗时） |
| `InputValidator` | `sandbox_utils.py` | 输入验证器（检测危险命令、路径遍历、系统调用） |
| `FileSystemGuard` | `sandbox_utils.py` | 文件系统访问守卫（允许/阻止指定路径） |
| `NetworkGuard` | `sandbox_utils.py` | 网络访问守卫（允许/阻止指定主机） |
| `Sandbox` | `sandbox_utils.py` | 沙箱隔离器（线程隔离、超时控制、资源限制） |
| `SessionSandbox` | `sandbox_utils.py` | 会话级沙箱（独立状态存储、线程安全） |
| `SandboxManager` | `sandbox_utils.py` | 沙箱管理器（管理所有会话沙箱） |

**隔离维度:**

| 维度 | 实现方式 | 说明 |
|------|---------|------|
| **线程隔离** | ThreadPoolExecutor | 每个 Agent 在独立线程中执行 |
| **超时控制** | future.result(timeout) | 默认 60 秒超时，自动终止 |
| **输入验证** | InputValidator | 检测危险命令、路径遍历、系统调用 |
| **文件系统** | FileSystemGuard | 可配置允许/阻止的文件路径 |
| **网络访问** | NetworkGuard | 可配置允许/阻止的外部主机 |
| **会话隔离** | SessionSandbox | 每个会话独立状态，互不干扰 |
| **并发控制** | max_workers=4 | 限制同时执行的沙箱数量 |

**输入验证规则:**

| 检测项 | 模式 | 说明 |
|--------|------|------|
| 危险命令 | `rm\s+-rf`, `del\s+/f`, `format\s+` | 防止恶意文件删除 |
| 路径遍历 | `(\.\./)+` | 防止访问上级目录 |
| 系统调用 | `system\(`, `exec\(`, `eval\(`, `subprocess`, `os\.system`, `__import__` | 防止执行系统命令 |
| 协议攻击 | `file://`, `ssh://` | 防止协议跳转攻击 |
| 输入长度 | > 10000 字符 | 防止输入过长 |

**配置项:**

```python
# 默认配置
SANDBOX_ENABLED = True              # 是否启用沙箱
SANDBOX_MAX_EXECUTION_TIME = 60.0   # 最大执行时间（秒）
SANDBOX_MAX_MEMORY_MB = 256         # 最大内存（MB）
SANDBOX_MAX_CPU_SECONDS = 30.0      # 最大CPU时间（秒）
SANDBOX_ALLOWED_PATHS = ["./data", "./logs", "./traces"]  # 允许访问的路径
SANDBOX_BLOCKED_PATHS = []          # 阻止访问的路径
SANDBOX_ALLOWED_HOSTS = ["api.deepseek.com", "localhost", "127.0.0.1"]  # 允许访问的主机
SANDBOX_BLOCKED_HOSTS = []          # 阻止访问的主机
SANDBOX_ALLOW_NETWORK = True        # 是否允许网络访问
SANDBOX_ALLOW_FILE_READ = True      # 是否允许文件读取
SANDBOX_ALLOW_FILE_WRITE = True     # 是否允许文件写入
SANDBOX_ALLOW_SUBPROCESS = False    # 是否允许子进程
```

**使用方式:**

```python
from app.utils.sandbox_utils import sandbox_manager, SandboxResult

# 在会话沙箱中执行函数（同步）
result: SandboxResult = sandbox_manager.run_in_session(
    session_id="user_001",
    func=my_function,
    arg1="value1",
    arg2="value2",
)

# 在会话沙箱中执行函数（异步）
result: SandboxResult = await sandbox_manager.arun_in_session(
    session_id="user_001",
    func=my_async_function,
    arg1="value1",
)

# 检查执行结果
if result.success:
    print(result.result)
else:
    print(f"执行失败: {result.error}")
```

**Harness 集成:**

`harness.py` 中的 `run_agent` 函数已集成沙箱隔离：

```python
async def run_agent(pattern: str, input_text: str, session_id: str = "default"):
    """运行指定的 Agent（带沙箱隔离）"""
    if config.SANDBOX_ENABLED:
        sandbox_result: SandboxResult = await sandbox_manager.arun_in_session(
            session_id=session_id,
            func=_execute_agent_workflow,
            pattern=pattern,
            input_text=input_text,
            session_id=session_id,
        )
        if sandbox_result.success:
            return sandbox_result.result
        else:
            return {"error": sandbox_result.error}
    else:
        return await _execute_agent_workflow(pattern, input_text, session_id)
```

**环境变量配置:**

```bash
# 沙箱配置
SANDBOX_ENABLED=true
SANDBOX_MAX_EXECUTION_TIME=60
SANDBOX_MAX_MEMORY_MB=256
SANDBOX_MAX_CPU_SECONDS=30
SANDBOX_ALLOWED_PATHS=./data,./logs,./traces
SANDBOX_BLOCKED_PATHS=
SANDBOX_ALLOWED_HOSTS=api.deepseek.com,localhost,127.0.0.1
SANDBOX_BLOCKED_HOSTS=
SANDBOX_ALLOW_NETWORK=true
SANDBOX_ALLOW_FILE_READ=true
SANDBOX_ALLOW_FILE_WRITE=true
SANDBOX_ALLOW_SUBPROCESS=false
```

### 13. LangGraph Harness

LangGraph Harness 是 LangGraph 的测试框架，用于构建和测试 LangGraph 应用。

**核心组件:**

| 组件 | 文件 | 说明 |
|------|------|------|
| `StockAnalysisState` | `harness.py` | Harness 状态定义（messages、session_id、output） |
| `retrieve` | `harness.py` | RAG 检索节点（从向量库检索股票数据） |
| `analyze` | `harness.py` | LLM 分析节点（调用 LLM 生成分析报告） |
| `build_stock_analysis_graph` | `harness.py` | 构建股票分析工作流图 |

**工作流定义:**

```python
# 状态定义
class StockAnalysisState(TypedDict):
    messages: list[BaseMessage]
    session_id: str
    output: str

# 工作流构建
workflow = StateGraph(StockAnalysisState)
workflow.add_node("retrieve", retrieve)     # RAG 检索
workflow.add_node("analyze", analyze)       # LLM 分析
workflow.set_entry_point("retrieve")
workflow.add_edge("retrieve", "analyze")
workflow.add_edge("analyze", END)

# 编译执行
graph = workflow.compile()
result = await graph.ainvoke({
    "messages": [HumanMessage(content="分析股票 300001")],
    "session_id": "test_session",
})
```

**Harness 特性:**

| 特性 | 说明 |
|------|------|
| 集成记忆系统 | 自动检索历史记忆作为上下文 |
| 集成容灾机制 | 多后端切换和降级策略 |
| 集成日志追踪 | 详细的日志记录和执行轨迹 |
| 可观测性 | 支持 LangGraph Studio 调试 |

**启动方式:**

```bash
# 启动 LangGraph Studio（需要安装 langgraph-cli）
langgraph up --host localhost --port 8123

# 使用 langgraph-sdk 连接
python -m app.harness
```

## 配置说明

### 环境变量 (.env)

```bash
# DeepSeek LLM (主后端)
DEEPSEEK_API_BASE=https://api.deepseek.com/v1
DEEPSEEK_API_KEY=your-deepseek-key
DEEPSEEK_MODEL=deepseek-v4-flash

# Ollama LLM (备用后端)
OLLAMA_API_BASE=http://localhost:11434/v1
OLLAMA_API_KEY=ollama
OLLAMA_MODEL=deepseek-chat

# ChromaDB
CHROMA_PERSIST_DIR=./data/chroma
CHROMA_COLLECTION_STOCK=stock_data
CHROMA_COLLECTION_MEMORY=agent_memory

# 向量分块
CHUNK_SIZE=500
CHUNK_OVERLAP=50

# 爬虫
CRAWLER_TIMEOUT=30

# MCP
MCP_BASE_URL=http://localhost:8000/mcp

# 回测 API
BACKTEST_API_URL=http://localhost:5600/api/backtest

# 数据库 (SQLite)
DATABASE_URL=sqlite:///./data/app.db

# 服务器
HOST=0.0.0.0
PORT=8000
DEBUG=true

# 重试配置
RETRY_MAX_RETRIES=3
RETRY_INITIAL_DELAY=1.0
RETRY_MULTIPLIER=2.0
RETRY_MAX_DELAY=30.0
RETRY_TIMEOUT=60.0

# 容灾配置
CIRCUIT_BREAKER_FAILURE_THRESHOLD=3
CIRCUIT_BREAKER_FAILURE_RATE=0.5
CIRCUIT_BREAKER_OPEN_TIMEOUT=60
HEALTH_CHECK_INTERVAL=30

# 日志配置
LOG_LEVEL=INFO
LOG_DIR=./logs
LOG_MAX_SIZE=10485760
LOG_BACKUP_COUNT=5

# 轨迹配置
TRACE_DIR=./traces
TRACES_ENABLED=true
```

## 启动方式

```bash
# 1. 安装依赖
cd backend
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 编辑 .env 填入 API KEY

# 3. 启动后端
python -m app.main
```

启动后访问 `http://localhost:8000/docs` 查看 Swagger API 文档。

## 依赖清单

| 包 | 用途 |
|----|------|
| `fastapi` | Web 框架 |
| `uvicorn` | ASGI 服务器 |
| `langgraph>=1.2.9` | 工作流图执行引擎 |
| `langchain-core>=1.5.1` | LangChain 核心 |
| `langgraph-cli` | LangGraph Harness 和 Studio 工具 |
| `langgraph-sdk` | LangGraph SDK（连接 Studio） |
| `chromadb==0.4.24` | 向量数据库 |
| `openai` | OpenAI 兼容 LLM 客户端 |
| `httpx` | 异步 HTTP 客户端 |
| `sqlalchemy` | ORM 框架 |
| `pydantic` | 数据校验 |
| `langchain-text-splitters` | 文本分块 |
| `requests` | HTTP 请求 |
