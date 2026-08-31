import { useState, useEffect, useRef, useCallback } from 'react'
import type { ReactNode, CSSProperties } from 'react'
import { workflowService, type SavedWorkflow } from '../services/workflowService'
import type { PatternMeta, PatternType, WorkflowRunResult, DagNode, DagEdge, NodeType } from '../types/workflow'

const NODE_COLORS: Record<string, string> = {
  llm: '#1890ff',
  tool: '#52c41a',
  router: '#fa8c16',
  aggregator: '#722ed1',
  condition: '#eb2f96',
  parallel: '#13c2c2',
  mcp_tool: '#faad14',
}

const NODE_ICONS: Record<string, string> = {
  llm: 'LLM',
  tool: 'TOOL',
  router: 'ROUTE',
  aggregator: 'MERGE',
  condition: 'CHECK',
  parallel: 'PARA',
  mcp_tool: 'MCP',
}

const NODE_DEFAULTS: Record<NodeType, { name: string; prompt: string; w: number; h: number }> = {
  llm: { name: 'LLM节点', prompt: '分析以下内容', w: 180, h: 60 },
  tool: { name: '工具节点', prompt: '', w: 180, h: 60 },
  router: { name: '路由节点', prompt: '判断类别', w: 180, h: 60 },
  aggregator: { name: '聚合节点', prompt: '综合结果', w: 180, h: 60 },
  condition: { name: '条件节点', prompt: '评估条件', w: 180, h: 60 },
  parallel: { name: '并行节点', prompt: '', w: 180, h: 60 },
  mcp_tool: { name: 'MCP工具', prompt: '', w: 180, h: 60 },
}

// ── MCP 工具输出渲染辅助 ──────────────────────────

/**
 * 对 MCP 工具节点的输出做精简展示。
 * - batch_backtest: 只展示每只股票的 current_daily_gua 和 current_60min_gua
 * - 其他 MCP 工具: 原样返回
 */
function renderMcpToolOutput(toolName: string, output: string): ReactNode {
  if (toolName !== 'batch_backtest') {
    return output
  }
  // 尝试解析为 JSON
  try {
    const parsed = JSON.parse(output)
    const results = Array.isArray(parsed?.results) ? parsed.results : []
    if (results.length === 0) {
      return '无回测结果数据'
    }
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
        <div style={{ fontSize: 11, color: '#999' }}>
          仅展示每日卦象与60分钟卦象（完整数据已传递给下游节点）
        </div>
        <table style={{
          borderCollapse: 'collapse',
          fontSize: 12,
          width: '100%',
        }}>
          <thead>
            <tr>
              <th style={tableCellStyle(true)}>股票代码</th>
              <th style={tableCellStyle(true)}>每日卦象 (daily)</th>
              <th style={tableCellStyle(true)}>60分钟卦象 (60min)</th>
            </tr>
          </thead>
          <tbody>
            {results.map((r: any, i: number) => {
              const summary = r.summary || r
              return (
                <tr key={i}>
                  <td style={tableCellStyle(false)}>{r.code || '-'}</td>
                  <td style={tableCellStyle(false)}>
                    <span style={guaBadgeStyle(summary.current_daily_gua)}>
                      {summary.current_daily_gua || '-'}
                    </span>
                  </td>
                  <td style={tableCellStyle(false)}>
                    <span style={guaBadgeStyle(summary.current_60min_gua)}>
                      {summary.current_60min_gua || '-'}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    )
  } catch {
    return output
  }
}

const tableCellStyle = (isHeader: boolean): CSSProperties => ({
  border: '1px solid #e8e8e8',
  padding: '4px 8px',
  textAlign: 'center',
  fontWeight: isHeader ? 600 : 400,
  background: isHeader ? '#fafafa' : '#fff',
})

const guaBadgeStyle = (gua: string): CSSProperties => ({
  display: 'inline-block',
  padding: '2px 10px',
  borderRadius: 4,
  fontSize: 13,
  fontWeight: 600,
  color: gua ? '#fa8c16' : '#999',
  background: gua ? '#fff7e6' : '#f5f5f5',
  minWidth: 32,
})

// ── 可拖拽 DAG 画布 ──────────────────────────────

interface DragState {
  type: 'move' | 'connect' | null
  nodeId: string | null
  offsetX: number
  offsetY: number
  mouseX: number
  mouseY: number
}

function DagCanvas({
  nodes,
  edges,
  onNodesChange,
  onEdgesChange,
  selectedNode,
  onSelectNode,
  nodeStatus,
}: {
  nodes: DagNode[]
  edges: DagEdge[]
  onNodesChange: (nodes: DagNode[]) => void
  onEdgesChange: (edges: DagEdge[]) => void
  selectedNode: string | null
  onSelectNode: (id: string | null) => void
  nodeStatus: Record<string, { status: string; output?: string; latency_ms?: number; error?: string }>
}) {
  const svgRef = useRef<SVGSVGElement>(null)
  const [drag, setDrag] = useState<DragState>({ type: null, nodeId: null, offsetX: 0, offsetY: 0, mouseX: 0, mouseY: 0 })
  const [hoverPort, setHoverPort] = useState<string | null>(null)

  // SVG 坐标转换
  const getSvgPoint = useCallback((e: React.MouseEvent) => {
    const svg = svgRef.current
    if (!svg) return { x: 0, y: 0 }
    const rect = svg.getBoundingClientRect()
    return { x: e.clientX - rect.left, y: e.clientY - rect.top }
  }, [])

  // 节点拖拽开始
  const handleNodeMouseDown = (e: React.MouseEvent, node: DagNode) => {
    e.stopPropagation()
    const pt = getSvgPoint(e)
    setDrag({
      type: 'move',
      nodeId: node.id,
      offsetX: pt.x - node.x,
      offsetY: pt.y - node.y,
      mouseX: pt.x,
      mouseY: pt.y,
    })
    onSelectNode(node.id)
  }

  // 连线拖拽开始（从输出端口）
  const handlePortMouseDown = (e: React.MouseEvent, nodeId: string) => {
    e.stopPropagation()
    const pt = getSvgPoint(e)
    setDrag({
      type: 'connect',
      nodeId,
      offsetX: 0,
      offsetY: 0,
      mouseX: pt.x,
      mouseY: pt.y,
    })
  }

  // 鼠标移动
  const handleMouseMove = (e: React.MouseEvent) => {
    if (!drag.type) return
    const pt = getSvgPoint(e)

    if (drag.type === 'move' && drag.nodeId) {
      const newX = Math.max(0, pt.x - drag.offsetX)
      const newY = Math.max(0, pt.y - drag.offsetY)
      onNodesChange(
        nodes.map(n => n.id === drag.nodeId ? { ...n, x: newX, y: newY } : n)
      )
    } else if (drag.type === 'connect') {
      setDrag({ ...drag, mouseX: pt.x, mouseY: pt.y })
    }
  }

  // 鼠标释放
  const handleMouseUp = (e: React.MouseEvent) => {
    if (drag.type === 'connect' && drag.nodeId) {
      // 检查是否拖到某个节点的输入端口
      if (hoverPort && hoverPort !== drag.nodeId) {
        // 检查是否已存在该连线
        const exists = edges.some(ed => ed.source === drag.nodeId && ed.target === hoverPort)
        if (!exists) {
          onEdgesChange([...edges, { source: drag.nodeId, target: hoverPort }])
        }
      }
    }
    setDrag({ type: null, nodeId: null, offsetX: 0, offsetY: 0, mouseX: 0, mouseY: 0 })
    setHoverPort(null)
  }

  // 删除连线
  const handleEdgeClick = (edge: DagEdge, index: number) => {
    onEdgesChange(edges.filter((_, i) => i !== index))
  }

  // 删除节点
  const handleDeleteNode = (nodeId: string) => {
    onNodesChange(nodes.filter(n => n.id !== nodeId))
    onEdgesChange(edges.filter(e => e.source !== nodeId && e.target !== nodeId))
    if (selectedNode === nodeId) onSelectNode(null)
  }

  return (
    <div style={{
      background: '#fafafa',
      border: '1px solid #e8e8e8',
      borderRadius: 8,
      overflow: 'hidden',
      position: 'relative',
    }}>
      {/* 操作提示栏 */}
      <div style={{
        padding: '8px 12px',
        background: '#f0f0f0',
        borderBottom: '1px solid #e8e8e8',
        fontSize: 12,
        color: '#888',
        display: 'flex',
        gap: 16,
      }}>
        <span>拖拽节点移动位置</span>
        <span>·</span>
        <span>从底部○拖到顶部○创建连线</span>
        <span>·</span>
        <span>点击连线删除</span>
        {selectedNode && (
          <>
            <span>·</span>
            <a
              onClick={() => handleDeleteNode(selectedNode)}
              style={{ color: '#ff4d4f', cursor: 'pointer', fontWeight: 600 }}
            >
              删除选中节点
            </a>
          </>
        )}
      </div>

      <svg
        ref={svgRef}
        width="100%"
        height="460"
        style={{ display: 'block', cursor: drag.type === 'move' ? 'grabbing' : 'default' }}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseUp}
        onClick={() => onSelectNode(null)}
      >
        {/* 网格背景 */}
        <defs>
          <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">
            <circle cx="10" cy="10" r="0.5" fill="#d9d9d9" />
          </pattern>
          <marker
            id="arrowhead"
            markerWidth="10"
            markerHeight="7"
            refX="10"
            refY="3.5"
            orient="auto"
          >
            <polygon points="0 0, 10 3.5, 0 7" fill="#bfbfbf" />
          </marker>
          <marker
            id="arrowhead-active"
            markerWidth="10"
            markerHeight="7"
            refX="10"
            refY="3.5"
            orient="auto"
          >
            <polygon points="0 0, 10 3.5, 0 7" fill="#1890ff" />
          </marker>
        </defs>
        <rect width="100%" height="100%" fill="url(#grid)" />

        {/* 连线 */}
        {edges.map((edge, i) => {
          const src = nodes.find(n => n.id === edge.source)
          const tgt = nodes.find(n => n.id === edge.target)
          if (!src || !tgt) return null
          const x1 = src.x + src.w / 2
          const y1 = src.y + src.h
          const x2 = tgt.x + tgt.w / 2
          const y2 = tgt.y
          const midY = (y1 + y2) / 2
          return (
            <g key={`edge-${i}`} style={{ cursor: 'pointer' }} onClick={(e) => { e.stopPropagation(); handleEdgeClick(edge, i) }}>
              <path
                d={`M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`}
                fill="none"
                stroke={edge.condition ? '#fa8c16' : '#bfbfbf'}
                strokeWidth={2}
                strokeDasharray={edge.condition ? '5,3' : 'none'}
                markerEnd="url(#arrowhead)"
              />
              {/* 透明粗线方便点击 */}
              <path
                d={`M ${x1} ${y1} C ${x1} ${midY}, ${x2} ${midY}, ${x2} ${y2}`}
                fill="none"
                stroke="transparent"
                strokeWidth={12}
              />
              {edge.condition && (
                <g>
                  <rect
                    x={(x1 + x2) / 2 - 20}
                    y={midY - 16}
                    width={40}
                    height={16}
                    rx={3}
                    fill="#fff8f0"
                    stroke="#fa8c16"
                    strokeWidth={1}
                  />
                  <text
                    x={(x1 + x2) / 2}
                    y={midY - 5}
                    fill="#fa8c16"
                    fontSize={10}
                    textAnchor="middle"
                    fontWeight="bold"
                  >
                    {edge.condition}
                  </text>
                </g>
              )}
            </g>
          )
        })}

        {/* 拖拽中的临时连线 */}
        {drag.type === 'connect' && drag.nodeId && (() => {
          const src = nodes.find(n => n.id === drag.nodeId)
          if (!src) return null
          const x1 = src.x + src.w / 2
          const y1 = src.y + src.h
          return (
            <path
              d={`M ${x1} ${y1} C ${x1} ${drag.mouseY}, ${drag.mouseX} ${drag.mouseY}, ${drag.mouseX} ${drag.mouseY}`}
              fill="none"
              stroke="#1890ff"
              strokeWidth={2}
              strokeDasharray="4,4"
              markerEnd="url(#arrowhead-active)"
            />
          )
        })()}

        {/* 节点 */}
        {nodes.map((node) => {
          const color = NODE_COLORS[node.node_type] || '#8c8c8c'
          const isSelected = selectedNode === node.id
          const isHoveredInput = hoverPort === node.id
          const status = nodeStatus[node.id]?.status
          const statusColor = status === 'running' ? '#1890ff' :
                              status === 'success' ? '#52c41a' :
                              status === 'error' ? '#ff4d4f' : null
          return (
            <g
              key={node.id}
              onMouseDown={(e) => handleNodeMouseDown(e, node)}
              style={{ cursor: 'grab' }}
            >
              {/* 运行状态外发光 */}
              {statusColor && (
                <rect
                  x={node.x - 3}
                  y={node.y - 3}
                  width={node.w + 6}
                  height={node.h + 6}
                  rx={8}
                  fill="none"
                  stroke={statusColor}
                  strokeWidth={2}
                  opacity={status === 'running' ? 0.8 : 0.6}
                />
              )}
              {/* 选中阴影 */}
              {isSelected && (
                <rect
                  x={node.x - 2}
                  y={node.y - 2}
                  width={node.w + 4}
                  height={node.h + 4}
                  rx={8}
                  fill="none"
                  stroke={color}
                  strokeWidth={1}
                  opacity={0.3}
                />
              )}
              {/* 节点主体 */}
              <rect
                x={node.x}
                y={node.y}
                width={node.w}
                height={node.h}
                rx={6}
                fill="#fff"
                stroke={isSelected ? color : '#d9d9d9'}
                strokeWidth={isSelected ? 2.5 : 1.5}
              />
              {/* 标题栏 */}
              <rect
                x={node.x}
                y={node.y}
                width={node.w}
                height={20}
                rx={6}
                fill={color}
                opacity={0.15}
              />
              {/* 类型标签 */}
              <text
                x={node.x + node.w / 2}
                y={node.y + 14}
                textAnchor="middle"
                fontSize={10}
                fill={color}
                fontWeight="bold"
              >
                {NODE_ICONS[node.node_type] || node.node_type}
              </text>
              {/* 节点名 */}
              <text
                x={node.x + node.w / 2}
                y={node.y + 40}
                textAnchor="middle"
                fontSize={13}
                fill="#333"
                fontWeight="500"
              >
                {node.name || node.id}
              </text>
              {/* 状态图标 */}
              {status === 'running' && (
                <circle cx={node.x + node.w - 12} cy={node.y + 10} r={5} fill="#1890ff">
                  <animate attributeName="opacity" values="1;0.3;1" dur="1s" repeatCount="indefinite" />
                </circle>
              )}
              {status === 'success' && (
                <text x={node.x + node.w - 8} y={node.y + 14} textAnchor="middle" fontSize={10} fill="#52c41a" fontWeight="bold">✓</text>
              )}
              {status === 'error' && (
                <text x={node.x + node.w - 8} y={node.y + 14} textAnchor="middle" fontSize={10} fill="#ff4d4f" fontWeight="bold">✕</text>
              )}

              {/* 输入端口（顶部圆点）*/}
              <circle
                cx={node.x + node.w / 2}
                cy={node.y}
                r={5}
                fill={isHoveredInput ? '#1890ff' : '#fff'}
                stroke={isHoveredInput ? '#1890ff' : '#bfbfbf'}
                strokeWidth={2}
                onMouseEnter={() => setHoverPort(node.id)}
                onMouseLeave={() => setHoverPort(null)}
                style={{ cursor: 'crosshair' }}
              />
              {/* 输出端口（底部圆点）*/}
              <circle
                cx={node.x + node.w / 2}
                cy={node.y + node.h}
                r={5}
                fill="#fff"
                stroke={drag.nodeId === node.id && drag.type === 'connect' ? '#1890ff' : '#bfbfbf'}
                strokeWidth={2}
                onMouseDown={(e) => handlePortMouseDown(e, node.id)}
                style={{ cursor: 'crosshair' }}
              />
            </g>
          )
        })}
      </svg>
    </div>
  )
}

// ── 节点面板 ──────────────────────────────────────

function NodePalette({ onAddNode }: { onAddNode: (type: NodeType) => void }) {
  const nodeTypes = Object.keys(NODE_COLORS) as NodeType[]
  return (
    <div style={{
      display: 'flex',
      gap: 8,
      flexWrap: 'wrap',
      padding: '8px 0',
    }}>
      {nodeTypes.map(type => (
        <div
          key={type}
          onClick={() => onAddNode(type)}
          style={{
            cursor: 'grab',
            border: `1px solid ${NODE_COLORS[type]}40`,
            borderRadius: 6,
            padding: '6px 12px',
            background: `${NODE_COLORS[type]}08`,
            fontSize: 12,
            color: NODE_COLORS[type],
            fontWeight: 600,
            display: 'flex',
            alignItems: 'center',
            gap: 4,
            userSelect: 'none',
            transition: 'all 0.15s',
          }}
          onMouseEnter={(e) => { e.currentTarget.style.background = `${NODE_COLORS[type]}18` }}
          onMouseLeave={(e) => { e.currentTarget.style.background = `${NODE_COLORS[type]}08` }}
        >
          <span style={{
            width: 8, height: 8, borderRadius: 2,
            background: NODE_COLORS[type], display: 'inline-block'
          }} />
          {NODE_ICONS[type]} {type.toUpperCase()}
        </div>
      ))}
    </div>
  )
}

// ── 范式卡片 ──────────────────────────────────────

function PatternCard({
  pattern,
  selected,
  onClick,
}: {
  pattern: PatternMeta
  selected: boolean
  onClick: () => void
}) {
  return (
    <div
      onClick={onClick}
      style={{
        cursor: 'pointer',
        border: selected ? `2px solid ${pattern.color}` : '2px solid #e8e8e8',
        borderRadius: 8,
        padding: '12px 16px',
        background: selected ? `${pattern.color}08` : '#fff',
        transition: 'all 0.2s',
        flex: '1 1 180px',
        minWidth: 180,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
        <span style={{ fontSize: 20 }}>{pattern.icon}</span>
        <span style={{ fontWeight: 600, fontSize: 14, color: '#333' }}>
          {pattern.name}
        </span>
      </div>
      <div style={{ fontSize: 12, color: '#888', marginTop: 4, lineHeight: 1.4 }}>
        {pattern.description}
      </div>
    </div>
  )
}

// ── 主组件 ──────────────────────────────────────

export default function WorkflowView() {
  const [patterns, setPatterns] = useState<PatternMeta[]>([])
  const [selected, setSelected] = useState<PatternType | null>(null)
  const [input, setInput] = useState('分析今日300001和300088的资金流向对比')
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<WorkflowRunResult | null>(null)
  const [error, setError] = useState('')

  // DAG 可编辑状态
  const [dagNodes, setDagNodes] = useState<DagNode[]>([])
  const [dagEdges, setDagEdges] = useState<DagEdge[]>([])
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [nodeStatus, setNodeStatus] = useState<Record<string, { status: string; output?: string; latency_ms?: number; error?: string }>>({})
  const [runLog, setRunLog] = useState<string[]>([])
  const nodeCounter = useRef(0)

  // 持久化状态
  const [savedWorkflows, setSavedWorkflows] = useState<SavedWorkflow[]>([])
  const [currentSavedId, setCurrentSavedId] = useState<string | null>(null)
  const [workflowName, setWorkflowName] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    workflowService.getPatterns().then(res => {
      setPatterns(res.patterns)
      if (res.patterns.length > 0) {
        setSelected(res.patterns[0].pattern)
        loadDag(res.patterns[0])
      }
    }).catch(err => {
      setError(`加载范式失败: ${err.message}`)
    })
    // 加载已保存的工作流
    loadSavedWorkflows()
  }, [])

  const loadSavedWorkflows = () => {
    workflowService.listSavedWorkflows().then(res => {
      setSavedWorkflows(res.workflows)
    }).catch(err => {
      setError(`加载已保存工作流失败: ${err.message}`)
    })
  }

  const loadDag = (pattern: PatternMeta) => {
    // 深拷贝 DAG 数据到可编辑状态
    setDagNodes(pattern.dag.nodes.map(n => ({ ...n })))
    setDagEdges(pattern.dag.edges.map(e => ({ ...e })))
    setSelectedNode(null)
  }

  const selectedPattern = patterns.find(p => p.pattern === selected)

  const handleSelectPattern = (p: PatternType) => {
    setSelected(p)
    setResult(null)
    const pat = patterns.find(item => item.pattern === p)
    if (pat) loadDag(pat)
  }

  const handleAddNode = (type: NodeType) => {
    const defaults = NODE_DEFAULTS[type]
    nodeCounter.current += 1
    const newNode: DagNode = {
      id: `${type}_${Date.now()}_${nodeCounter.current}`,
      node_type: type,
      name: defaults.name,
      prompt: defaults.prompt,
      config: {},
      dependencies: [],
      x: 100 + Math.random() * 300,
      y: 100 + Math.random() * 200,
      w: defaults.w,
      h: defaults.h,
    }
    setDagNodes([...dagNodes, newNode])
  }

  const handleResetDag = () => {
    if (selectedPattern) loadDag(selectedPattern)
  }

  // 保存当前工作流到数据库
  const handleSave = async () => {
    if (dagNodes.length === 0) return
    setSaving(true)
    setError('')
    try {
      await workflowService.saveWorkflow({
        id: currentSavedId || undefined,
        name: workflowName || '未命名工作流',
        nodes: dagNodes,
        edges: dagEdges,
        max_iterations: 1,
      })
      loadSavedWorkflows()
    } catch (err: any) {
      setError(`保存失败: ${err?.response?.data?.detail || err.message}`)
    } finally {
      setSaving(false)
    }
  }

  // 加载已保存的工作流
  const handleLoadSaved = async (wf: SavedWorkflow) => {
    setDagNodes(wf.nodes.map(n => ({ ...n })))
    setDagEdges(wf.edges.map(e => ({ ...e })))
    setCurrentSavedId(wf.id)
    setWorkflowName(wf.name)
    setSelectedNode(null)
    setResult(null)
  }

  // 删除已保存的工作流
  const handleDeleteSaved = async (id: string) => {
    if (!confirm('确定删除此工作流？')) return
    try {
      await workflowService.deleteWorkflow(id)
      if (currentSavedId === id) {
        setCurrentSavedId(null)
        setWorkflowName('')
      }
      loadSavedWorkflows()
    } catch (err: any) {
      setError(`删除失败: ${err?.response?.data?.detail || err.message}`)
    }
  }

  const handleRun = async () => {
    if (!selected || !input.trim()) return
    setRunning(true)
    setError('')
    setResult(null)
    setNodeStatus({})
    setRunLog([])

    try {
      const finalResult = await workflowService.streamWorkflow(
        { input: input.trim(), nodes: dagNodes, edges: dagEdges },
        (event, data) => {
          if (event === 'start') {
            setRunLog(prev => [...prev, `▶ 开始执行: ${data.input}`])
          } else if (event === 'node_start') {
            setNodeStatus(prev => ({ ...prev, [data.node_id]: { status: 'running' } }))
            setRunLog(prev => [...prev, `  → 执行节点: ${data.node_name} (${data.node_type})`])
          } else if (event === 'node_end') {
            setNodeStatus(prev => ({
              ...prev,
              [data.node_id]: {
                status: data.status,
                output: data.output,
                latency_ms: data.latency_ms,
                error: data.error
              }
            }))
            const icon = data.status === 'success' ? '✅' : '❌'
            setRunLog(prev => [...prev, `  ${icon} 完成: ${data.node_name} (${data.latency_ms?.toFixed?.(0) || 0}ms)`])
          } else if (event === 'error') {
            setError(data.message || data.error || '执行错误')
          } else if (event === 'done') {
            setRunLog(prev => [...prev, `🏁 执行完成，总耗时 ${data.total_latency_ms?.toFixed?.(0) || 0}ms，总 Token: ${data.total_tokens}`])
            setResult(data)
          }
        }
      )
    } catch (err: any) {
      setError(err?.response?.data?.detail || err.message || '执行失败')
    } finally {
      setRunning(false)
    }
  }

  return (
    <div style={{ padding: 24, maxWidth: 1200, margin: '0 auto' }}>
      <h1 style={{ fontSize: 24, fontWeight: 700, marginBottom: 4 }}>
        模型工作流编排
      </h1>
      <p style={{ color: '#888', fontSize: 14, marginBottom: 24 }}>
        六大经典范式 · DeepSeek本地模型 · 可视化DAG · 拖拽编排
      </p>

      {/* 范式选择 */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 12, marginBottom: 24 }}>
        {patterns.map(p => (
          <PatternCard
            key={p.pattern}
            pattern={p}
            selected={selected === p.pattern}
            onClick={() => handleSelectPattern(p.pattern)}
          />
        ))}
      </div>

      {/* DAG 可视化 */}
      {selectedPattern && (
        <div style={{ marginBottom: 24 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
            <h3 style={{ fontSize: 16, fontWeight: 600 }}>
              {selectedPattern.name} - 流程图
            </h3>
            <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
              {/* 图例 */}
              <div style={{ display: 'flex', gap: 8, fontSize: 11, color: '#888' }}>
                {Object.entries(NODE_COLORS).map(([type, color]) => (
                  <span key={type} style={{ display: 'flex', alignItems: 'center', gap: 3 }}>
                    <span style={{ width: 8, height: 8, borderRadius: 2, background: color, display: 'inline-block' }} />
                    {NODE_ICONS[type]}
                  </span>
                ))}
              </div>
              <button
                onClick={handleResetDag}
                style={{
                  padding: '4px 12px',
                  border: '1px solid #d9d9d9',
                  borderRadius: 4,
                  background: '#fff',
                  fontSize: 12,
                  cursor: 'pointer',
                  color: '#666',
                }}
              >
                重置布局
              </button>
              <input
                value={workflowName}
                onChange={e => setWorkflowName(e.target.value)}
                placeholder="工作流名称"
                style={{
                  padding: '4px 10px',
                  border: '1px solid #d9d9d9',
                  borderRadius: 4,
                  fontSize: 12,
                  width: 120,
                }}
              />
              <button
                onClick={handleSave}
                disabled={saving || dagNodes.length === 0}
                style={{
                  padding: '4px 12px',
                  border: '1px solid #1890ff',
                  borderRadius: 4,
                  background: saving ? '#91caff' : '#1890ff',
                  color: '#fff',
                  fontSize: 12,
                  cursor: saving ? 'not-allowed' : 'pointer',
                  fontWeight: 600,
                }}
              >
                {saving ? '保存中...' : (currentSavedId ? '更新' : '保存')}
              </button>
            </div>
          </div>

          {/* 已保存工作流列表 */}
          {savedWorkflows.length > 0 && (
            <div style={{
              marginTop: 8,
              marginBottom: 8,
              padding: '8px 12px',
              background: '#fafafa',
              border: '1px solid #e8e8e8',
              borderRadius: 8,
            }}>
              <div style={{ fontSize: 12, color: '#888', fontWeight: 600, marginBottom: 6 }}>
                已保存的工作流 ({savedWorkflows.length})
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {savedWorkflows.map(wf => (
                  <div
                    key={wf.id}
                    onClick={() => handleLoadSaved(wf)}
                    style={{
                      padding: '4px 10px',
                      borderRadius: 4,
                      border: `1px solid ${currentSavedId === wf.id ? '#1890ff' : '#d9d9d9'}`,
                      background: currentSavedId === wf.id ? '#e6f7ff' : '#fff',
                      fontSize: 12,
                      cursor: 'pointer',
                      display: 'flex',
                      alignItems: 'center',
                      gap: 6,
                      transition: 'all 0.15s',
                    }}
                    onMouseEnter={e => { e.currentTarget.style.background = currentSavedId === wf.id ? '#e6f7ff' : '#f5f5f5' }}
                    onMouseLeave={e => { e.currentTarget.style.background = currentSavedId === wf.id ? '#e6f7ff' : '#fff' }}
                  >
                    <span style={{ color: currentSavedId === wf.id ? '#1890ff' : '#333' }}>
                      {wf.name}
                    </span>
                    <span
                      onClick={e => { e.stopPropagation(); handleDeleteSaved(wf.id) }}
                      style={{
                        color: '#ff4d4f',
                        cursor: 'pointer',
                        fontWeight: 700,
                        fontSize: 14,
                        lineHeight: 1,
                      }}
                    >
                      ×
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 节点面板 */}
          <div style={{
            background: '#f5f5f5',
            borderRadius: 8,
            padding: '4px 12px',
            marginBottom: 8,
            border: '1px solid #e8e8e8',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{ fontSize: 12, color: '#888', fontWeight: 600, whiteSpace: 'nowrap' }}>
                添加节点:
              </span>
              <NodePalette onAddNode={handleAddNode} />
            </div>
          </div>

          <DagCanvas
            nodes={dagNodes}
            edges={dagEdges}
            onNodesChange={setDagNodes}
            onEdgesChange={setDagEdges}
            selectedNode={selectedNode}
            onSelectNode={setSelectedNode}
            nodeStatus={nodeStatus}
          />

          {/* DAG 统计 */}
          <div style={{ display: 'flex', gap: 16, marginTop: 8, fontSize: 12, color: '#888' }}>
            <span>节点: {dagNodes.length}</span>
            <span>连线: {dagEdges.length}</span>
            {selectedNode && <span style={{ color: '#1890ff' }}>选中: {selectedNode}</span>}
          </div>

          {/* 节点配置面板 */}
          {selectedNode && (() => {
            const node = dagNodes.find(n => n.id === selectedNode)
            if (!node) return null
            const nodeColor = NODE_COLORS[node.node_type] || '#888'
            return (
              <div style={{
                marginTop: 12,
                border: `1px solid ${nodeColor}40`,
                borderRadius: 8,
                padding: '12px 16px',
                background: `${nodeColor}08`,
              }}>
                <div style={{ fontWeight: 600, fontSize: 13, color: nodeColor, marginBottom: 10 }}>
                  节点配置 - {node.name} ({NODE_ICONS[node.node_type] || node.node_type})
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
                  <div>
                    <label style={{ display: 'block', fontSize: 12, color: '#666', marginBottom: 4 }}>节点名称</label>
                    <input
                      value={node.name}
                      onChange={e => setDagNodes(dagNodes.map(n => n.id === selectedNode ? { ...n, name: e.target.value } : n))}
                      style={{
                        width: '100%',
                        padding: '6px 10px',
                        border: '1px solid #d9d9d9',
                        borderRadius: 4,
                        fontSize: 12,
                        boxSizing: 'border-box',
                      }}
                    />
                  </div>

                  {node.node_type === 'mcp_tool' && (
                    <>
                      <div>
                        <label style={{ display: 'block', fontSize: 12, color: '#666', marginBottom: 4 }}>
                          工具名称
                        </label>
                        <select
                          value={(node.config.tool_name as string) || ''}
                          onChange={e => setDagNodes(dagNodes.map(n => n.id === selectedNode ? {
                            ...n,
                            config: { ...n.config, tool_name: e.target.value }
                          } : n))}
                          style={{
                            width: '100%',
                            padding: '6px 10px',
                            border: '1px solid #d9d9d9',
                            borderRadius: 4,
                            fontSize: 12,
                            boxSizing: 'border-box',
                          }}
                        >
                          <option value="">选择工具...</option>
                          <option value="batch_backtest">batch_backtest - 批量回测</option>
                          <option value="search_stock_data">search_stock_data - 检索股票数据</option>
                        </select>
                      </div>

                      <div>
                        <label style={{ display: 'block', fontSize: 12, color: '#666', marginBottom: 4 }}>
                          工具参数 (JSON)
                        </label>
                        <input
                          value={JSON.stringify(node.config.tool_args || {})}
                          onChange={e => {
                            try {
                              const parsed = JSON.parse(e.target.value || '{}')
                              setDagNodes(dagNodes.map(n => n.id === selectedNode ? {
                                ...n,
                                config: { ...n.config, tool_args: parsed }
                              } : n))
                            } catch {}
                          }}
                          placeholder='{"codes": ["300001"]}'
                          style={{
                            width: '100%',
                            padding: '6px 10px',
                            border: '1px solid #d9d9d9',
                            borderRadius: 4,
                            fontSize: 12,
                            fontFamily: 'monospace',
                            boxSizing: 'border-box',
                          }}
                        />
                      </div>

                      <div style={{ gridColumn: '1 / -1' }}>
                        <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: '#666', cursor: 'pointer' }}>
                          <input
                            type="checkbox"
                            checked={!!node.config.extract_from_input}
                            onChange={e => setDagNodes(dagNodes.map(n => n.id === selectedNode ? {
                              ...n,
                              config: { ...n.config, extract_from_input: e.target.checked }
                            } : n))}
                          />
                          从用户输入中自动提取参数 (需要 LLM 参与)
                        </label>
                      </div>
                    </>
                  )}

                  {node.node_type === 'llm' && (
                    <div style={{ gridColumn: '1 / -1' }}>
                      <label style={{ display: 'block', fontSize: 12, color: '#666', marginBottom: 4 }}>Prompt</label>
                      <textarea
                        value={node.prompt}
                        onChange={e => setDagNodes(dagNodes.map(n => n.id === selectedNode ? { ...n, prompt: e.target.value } : n))}
                        rows={3}
                        style={{
                          width: '100%',
                          padding: '6px 10px',
                          border: '1px solid #d9d9d9',
                          borderRadius: 4,
                          fontSize: 12,
                          boxSizing: 'border-box',
                          resize: 'vertical',
                          fontFamily: 'monospace',
                        }}
                      />
                    </div>
                  )}

                  {node.node_type === 'condition' && (
                    <div style={{ gridColumn: '1 / -1' }}>
                      <label style={{ display: 'block', fontSize: 12, color: '#666', marginBottom: 4 }}>条件描述</label>
                      <textarea
                        value={(node.config.condition_desc as string) || node.prompt}
                        onChange={e => setDagNodes(dagNodes.map(n => n.id === selectedNode ? {
                          ...n,
                          prompt: e.target.value,
                          config: { ...n.config, condition_desc: e.target.value }
                        } : n))}
                        rows={2}
                        style={{
                          width: '100%',
                          padding: '6px 10px',
                          border: '1px solid #d9d9d9',
                          borderRadius: 4,
                          fontSize: 12,
                          boxSizing: 'border-box',
                          resize: 'vertical',
                          fontFamily: 'monospace',
                        }}
                      />
                    </div>
                  )}
                </div>
              </div>
            )
          })()}
        </div>
      )}

      {/* 输入区 */}
      <div style={{ marginBottom: 24 }}>
        <label style={{ display: 'block', fontWeight: 600, marginBottom: 8, fontSize: 14 }}>
          输入文本
        </label>
        <textarea
          value={input}
          onChange={e => setInput(e.target.value)}
          rows={3}
          style={{
            width: '100%',
            padding: '12px 16px',
            border: '1px solid #d9d9d9',
            borderRadius: 8,
            fontSize: 14,
            fontFamily: 'monospace',
            resize: 'vertical',
            boxSizing: 'border-box',
          }}
          placeholder="输入要分析的文本..."
        />
        <button
          onClick={handleRun}
          disabled={running || !input.trim()}
          style={{
            marginTop: 12,
            padding: '10px 32px',
            background: running ? '#d9d9d9' : (selectedPattern?.color || '#1890ff'),
            color: '#fff',
            border: 'none',
            borderRadius: 8,
            fontSize: 14,
            fontWeight: 600,
            cursor: running ? 'not-allowed' : 'pointer',
          }}
        >
          {running ? '执行中...' : '执行工作流'}
        </button>
      </div>

      {/* 错误提示 */}
      {error && (
        <div style={{
          padding: '12px 16px',
          background: '#fff2f0',
          border: '1px solid #ffccc7',
          borderRadius: 8,
          marginBottom: 16,
          color: '#cf1322',
          fontSize: 14,
        }}>
          {error}
        </div>
      )}

      {/* 执行面板（实时日志 + 结果） */}
      {(running || result || runLog.length > 0) && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 12 }}>
            <h3 style={{ fontSize: 16, fontWeight: 600 }}>
              {running ? '执行中...' : '执行结果'}
            </h3>
            {result && (
              <div style={{ display: 'flex', gap: 16, fontSize: 12, color: '#888' }}>
                <span>耗时: {result.total_latency_ms.toFixed(0)}ms</span>
                <span>Token: {result.total_tokens}</span>
                <span>节点: {result.node_results?.length || 0}</span>
              </div>
            )}
          </div>

          {/* 节点实时状态时间线 */}
          <div style={{ marginBottom: 16 }}>
            {Object.entries(nodeStatus).map(([nodeId, info], i) => {
              const node = dagNodes.find(n => n.id === nodeId)
              const nodeType = (node?.node_type || 'llm') as NodeType
              const isRunning = info.status === 'running'
              const isError = info.status === 'error'
              return (
                <div
                  key={nodeId}
                  style={{
                    border: `1px solid ${isError ? '#ffccc7' : isRunning ? '#91caff' : '#e8e8e8'}`,
                    borderRadius: 8,
                    padding: '12px 16px',
                    marginBottom: 8,
                    background: isError ? '#fff2f0' : isRunning ? '#f0f7ff' : '#fff',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                    <span style={{ fontWeight: 600, fontSize: 13, display: 'flex', alignItems: 'center', gap: 8 }}>
                      <span style={{
                        width: 8, height: 8, borderRadius: '50%',
                        background: isRunning ? '#1890ff' : isError ? '#ff4d4f' : '#52c41a',
                        animation: isRunning ? 'pulse 1s infinite' : 'none',
                      }} />
                      {node?.name || nodeId}
                      <span style={{
                        fontSize: 11,
                        color: NODE_COLORS[nodeType] || '#888',
                        background: `${NODE_COLORS[nodeType] || '#888'}15`,
                        padding: '1px 6px',
                        borderRadius: 4,
                        fontWeight: 500,
                      }}>
                        {NODE_ICONS[nodeType] || nodeType}
                      </span>
                    </span>
                    <span style={{ fontSize: 12, color: '#888' }}>
                      {info.latency_ms ? `${info.latency_ms.toFixed(0)}ms` : (isRunning ? '运行中...' : '-')}
                    </span>
                  </div>
                  {info.output && (
                    <div style={{
                      fontSize: 13,
                      color: isError ? '#cf1322' : '#555',
                      whiteSpace: (node?.node_type === 'mcp_tool' && (node?.config?.tool_name as string) === 'batch_backtest')
                        ? 'normal'
                        : 'pre-wrap',
                      maxHeight: 200,
                      overflow: 'auto',
                      lineHeight: 1.5,
                    }}>
                      {isError
                        ? info.error
                        : (node?.node_type === 'mcp_tool'
                            ? renderMcpToolOutput(
                                (node?.config?.tool_name as string) || '',
                                info.output
                              )
                            : info.output
                          )}
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          {/* 最终输出 */}
          {result && (
            <div style={{
              border: '2px solid #1890ff',
              borderRadius: 8,
              padding: '16px 20px',
              background: '#f0f7ff',
            }}>
              <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 8, color: '#1890ff' }}>
                最终输出
              </div>
              <div style={{
                fontSize: 14,
                lineHeight: 1.8,
                whiteSpace: 'pre-wrap',
                color: '#333',
              }}>
                {result.final_output}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}