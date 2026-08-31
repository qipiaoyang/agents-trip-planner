# 前端功能文档

## 技术栈

- **框架**: React 18 + TypeScript
- **构建工具**: Vite
- **路由**: React Router DOM
- **HTTP**: Axios
- **可视化**: SVG (原生绘制 DAG 流程图)

## 目录结构

```
frontend/
├── src/
│   ├── main.tsx                       # React 应用入口
│   ├── App.tsx                        # 根组件 (BrowserRouter)
│   ├── router/
│   │   └── index.tsx                  # 路由配置
│   ├── views/
│   │   └── WorkflowView.tsx           # 工作流编排可视化页面
│   ├── services/
│   │   └── workflowService.ts          # 工作流 API 服务封装
│   └── types/
│       └── workflow.ts                # 工作流类型定义
├── index.html                         # HTML 入口
├── package.json                       # npm 依赖配置
├── vite.config.ts                     # Vite 构建配置
└── tsconfig.json                      # TypeScript 配置
```

## 功能模块

### 1. 工作流可视化编排页面

核心页面，支持六大范式的可视化展示、拖拽编辑和执行。

**页面地址:** `http://localhost:5173/workflow`

#### 1.1 范式选择卡片

展示六大经典范式，点击切换：

| 范式 | 图标 | 说明 |
|------|------|------|
| Chain (链式) | → | 串行执行：A→B→C |
| Router (路由) | ⇉ | 条件路由：动态选择路径 |
| Map-Reduce (映射归约) | ⇶ | 并行处理+归约汇总 |
| Reflexion (反思) | ↻ | 生成-评估-修正循环 |
| Debate (辩论) | ⇄ | 多视角辩论+裁判 |
| Supervisor (监督者) | ⬆ | 监督者分配+工作Agent |

#### 1.2 DAG 可视化画布

使用 SVG 原生绘制，支持以下交互：

**拖拽交互:**

| 功能 | 操作方式 |
|------|---------|
| 移动节点 | 鼠标按住节点拖拽，实时更新位置 |
| 创建连线 | 从节点底部 ○ 拖拽到目标节点顶部 ○ |
| 删除连线 | 点击连线即可删除 |
| 添加节点 | 点击顶部节点面板 (LLM/TOOL/ROUTE/MERGE/CHECK/PARA) |
| 删除节点 | 选中节点后点击"删除选中节点" |
| 重置布局 | 点击"重置布局"恢复范式初始结构 |

**视觉元素:**

- **网格背景** - 点阵网格画布，定位清晰
- **节点类型颜色** - 不同类型节点用不同颜色标识
- **选中高亮** - 选中节点显示外发光描边
- **拖拽预览** - 连线拖拽时显示蓝色虚线临时连线
- **端口悬停** - 鼠标悬停输入端口时变蓝高亮
- **条件标签** - 条件边显示带背景框的标签
- **DAG 统计** - 实时显示节点数、连线数、选中节点

**节点类型:**

| 类型 | 颜色 | 标签 | 说明 |
|------|------|------|------|
| LLM | #1890ff 蓝色 | LLM | LLM 调用节点 |
| TOOL | #52c41a 绿色 | TOOL | 工具调用节点 |
| ROUTER | #fa8c16 橙色 | ROUTE | 路由分类节点 |
| AGGREGATOR | #722ed1 紫色 | MERGE | 结果聚合节点 |
| CONDITION | #eb2f96 粉色 | CHECK | 条件判断节点 |
| PARALLEL | #13c2c2 青色 | PARA | 并行执行节点 |

#### 1.3 执行与结果展示

点击"执行工作流"按钮，将当前画布上的 DAG 结构 (nodes + edges) 提交到后端 `/workflow/run/custom` 接口执行。

**结果展示:**
- 节点执行时间线（按执行顺序展示每个节点的输出、类型标签、耗时）
- 最终输出高亮区域
- 统计信息（总耗时、Token 消耗、节点数）

### 2. API 服务封装

`workflowService.ts` 封装了所有工作流相关的 API 调用：

| 方法 | 说明 |
|------|------|
| `getPatterns()` | 获取六大范式 + DAG 可视化数据 |
| `getDag(pattern)` | 获取指定范式 DAG 布局 |
| `runWorkflow(req)` | 执行预设范式工作流 |
| `runCustomWorkflow(req)` | 执行自定义拖拽编排工作流 |
| `getHistory(limit)` | 获取执行历史 |

### 3. 类型定义

`workflow.ts` 定义了所有前端类型：

| 类型 | 说明 |
|------|------|
| `PatternType` | 范式类型枚举 |
| `NodeType` | 节点类型枚举 |
| `DagNode` | DAG 节点数据 (含坐标、尺寸) |
| `DagEdge` | DAG 边数据 (含条件) |
| `PatternMeta` | 范式元数据 |
| `NodeResult` | 节点执行结果 |
| `WorkflowRunResult` | 工作流执行结果 |
| `WorkflowRunRequest` | 预设工作流执行请求 |
| `CustomWorkflowRunRequest` | 自定义工作流执行请求 |

## 配置说明

### Vite 配置 (vite.config.ts)

- API 代理: `/api` → `http://localhost:8000`
- 端口: 5173

### 路由配置 (router/index.tsx)

| 路径 | 组件 | 说明 |
|------|------|------|
| `/` | - | 首页占位 |
| `/workflow` | WorkflowView | 工作流编排页面 |

## 启动方式

```bash
# 1. 安装依赖
cd frontend
npm install

# 2. 启动开发服务器
npm run dev
```

访问 `http://localhost:5173/workflow` 使用工作流编排页面。

## 数据流

```
范式选择 → 加载预设 DAG 布局
    ↓
用户拖拽编辑 (移动节点/连线/增删节点)
    ↓
点击执行 → POST /workflow/run/custom
{
  input: "用户输入文本",
  nodes: [所有节点数据],
  edges: [所有边数据]
}
    ↓
后端构建 Workflow → 执行 → 返回结果
    ↓
前端展示节点时间线 + 最终输出
```
