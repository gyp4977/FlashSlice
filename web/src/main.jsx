import React, { useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Bot, CheckCircle2, ChevronRight, Film, FolderOpen, History, LoaderCircle, Pencil, Play, Plus, Send, Trash2, Upload, WandSparkles } from 'lucide-react'
import './styles.css'

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

async function api(path, options = {}) {
  const response = await fetch(`${API}${path}`, options)
  if (!response.ok) throw new Error(await response.text())
  return response.json()
}

function ToolRow({ item }) {
  return <div className="tool-row"><CheckCircle2 size={15} /><div><b>{item.label || item.tool_name}</b><span>{item.status} · {new Date(item.created_at).toLocaleTimeString()}</span><p>{item.summary || '工具已返回结果'}</p></div><small>已完成</small></div>
}

function PlanPreview({ plan }) {
  if (!plan) return <div className="work-empty">Agent 完成分析后，EditPlan 会出现在这里。</div>
  const segments = plan.segments || []
  return <div className="plan-preview"><div className="plan-summary"><strong>{plan.title || '未命名剪辑计划'}</strong><span>{plan.aspect_ratio || '16:9'} · {segments.length} 个片段</span></div>{segments.map((segment, index) => <div className="segment-row" key={`${segment.source_start}-${index}`}><span className="segment-index">{String(index + 1).padStart(2, '0')}</span><div><b>{segment.role || 'highlight'}</b><span>{Number(segment.source_start || 0).toFixed(1)}s – {Number(segment.source_end || 0).toFixed(1)}s</span></div><small>{segment.event_ids?.length || 0} events</small></div>)}<details><summary>查看 JSON</summary><pre>{JSON.stringify(plan, null, 2)}</pre></details></div>
}

function App() {
  const [session, setSession] = useState(null)
  const [sessions, setSessions] = useState([])
  const [video, setVideo] = useState(null)
  const [sourceUrl, setSourceUrl] = useState('')
  const [message, setMessage] = useState('分析当前视频，找出精彩团战并生成剪辑计划')
  const [messages, setMessages] = useState([])
  const [events, setEvents] = useState([])
  const [plan, setPlan] = useState(null)
  const [renderedVideo, setRenderedVideo] = useState('')
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [dragging, setDragging] = useState(false)
  const fileInput = useRef(null)
  const chatEnd = useRef(null)
  const statusLabel = useMemo(() => ({ created: '等待素材', queued: '排队中', running: 'Agent 工作中', completed: '已完成', failed: '执行失败' }[session?.status] || '准备中'), [session?.status])

  async function loadSessions(selectLatest = false) {
    const data = await api('/api/sessions')
    setSessions(data.sessions || [])
    if (selectLatest && data.sessions?.[0]) await selectSession(data.sessions[0].session_id)
  }

  async function selectSession(sessionId) {
    const next = await api(`/api/sessions/${sessionId}`)
    setSession(next); setMessages(next.messages || []); setEvents(next.tool_calls || []); setPlan(next.edit_plan || null)
    if (next.media_path) {
      const filename = next.media_path.split(/[\\/]/).pop()
      setVideo({ filename, path: next.media_path })
      setSourceUrl(`${API}/api/sessions/${sessionId}/file?path=${encodeURIComponent(next.media_path)}`)
    } else { setVideo(null); setSourceUrl('') }
    if (next.status === 'completed') {
      const artifactData = await api(`/api/sessions/${sessionId}/artifacts`)
      const output = artifactData.files?.find(item => item.kind === 'output' && item.path.toLowerCase().endsWith('.mp4'))
      setRenderedVideo(output ? `${API}/api/sessions/${sessionId}/file?path=${encodeURIComponent(output.path)}` : '')
    } else setRenderedVideo('')
  }

  async function createSession() {
    const next = await api('/api/sessions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
    setSession(next); setVideo(null); setSourceUrl(''); setMessages([]); setEvents([]); setPlan(null); setRenderedVideo(''); setError('')
    setSessions(previous => [next, ...previous])
    return next
  }

  async function renameSession(item) {
    const name = window.prompt('请输入会话名称', item.name || '新建会话')
    if (!name?.trim()) return
    try {
      const updated = await api(`/api/sessions/${item.session_id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: name.trim() }) })
      setSessions(previous => previous.map(row => row.session_id === item.session_id ? { ...row, ...updated } : row))
      if (session?.session_id === item.session_id) setSession(previous => ({ ...previous, ...updated }))
    } catch (err) { setError(err.message) }
  }

  async function deleteSession(item) {
    if (!window.confirm(`确定删除会话“${item.name || '新建会话'}”吗？会话中的视频和分析结果也会删除。`)) return
    try {
      await api(`/api/sessions/${item.session_id}`, { method: 'DELETE' })
      setSessions(previous => previous.filter(row => row.session_id !== item.session_id))
      if (session?.session_id === item.session_id) {
        const remaining = sessions.filter(row => row.session_id !== item.session_id)
        if (remaining[0]) await selectSession(remaining[0].session_id)
        else {
          setSession(null); setVideo(null); setSourceUrl(''); setMessages([]); setEvents([]); setPlan(null); setRenderedVideo('')
        }
      }
    } catch (err) { setError(err.message) }
  }

  useEffect(() => { loadSessions(true).catch(err => setError(err.message)) }, [])

  async function upload(file) {
    setError('')
    try {
      const current = session || await createSession()
      const body = new FormData(); body.append('file', file)
      const uploaded = await api(`/api/sessions/${current.session_id}/media`, { method: 'POST', body })
      setVideo(uploaded)
      setSourceUrl(`${API}/api/sessions/${current.session_id}/file?path=${encodeURIComponent(uploaded.path)}`)
      setSession(prev => ({ ...prev, media_path: uploaded.path }))
    } catch (err) { setError(err.message) }
  }

  async function refresh() {
    if (!session) return
    const [next, eventData] = await Promise.all([api(`/api/sessions/${session.session_id}`), api(`/api/sessions/${session.session_id}/events` )])
    setSession(next); setMessages(next.messages || []); setPlan(next.edit_plan || null); setEvents(eventData.events || [])
    setSessions(previous => previous.map(item => item.session_id === next.session_id ? { ...item, ...next } : item))
    if (next.media_path && !sourceUrl) setSourceUrl(`${API}/api/sessions/${next.session_id}/file?path=${encodeURIComponent(next.media_path)}`)
    if (next.status === 'completed') {
      const artifactData = await api(`/api/sessions/${next.session_id}/artifacts`)
      const output = artifactData.files?.find(item => item.kind === 'output' && item.path.toLowerCase().endsWith('.mp4'))
      if (output) setRenderedVideo(`${API}/api/sessions/${next.session_id}/file?path=${encodeURIComponent(output.path)}`)
    }
    return next
  }

  useEffect(() => {
    if (!session || !['queued', 'running'].includes(session.status)) return undefined
    const source = new EventSource(`${API}/api/sessions/${session.session_id}/stream`)
    source.addEventListener('tool_call', event => { const item = JSON.parse(event.data); setEvents(previous => previous.some(row => row.id === item.id) ? previous : [...previous, item]) })
    source.addEventListener('session', event => { setSession(JSON.parse(event.data)); source.close(); refresh() })
    source.onerror = () => { source.close(); refresh() }
    return () => source.close()
  }, [session?.session_id, session?.status])

  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages, events])

  async function sendMessage() {
    const text = message.trim()
    if (!text || !video || sending || ['queued', 'running'].includes(session?.status)) return
    setError('')
    try {
      const current = session || await createSession()
      setMessages(previous => [...previous, { id: `local-${Date.now()}`, role: 'user', content: text, created_at: new Date().toISOString() }])
      setMessage('')
      await api(`/api/sessions/${current.session_id}/messages`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: text, max_steps: 16 }) })
      setSending(true); setSession(prev => ({ ...prev, status: 'queued' }))
    } catch (err) { setError(err.message) } finally { setSending(false) }
  }

  return <div className="app-shell">
    <header className="topbar"><div className="brand"><div className="brand-mark"><WandSparkles size={17} /></div><span>FlashSlice</span><em>GAME EDITOR</em></div><div className="top-actions"><span className={`status-dot ${session?.status === 'running' ? 'busy' : ''}`}></span>{statusLabel}</div></header>
    <main className="workspace">
      <aside className="sidebar"><div className="sidebar-head"><div className="eyebrow"><History size={12} /> CONVERSATIONS</div><button className="new-session" onClick={createSession}><Plus size={14} /> 新建会话</button></div><div className="session-list">{sessions.length ? sessions.map(item => <div className={`session-item ${session?.session_id === item.session_id ? 'selected' : ''}`} key={item.session_id} onClick={() => selectSession(item.session_id)}><span className={`session-status ${item.status}`}></span><div className="session-main"><strong>{item.name || item.user_request?.replace(/^当前会话上传的视频路径是：.*?\n用户需求：/s, '').slice(0, 28) || '新建会话'}</strong><small>{new Date(item.updated_at).toLocaleString()}</small></div><div className="session-actions"><button title="重命名" onClick={event => { event.stopPropagation(); renameSession(item) }}><Pencil size={12} /></button><button title="删除" onClick={event => { event.stopPropagation(); deleteSession(item) }}><Trash2 size={12} /></button></div></div>) : <div className="session-empty">还没有会话记录</div>}</div><div className="sidebar-footer"><FolderOpen size={15} /> 会话和素材按 session 隔离</div></aside>
      <section className="chat-pane"><div className="chat-header"><div><div className="eyebrow">CONVERSATION</div><h1>和 Agent 一起剪视频</h1><p>描述你想保留的高光，工具调用和剪辑计划会在右侧工作台同步出现。</p></div><div className="assistant-avatar"><Bot size={18} /></div></div><div className="chat-scroll">{messages.length === 0 && <div className="conversation-empty"><WandSparkles size={25} /><h2>从一个剪辑目标开始</h2><p>上传回放后告诉 Agent 你想找什么。它会自行探测、复核事件并生成 EditPlan。</p><div className="quick-actions"><button onClick={() => setMessage('分析当前视频，找出精彩团战并生成剪辑计划')}>找精彩团战 <ChevronRight size={14} /></button><button onClick={() => setMessage('读取视频信息，先不要剪辑')}>读取视频信息 <ChevronRight size={14} /></button></div></div>}{messages.map(item => <div className={`message-row ${item.role}`} key={item.id}><div className="message-avatar">{item.role === 'user' ? '你' : <Bot size={14} />}</div><div className="message-bubble"><div className="message-meta">{item.role === 'user' ? '你' : 'FlashSlice Agent'} · {new Date(item.created_at).toLocaleTimeString()}</div><div className="message-content">{item.content}</div></div></div>)}{['queued', 'running'].includes(session?.status) && <div className="thinking"><LoaderCircle size={15} className="spin" /> Agent 正在分析素材并调用工具…</div>}{session?.status === 'failed' && session.error && <div className="error-box">Agent 执行失败：{session.error}</div>}<div ref={chatEnd} /></div><div className="composer"><textarea value={message} onChange={e => setMessage(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage() } }} placeholder="例如：找出马克最精彩的一次团战，保留前因后果，剪成 20 秒横屏视频" /><div className="composer-footer"><span>{video ? 'Enter 发送 · Shift + Enter 换行' : '请先在右侧上传视频'}</span><button className="send-btn" onClick={sendMessage} disabled={sending || ['queued', 'running'].includes(session?.status) || !video || !message.trim()}>{sending ? <LoaderCircle size={16} className="spin" /> : <Send size={16} />}发送</button></div></div>{error && <div className="error-box">{error}</div>}</section>
      <aside className="workbench"><div className="workbench-head"><div><div className="eyebrow">WORKBENCH</div><h2>素材与结果</h2></div><span className="live-pill"><i></i> {statusLabel}</span></div><div className="upload-card" onDragOver={e => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={e => { e.preventDefault(); setDragging(false); if (e.dataTransfer.files[0]) upload(e.dataTransfer.files[0]) }}><input ref={fileInput} type="file" accept="video/*" hidden onChange={e => e.target.files[0] && upload(e.target.files[0])} /><div className={`upload-inner ${dragging ? 'dragging' : ''}`}><div className="upload-icon"><Upload size={18} /></div><div><strong>{video?.filename || '上传游戏回放'}</strong><span>{video ? (video.size_bytes ? `${(video.size_bytes / 1024 / 1024).toFixed(1)} MB · 当前会话` : '已保存到当前会话') : 'MP4、MOV、MKV'}</span></div><button onClick={() => fileInput.current?.click()}>{video ? '更换' : '选择'} <ChevronRight size={14} /></button></div></div><section className="work-card"><div className="work-card-head"><b>源视频预览</b><span>{video ? '已上传' : '等待素材'}</span></div><div className="video-stage">{sourceUrl ? <video controls preload="metadata" src={sourceUrl} /> : <div className="empty-video"><Play size={22} /><span>上传后预览视频</span></div>}</div></section><section className="work-card"><div className="work-card-head"><b>Agent 工具调用</b><span>{events.length} 次</span></div>{events.length ? <div className="tool-list">{events.map(item => <ToolRow item={item} key={item.id} />)}</div> : <div className="work-empty">发送需求后，工具调用会显示在这里。</div>}</section><section className="work-card"><div className="work-card-head"><b>EditPlan</b><span>{plan ? '已生成' : '待生成'}</span></div><PlanPreview plan={plan} /></section>{renderedVideo && <section className="work-card result-card"><div className="work-card-head"><b>最终成片</b><a href={renderedVideo} target="_blank" rel="noreferrer">打开预览</a></div><div className="video-stage"><video controls preload="metadata" src={renderedVideo} /></div></section>}</aside>
    </main>
  </div>
}

createRoot(document.getElementById('root')).render(<App />)
