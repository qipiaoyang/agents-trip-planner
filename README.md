# HelloAgents 多智能体系统

基于 **FastAPI + LangGraph + ChromaDB** 的后端与 **React 18 + TypeScript + Vite** 的前端构建的多智能体（Multi-Agent）系统，面向 A 股场景提供 RAG 问答、向量检索、数据爬取、记忆管理以及可视化的模型工作流编排能力。

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                         前端 (React)                          │
│  ChatView 对话页  ──  WorkflowView 工作流可视化编排页          │
└───────────────┬───────────────────────────────┬─────────────┘
                │ HTTP / SSE                      │ HTTP
                ▼                                ▼
┌─────────────────────────────────────────────────────────────┐
│                     后端 (FastAPI :8000)                     │
│  API 路由层 (api/)  →  服务层 (services/)  →  智能体层 (agents/) │
│  ├─ 记忆 / 爬虫 / 检索 / 评估 / MCP / 工作流 / 持久化           │
│  ├─ LangGraph 工作流引擎（六大范式 + 节点编排）                  │
│  └─ 容灾 / 重试 / 日志 / 轨迹 / 沙箱 等横切能力                 │
└───────┬───────────────┬──────────────┬────────────┬─────────┘
        ▼               ▼              ▼            ▼
   ChromaDB        SQLite        DeepSeek/Ollama   开盘啦爬虫
  (向量检索/记忆)  (工作流持久化)    (LLM 主/备后端)  (数据源)
```

- **后端**：`backend/`，FastAPI 服务，默认端口 `8000`，Swagger 文档见 `http://localhost:8000/docs`。
- **前端**：`frontend/`，Vite 开发服务器，默认端口 `5173`，`/api` 代理到后端。
- 详细架构图见 [backend/architecture.png](backend/architecture.png)。

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端框架 | FastAPI + Uvicorn |
| 工作流引擎 | LangGraph（StateGraph + 节点函数 + 条件边） |
| LLM | DeepSeek（主）、Ollama（备），OpenAI 兼容接口 |
| 向量数据库 | ChromaDB |
| 关系数据库 | SQLite + SQLAlchemy（工作流持久化） |
| 爬虫 | httpx + 开盘啦移动端 API |
| MCP | 自定义 HTTP 传输的 Model Context Protocol 服务 |
| 前端框架 | React 18 + TypeScript |
| 前端构建 | Vite |
| 前端路由/请求 | React Router DOM + Axios |
| 可视化 | SVG 原生绘制 DAG 流程图 |

## 目录结构

```
helloagents-trip-planner/
├── backend/                          # 后端服务
│   ├── app/
│   │   ├── main.py                   # FastAPI 入口，注册所有路由
│   │   ├── config.py                 # 全局配置
│   │   ├── database.py               # SQLAlchemy 基础设施
│   │   ├── harness.py                # LangGraph Harness 测试入口
│   │   ├── agents/                   # 智能体层（记忆/分析 + 工作流编排框架）
│   │   │   ├── memory_agent.py
│   │   │   ├── analysis_agent.py
│   │   │   └── workflow/             # Node/Edge/Workflow + LangGraph 适配器 + 六大范式
│   │   ├── api/                      # 路由层（memory/crawler/search/agent/eval/mcp/workflow/...）
│   │   ├── models/                   # 数据模型层（memory/stock_data/eval/workflow/...）
│   │   ├── services/                 # 服务层（memory/crawler/vector/embedding/mcp/eval）
│   │   └── utils/                    # 工具层（重试/容灾/日志/轨迹/沙箱）
│   ├── data/                         # ChromaDB 持久化 + 测试数据集
│   ├── traces/                       # Agent 执行轨迹（自动生成）
│   ├── .env.example                  # 环境变量模板
│   └── requirements.txt              # Python 依赖
└── frontend/                         # 前端应用
    ├── src/
    │   ├── main.tsx                  # 应用入口
    │   ├── App.tsx                   # 根组件（BrowserRouter）
    │   ├── router/index.tsx          # 路由配置
    │   ├── views/
    │   │   ├── ChatView.tsx          # 对话页
    │   │   └── WorkflowView.tsx      # 工作流可视化编排页
    │   ├── services/workflowService.ts # API 服务封装
    │   └── types/workflow.ts         # 类型定义
    ├── index.html
    ├── vite.config.ts                # Vite 配置（端口 5173 + /api 代理）
    └── package.json
```

## 核心功能

### 后端模块

| 模块 | 说明 |
|------|------|
| 记忆系统 | 三层记忆模型（短期 / 工作 / 长期），长期记忆向量化存入 ChromaDB |
| 数据爬取 | 开盘啦数据（龙虎榜 / 涨停分析 / 市场情绪 / 热点题材 / 个股诊断） |
| 向量检索 (RAG) | 股票代码精确查询 → 语义检索回退 → LLM 生成 |
| RAG 评估 | LLM-as-Judge，评估检索质量 / 生成质量 / 系统性能 |
| MCP 工具服务 | HTTP 传输，内置 `search_stock_data`、`batch_backtest` 等工具 |
| 工作流编排 | LangGraph 六大范式（Chain / Router / Map-Reduce / Reflexion / Debate / Supervisor），SSE 流式执行 |
| 工作流持久化 | SQLite 保存前端拖拽编排的 DAG |
| 重试机制 | 指数退避、超时控制、异常过滤 |
| 容灾机制 | 多 LLM 后端切换、熔断、降级、健康检查 |
| 日志系统 | JSON 结构化日志、日志轮转、多级别 |
| 轨迹追踪 | 输入/输出/上下文追踪 + 幻觉检测 |
| 沙箱隔离 | 线程隔离、超时控制、输入验证、文件/网络守卫 |

### 前端页面

| 路由 | 页面 | 说明 |
|------|------|------|
| `/` | ChatView | 智能体对话，调用 `/agent/chat`，带会话记忆 |
| `/workflow` | WorkflowView | 工作流可视化编排：范式选择、DAG 拖拽编辑、执行与结果展示 |

## 快速开始

### 1. 启动后端

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env    # 编辑 .env 填入 API Key
python -m app.main      # 默认 http://localhost:8000
```

### 2. 启动前端

```bash
cd frontend
npm install
npm run dev             # 默认 http://localhost:5173
```

访问：
- 对话页：`http://localhost:5173/`
- 工作流编排页：`http://localhost:5173/workflow`
- API 文档：`http://localhost:8000/docs`

## 环境变量（backend/.env）

主要配置项（完整见 [.env.example](backend/.env.example)）：

```bash
# LLM
DEEPSEEK_API_BASE=https://api.deepseek.com/v1
DEEPSEEK_API_KEY=your-deepseek-api-key
DEEPSEEK_MODEL=deepseek-v4-flash
OLLAMA_API_BASE=http://localhost:11434/v1

# 向量数据库
CHROMA_PERSIST_DIR=./data/chroma

# 数据库
DATABASE_URL=sqlite:///./data/app.db

# 爬虫
CRAWLER_INTERVAL_HOURS=24
CRAWLER_TIMEOUT=30

# 回测 / MCP
BACKTEST_API_URL=http://localhost:5600/api/backtest
MCP_BASE_URL=http://localhost:8000/mcp
```

## 前后端交互

```
ChatView ──POST /agent/chat────────────────────────────► 分析智能体 ──► LLM
WorkflowView ──POST /workflow/run/custom (DAG)────────► LangGraph 引擎 ──SSE──► 节点事件流
          ──GET /workflow/patterns───────────────────► 六大范式元数据
          ──POST /workflow/saved (保存/加载)──────────► SQLite 持久化
```

- 前端通过 Axios 直连 `http://localhost:8000`，开发环境亦可经 Vite 代理 `/api`。
- 工作流执行支持普通请求与 SSE 流式（`/workflow/run/stream`）两种方式。

## 详细文档

- [后端功能文档](backend/BACKEND.md)
- [前端功能文档](frontend/FRONTEND.md)
