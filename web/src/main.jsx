import React, { useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Bot, CheckCircle2, ChevronRight, Film, FolderOpen, LoaderCircle, MessageSquare, Play, Send, Upload, WandSparkles } from 'lucide-react'
import './styles.css'

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, options)
  if (!response.ok) throw new Error(await response.text())
  return response.json()
}

function App() {
  const [session, setSession] = useState(null)
  const [video, setVideo] = useState(null)
  const [message, setMessage] = useState('读取视频信息，先不要剪辑')
  const [events, setEvents] = useState([])
  const [renderedVideo, setRenderedVideo] = useState('')
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [dragging, setDragging] = useState(false)
  const fileInput = useRef(null)

  const statusLabel = useMemo(() => ({
    created: '等待素材', queued: '排队中', running: 'Agent 工作中', completed: '已完成', failed: '执行失败',
  }[session?.status] || '准备中'), [session?.status])

  async function createSession() {
    const next = await api('/api/sessions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
    setSession(next)
    setEvents([])
    return next
  }

  async function upload(file) {
    setError('')
    try {
      const current = session || await createSession()
      const body = new FormData()
      body.append('file', file)
      const uploaded = await api(`/api/sessions/${current.session_id}/media`, { method: 'POST', body })
      setVideo({ ...uploaded, file })
      setSession(prev => ({ ...prev, media_path: uploaded.path }))
    } catch (err) { setError(err.message) }
  }

  async function refresh() {
    if (!session) return
    const [next, eventData] = await Promise.all([
      api(`/api/sessions/${session.session_id}`),
      api(`/api/sessions/${session.session_id}/events`),
    ])
    setSession(next)
    setEvents(eventData.events || [])
    if (next.status === 'completed') {
      const artifactData = await api(`/api/sessions/${session.session_id}/artifacts`)
      const output = artifactData.files?.find(item => item.kind === 'output' && item.path.toLowerCase().endsWith('.mp4'))
      if (output) setRenderedVideo(`${API}/api/sessions/${session.session_id}/file?path=${encodeURIComponent(output.path)}`)
    }
    return next
  }

  useEffect(() => {
    if (!session || !['queued', 'running'].includes(session.status)) return undefined
    const source = new EventSource(`${API}/api/sessions/${session.session_id}/stream`)
    source.addEventListener('tool_call', event => {
      const item = JSON.parse(event.data)
      setEvents(previous => previous.some(row => row.id === item.id) ? previous : [...previous, item])
    })
    source.addEventListener('session', event => {
      const next = JSON.parse(event.data)
      setSession(next)
      source.close()
      refresh()
    })
    source.onerror = () => { source.close(); refresh() }
    return () => source.close()
  }, [session?.session_id, session?.status])

  async function sendMessage() {
    if (!message.trim()) return
    setError('')
    try {
      const current = session || await createSession()
      await api(`/api/sessions/${current.session_id}/messages`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: message.trim(), max_steps: 12 }),
      })
      setSending(true)
      setSession(prev => ({ ...prev, status: 'queued' }))
      setTimeout(() => setSending(false), 1200)
    } catch (err) { setError(err.message); setSending(false) }
  }

  return <div className="app-shell">
    <header className="topbar">
      <div className="brand"><div className="brand-mark"><WandSparkles size={17} /></div><span>FlashSlice</span><em>GAME EDITOR</em></div>
      <div className="top-actions"><span className={`status-dot ${session?.status === 'running' ? 'busy' : ''}`}></span>{statusLabel}<button className="new-session" onClick={createSession}>新建会话</button></div>
    </header>
    <main className="workspace">
      <aside className="sidebar">
        <div className="eyebrow">PROJECT SPACE</div>
        <div className="project-card"><Film size={18} /><div><strong>王者荣耀剪辑</strong><span>{session?.session_id?.slice(-8) || '未创建会话'}</span></div></div>
        <div className="side-section"><div className="section-label">工作流</div><div className="step active"><span>01</span><div><b>导入与理解</b><small>视频、需求和素材分析</small></div></div><div className={`step ${events.length ? 'active' : ''}`}><span>02</span><div><b>高光事件</b><small>候选区间和视觉复核</small></div></div><div className="step"><span>03</span><div><b>剪辑计划</b><small>EditPlan 和时间线</small></div></div><div className="step"><span>04</span><div><b>渲染输出</b><small>预览和最终视频</small></div></div></div>
        <div className="side-footer"><FolderOpen size={15} /> 会话文件由后端按 session 隔离</div>
      </aside>
      <section className="main-column">
        <div className="hero"><div><div className="eyebrow">AI-ASSISTED VIDEO EDITING</div><h1>把你的回放，<span>剪成高光。</span></h1><p>告诉 FlashSlice 你想保留什么。Agent 会分析画面、建立事件并生成剪辑计划。</p></div><div className="hero-badge"><Bot size={18} /><span>Qwen Vision Agent<br /><small>Tool calling ready</small></span></div></div>
        <div className="upload-card" onDragOver={e => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]) }}>
          <input ref={fileInput} type="file" accept="video/*" hidden onChange={e => e.target.files[0] && upload(e.target.files[0])} />
          <div className={`upload-inner ${dragging ? 'dragging' : ''}`}><div className="upload-icon"><Upload size={20} /></div><div><strong>{video?.filename || '拖入游戏视频，或从本地选择'}</strong><span>{video ? `${(video.size_bytes / 1024 / 1024).toFixed(1)} MB · 已加入当前会话` : 'MP4、MOV、MKV · 文件保存在会话工作区'}</span></div><button onClick={() => fileInput.current?.click()}>{video ? '更换视频' : '选择视频'} <ChevronRight size={15} /></button></div>
        </div>
        <div className="preview-card"><div className="card-head"><div><div className="eyebrow">SOURCE PREVIEW</div><h2>{video?.filename || '等待上传游戏回放'}</h2></div><span className="format-chip">{video ? '已上传' : '未选择'}</span></div><div className="video-stage">{video?.file ? <video controls src={URL.createObjectURL(video.file)} /> : <div className="empty-video"><Play size={25} /><span>上传视频后在这里预览</span></div>}</div></div>
        <div className="events-card"><div className="card-head"><div><div className="eyebrow">AGENT ACTIVITY</div><h2>工具调用与分析记录</h2></div><span className="event-count">{events.length} events</span></div>{events.length ? <div className="event-list">{events.map(item => <div className="event-row" key={item.id}><CheckCircle2 size={16} /><div><b>{item.tool_name}</b><span>{item.status} · {new Date(item.created_at).toLocaleTimeString()}</span></div><small>已完成</small></div>)}</div> : <div className="activity-empty"><MessageSquare size={18} /><span>发送需求后，Agent 的每一步都会显示在这里</span></div>}</div>
        {renderedVideo && <div className="preview-card"><div className="card-head"><div><div className="eyebrow">FINAL OUTPUT</div><h2>Agent 生成的成片</h2></div><span className="format-chip">MP4</span></div><div className="video-stage"><video controls src={renderedVideo} /></div></div>}
      </section>
      <aside className="right-panel"><div className="panel-title"><span>AGENT CONSOLE</span><span className="live-pill"><i></i> LIVE</span></div><div className="assistant-card"><div className="assistant-avatar"><WandSparkles size={17} /></div><div><b>FlashSlice Agent</b><span>视觉剪辑助手</span></div></div><div className="suggestion"><span>可以这样开始</span><button onClick={() => setMessage('分析当前视频，找出一个精彩团战并生成 20 秒成片')}>分析一个精彩团战 <ChevronRight size={14} /></button><button onClick={() => setMessage('先读取视频信息，不要剪辑')}>读取视频信息 <ChevronRight size={14} /></button></div><div className="chat-box"><div className="chat-label">你的剪辑要求</div><textarea value={message} onChange={e => setMessage(e.target.value)} placeholder="例如：找出马克最精彩的一次团战，保留前因后果，剪成 20 秒横屏视频" /><button className="send-btn" onClick={sendMessage} disabled={sending || !video}>{sending ? <LoaderCircle size={17} className="spin" /> : <Send size={17} />}<span>{sending ? '正在提交...' : '发送给 Agent'}</span></button>{!video && <small className="hint">请先上传视频</small>}</div>{session?.final_text && <div className="agent-result"><div className="chat-label">Agent 返回</div><p>{session.final_text}</p></div>}{error && <div className="error-box">{error}</div>}</aside>
    </main>
  </div>
}

createRoot(document.getElementById('root')).render(<App />)
