import { NavLink, Outlet } from 'react-router-dom'
import { Activity, Bot, Boxes, Database, FlaskConical, LayoutDashboard, MessageSquareText, ShieldCheck } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useLive } from '../hooks/useLive'
import { Dot } from '../components/ui'

const NAV = [
  ['/', 'Overview', LayoutDashboard], ['/edge', 'Edge intelligence', Activity], ['/agent', 'AI agent center', Bot],
  ['/feedback', 'Feedback intelligence', MessageSquareText], ['/classes', 'Semantic classes', Boxes],
  ['/validation', 'Validation center', ShieldCheck], ['/memory', 'Adaptive memory', Database], ['/evaluation', 'Evaluation center', FlaskConical],
]

export default function AppLayout() {
  const { data: st, error } = useApi(api.status, [], { poll: 6000 })
  const live = useLive()
  const ollama = st?.health?.ollama
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">P</div>
          <div><div className="brand-name">PROMEUS</div><div className="brand-sub">Safe feedback-driven adaptation</div></div>
        </div>
        <nav className="nav" aria-label="Primary">
          {NAV.map(([to, text, Icon]) => <NavLink key={to} to={to} end={to === '/'}><Icon size={17} />{text}</NavLink>)}
        </nav>
        <div className="side-foot">
          <div className="row"><span>Backend API</span><span className="row"><Dot tone={error ? 'red' : st ? 'green' : 'amber'} />{error ? 'offline' : st ? 'online' : '…'}</span></div>
          <div className="row"><span>Live stream</span><span className="row"><Dot tone={live.connected ? 'green' : 'amber'} />{live.connected ? 'connected' : 'reconnecting'}</span></div>
          <div className="row"><span>{ollama?.is_real === false ? 'Offline analyzer' : 'Ollama'}</span><span className="row"><Dot tone={ollama?.available ? 'green' : 'red'} />{ollama?.available ? 'ready' : 'unavailable'}</span></div>
        </div>
      </aside>
      <main className="main"><Outlet context={{ status: st }} /></main>
    </div>
  )
}
