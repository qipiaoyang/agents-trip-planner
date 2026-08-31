import { useState, useRef, useEffect } from 'react'
import axios from 'axios'

interface Message {
  role: 'user' | 'assistant'
  content: string
}

const api = axios.create({
  baseURL: 'http://localhost:8000',
  timeout: 120000,
})

// 生成稳定的会话ID，用于记忆系统关联
const SESSION_ID = `chat_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`

export default function ChatView() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [latency, setLatency] = useState<number | null>(null)
  const scrollRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages])

  const handleSend = async () => {
    if (!input.trim() || loading) return
    const userMsg: Message = { role: 'user', content: input.trim() }
    setMessages(prev => [...prev, userMsg])
    setInput('')
    setLoading(true)
    setLatency(null)

    try {
      const history = messages.map(m => ({ role: m.role, content: m.content }))
      const { data } = await api.post('/agent/chat', {
        message: userMsg.content,
        history,
        session_id: SESSION_ID,
      })
      setMessages(prev => [...prev, { role: 'assistant', content: data.reply }])
      setLatency(data.latency_ms)
    } catch (err: any) {
      setMessages(prev => [...prev, {
        role: 'assistant',
        content: `请求失败: ${err?.response?.data?.detail || err.message}`
      }])
    } finally {
      setLoading(false)
    }
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSend()
    }
  }

  return (
    <div style={{
      maxWidth: 800,
      margin: '0 auto',
      height: 'calc(100vh - 48px)',
      display: 'flex',
      flexDirection: 'column',
      padding: 24,
    }}>
      <h1 style={{ fontSize: 20, fontWeight: 700, marginBottom: 4 }}>
        DeepSeek 对话测试
      </h1>
      <p style={{ color: '#888', fontSize: 13, marginBottom: 16 }}>
        与本地 DeepSeek 模型直接对话 · Enter 发送 · Shift+Enter 换行
      </p>

      {/* 消息区 */}
      <div
        ref={scrollRef}
        style={{
          flex: 1,
          overflow: 'auto',
          border: '1px solid #e8e8e8',
          borderRadius: 8,
          padding: 16,
          background: '#fafafa',
          marginBottom: 12,
        }}
      >
        {messages.length === 0 && (
          <div style={{ textAlign: 'center', color: '#bbb', marginTop: 40 }}>
            输入消息开始对话
          </div>
        )}
        {messages.map((msg, i) => (
          <div
            key={i}
            style={{
              display: 'flex',
              justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start',
              marginBottom: 12,
            }}
          >
            <div style={{
              maxWidth: '75%',
              padding: '10px 14px',
              borderRadius: 8,
              background: msg.role === 'user' ? '#1890ff' : '#fff',
              color: msg.role === 'user' ? '#fff' : '#333',
              border: msg.role === 'user' ? 'none' : '1px solid #e0e0e0',
              fontSize: 14,
              lineHeight: 1.6,
              whiteSpace: 'pre-wrap',
            }}>
              {msg.content}
            </div>
          </div>
        ))}
        {loading && (
          <div style={{ display: 'flex', marginBottom: 12 }}>
            <div style={{
              padding: '10px 14px',
              borderRadius: 8,
              background: '#fff',
              border: '1px solid #e0e0e0',
              color: '#999',
              fontSize: 14,
            }}>
              思考中...
            </div>
          </div>
        )}
      </div>

      {/* 状态栏 */}
      {latency !== null && (
        <div style={{ fontSize: 12, color: '#999', marginBottom: 8, textAlign: 'right' }}>
          耗时 {latency}ms
        </div>
      )}

      {/* 输入区 */}
      <div style={{ display: 'flex', gap: 8 }}>
        <textarea
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={2}
          disabled={loading}
          style={{
            flex: 1,
            padding: '10px 14px',
            border: '1px solid #d9d9d9',
            borderRadius: 8,
            fontSize: 14,
            resize: 'none',
            outline: 'none',
            boxSizing: 'border-box',
          }}
          placeholder="输入消息..."
        />
        <button
          onClick={handleSend}
          disabled={loading || !input.trim()}
          style={{
            padding: '0 24px',
            background: loading || !input.trim() ? '#d9d9d9' : '#1890ff',
            color: '#fff',
            border: 'none',
            borderRadius: 8,
            fontSize: 14,
            fontWeight: 600,
            cursor: loading || !input.trim() ? 'not-allowed' : 'pointer',
            whiteSpace: 'nowrap',
          }}
        >
          发送
        </button>
      </div>
    </div>
  )
}