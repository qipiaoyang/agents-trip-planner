export type PatternType = 'chain' | 'router' | 'map_reduce' | 'reflexion' | 'debate' | 'supervisor'

export type NodeType = 'llm' | 'tool' | 'router' | 'aggregator' | 'condition' | 'parallel' | 'mcp_tool'

export interface DagNode {
  id: string
  node_type: NodeType
  name: string
  prompt: string
  config: Record<string, unknown>
  dependencies: string[]
  x: number
  y: number
  w: number
  h: number
}

export interface DagEdge {
  source: string
  target: string
  condition?: string | null
  label?: string
}

export interface PatternMeta {
  pattern: PatternType
  name: string
  description: string
  icon: string
  color: string
  dag: {
    nodes: DagNode[]
    edges: DagEdge[]
  }
}

export interface NodeResult {
  node_id: string
  node_type: NodeType
  output: string
  latency_ms: number
  status: 'success' | 'error'
  error: string
}

export interface WorkflowRunResult {
  run_id: string
  pattern: string
  input: string
  final_output: string
  node_results: NodeResult[]
  total_latency_ms: number
  total_tokens: number
  timestamp: string
}

export interface WorkflowRunRequest {
  pattern: PatternType
  input: string
  params?: Record<string, unknown>
}

export interface CustomWorkflowRunRequest {
  input: string
  nodes: DagNode[]
  edges: DagEdge[]
  entry_node?: string
  exit_node?: string
  max_iterations?: number
}