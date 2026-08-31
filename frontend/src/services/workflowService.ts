import axios from 'axios'
import type { PatternMeta, WorkflowRunResult, WorkflowRunRequest, CustomWorkflowRunRequest, DagNode, DagEdge } from '../types/workflow'

const api = axios.create({
  baseURL: 'http://localhost:8000',
  timeout: 120000,
})

export interface SavedWorkflow {
  id: string
  name: string
  description: string
  nodes: DagNode[]
  edges: DagEdge[]
  entry_node: string
  exit_node: string
  max_iterations: number
  created_at?: string
  updated_at?: string
}

export interface SaveWorkflowRequest {
  id?: string
  name: string
  description?: string
  nodes: DagNode[]
  edges: DagEdge[]
  entry_node?: string
  exit_node?: string
  max_iterations?: number
}

export const workflowService = {
  async getPatterns(): Promise<{ patterns: PatternMeta[] }> {
    const { data } = await api.get('/workflow/patterns')
    return data
  },

  async getDag(pattern: string) {
    const { data } = await api.get(`/workflow/dag/${pattern}`)
    return data
  },

  async runWorkflow(req: WorkflowRunRequest): Promise<WorkflowRunResult> {
    const { data } = await api.post('/workflow/run', req)
    return data
  },

  async runCustomWorkflow(req: CustomWorkflowRunRequest): Promise<WorkflowRunResult> {
    const { data } = await api.post('/workflow/run/custom', req)
    return data
  },

  streamWorkflow(
    req: CustomWorkflowRunRequest,
    onEvent: (event: string, data: any) => void
  ): Promise<WorkflowRunResult | null> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest()
      xhr.open('POST', api.defaults.baseURL + '/workflow/run/stream')
      xhr.setRequestHeader('Content-Type', 'application/json')
      xhr.responseType = 'text'

      let lastIndex = 0
      let finalResult: WorkflowRunResult | null = null

      xhr.onprogress = () => {
        const text = xhr.responseText
        const newPart = text.slice(lastIndex)
        lastIndex = text.length

        const lines = newPart.split('\n')
        let eventName = 'message'
        let buffer = ''

        for (const line of lines) {
          if (line.startsWith('event: ')) {
            eventName = line.slice(7).trim()
          } else if (line.startsWith('data: ')) {
            buffer = line.slice(6).trim()
            if (buffer) {
              try {
                const data = JSON.parse(buffer)
                onEvent(eventName, data)
                if (eventName === 'done') finalResult = data
              } catch {}
              buffer = ''
              eventName = 'message'
            }
          } else if (line.trim() === '') {
            eventName = 'message'
          }
        }
      }

      xhr.onload = () => resolve(finalResult)
      xhr.onerror = () => reject(new Error('SSE 连接失败'))

      xhr.send(JSON.stringify(req))
    })
  },

  async getHistory(limit = 20) {
    const { data } = await api.get(`/workflow/history?limit=${limit}`)
    return data
  },

  // ── 工作流持久化 ──

  async listSavedWorkflows(): Promise<{ workflows: SavedWorkflow[] }> {
    const { data } = await api.get('/workflow/saved')
    return data
  },

  async getSavedWorkflow(id: string): Promise<SavedWorkflow> {
    const { data } = await api.get(`/workflow/saved/${id}`)
    return data
  },

  async saveWorkflow(req: SaveWorkflowRequest): Promise<{ message: string; workflow: SavedWorkflow }> {
    const { data } = await api.post('/workflow/saved', req)
    return data
  },

  async deleteWorkflow(id: string): Promise<{ message: string }> {
    const { data } = await api.delete(`/workflow/saved/${id}`)
    return data
  },
}