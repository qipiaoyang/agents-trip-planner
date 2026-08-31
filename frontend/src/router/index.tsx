import { Routes, Route, Link } from 'react-router-dom'
import ChatView from '../views/ChatView'
import WorkflowView from '../views/WorkflowView'

function Router() {
  return (
    <>
      <nav style={{
        display: 'flex',
        gap: 16,
        padding: '10px 24px',
        background: '#001529',
        color: '#fff',
      }}>
        <Link to="/" style={{ color: '#fff', textDecoration: 'none', fontSize: 14 }}>对话</Link>
        <Link to="/workflow" style={{ color: '#fff', textDecoration: 'none', fontSize: 14 }}>工作流编排</Link>
      </nav>
      <Routes>
        <Route path="/" element={<ChatView />} />
        <Route path="/workflow" element={<WorkflowView />} />
      </Routes>
    </>
  )
}

export default Router