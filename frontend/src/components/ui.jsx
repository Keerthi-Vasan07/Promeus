import { useState } from 'react'
import { AlertTriangle, CircleCheck, Info, LoaderCircle, OctagonAlert } from 'lucide-react'
import { STATUS_TONE, label } from './format'

export const PageHead = ({ title, children, actions }) => (
  <div className="page-head">
    <div><h1>{title}</h1>{children && <p>{children}</p>}</div>
    {actions && <div className="actions">{actions}</div>}
  </div>
)

export const Card = ({ title, sub, actions, children, flush, className = '' }) => (
  <section className={`card ${className}`}>
    {(title || actions) && (
      <header className="card-head">
        <div><h2>{title}</h2>{sub && <div className="sub">{sub}</div>}</div>
        {actions && <div className="actions">{actions}</div>}
      </header>
    )}
    <div className={`card-body ${flush ? 'flush' : ''}`}>{children}</div>
  </section>
)

export const Stat = ({ label: l, value, hint, tone }) => (
  <div className="card stat">
    <div className="label">{l}</div>
    <div className="value" style={tone ? { color: `var(--${tone})` } : undefined}>{value ?? '–'}</div>
    {hint && <div className="hint">{hint}</div>}
  </div>
)

export const Badge = ({ tone = 'neutral', children, title }) => <span className={`badge ${tone}`} title={title}>{children}</span>
export const StatusBadge = ({ status }) => <Badge tone={STATUS_TONE[status] || 'neutral'}>{label(status)}</Badge>
export const Dot = ({ tone = '' }) => <span className={`dot ${tone}`} />

export const Btn = ({ kind = '', size = '', busy, icon: Icon, children, ...p }) => (
  <button type="button" className={`btn ${kind} ${size}`} disabled={busy || p.disabled} {...p}>
    {busy ? <LoaderCircle size={15} className="spin" /> : Icon ? <Icon size={15} /> : null}{children}
  </button>
)

const ICONS = { info: Info, warn: AlertTriangle, danger: OctagonAlert, ok: CircleCheck }
export const Banner = ({ tone = 'info', children }) => {
  const I = ICONS[tone]
  return <div className={`banner ${tone}`} role={tone === 'danger' ? 'alert' : 'note'}><I size={16} /><div>{children}</div></div>
}

export const Field = ({ label: l, help, children }) => (
  <div className="field"><label>{l}</label>{children}{help && <span className="help">{help}</span>}</div>
)

export const Empty = ({ children }) => <div className="empty">{children}</div>
export const Loading = ({ children = 'Loading…' }) => <div className="empty"><LoaderCircle size={18} className="spin" style={{ verticalAlign: -4, marginRight: 8 }} />{children}</div>
export const ErrorNote = ({ error }) => (error ? <Banner tone="danger">{error}</Banner> : null)

export const Bar = ({ value, tone = '', mark }) => (
  <div className="bar-wrap">
    <div className={`bar ${tone}`}><i style={{ width: `${Math.max(0, Math.min(1, value || 0)) * 100}%` }} /></div>
    {mark != null && <span className="bar-mark" style={{ left: `calc(${mark * 100}% - 1px)` }} title={`threshold ${(mark * 100).toFixed(0)}%`} />}
  </div>
)

export const KV = ({ items }) => (
  <dl className="kv">{items.filter(Boolean).map(([k, v]) => [<dt key={`${k}-k`}>{k}</dt>, <dd key={`${k}-v`}>{v ?? '–'}</dd>])}</dl>
)

export function Tabs({ tabs, value, onChange }) {
  return <div className="tabs" role="tablist">{tabs.map(([k, l]) => (
    <button key={k} role="tab" aria-selected={value === k} className={`tab ${value === k ? 'on' : ''}`} onClick={() => onChange(k)}>{l}</button>
  ))}</div>
}

/** Minimal syntax-highlighted JSON viewer. */
export function JsonView({ data, max = 360 }) {
  const text = JSON.stringify(data, null, 2) ?? ''
  const html = text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/("(\\u[\da-fA-F]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)/g, (m) => {
    let c = 'n'
    if (m.startsWith('"')) c = m.endsWith(':') ? 'k' : 's'
    else if (/true|false|null/.test(m)) c = 'b'
    return `<span class="${c}">${m}</span>`
  })
  return <pre className="json" style={{ maxHeight: max }} dangerouslySetInnerHTML={{ __html: html }} />
}

/** Two-step confirmation for destructive actions (no window.confirm). */
export function ConfirmBtn({ children, onConfirm, busy, ...p }) {
  const [arm, setArm] = useState(false)
  if (!arm) return <Btn kind="danger" size="sm" onClick={() => setArm(true)} {...p}>{children}</Btn>
  return (
    <span className="row">
      <Btn kind="danger" size="sm" busy={busy} onClick={async () => { await onConfirm(); setArm(false) }}>Confirm</Btn>
      <Btn kind="ghost" size="sm" onClick={() => setArm(false)}>Cancel</Btn>
    </span>
  )
}

export function Table({ columns, rows, onRowClick, selected, empty = 'Nothing to show yet.', maxHeight }) {
  if (!rows || rows.length === 0) return <Empty>{empty}</Empty>
  return (
    <div className="scroll" style={maxHeight ? { maxHeight } : undefined}>
      <table className="t">
        <thead><tr>{columns.map((c) => <th key={c.key} className={c.right ? 'r' : ''}>{c.title}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.id ?? i} className={`${onRowClick ? 'click' : ''} ${selected != null && selected === r.id ? 'sel' : ''}`} onClick={onRowClick ? () => onRowClick(r) : undefined}>
              {columns.map((c) => <td key={c.key} className={c.right ? 'r' : ''}>{c.render ? c.render(r) : r[c.key]}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const SimBadge = () => <Badge tone="amber" title="Telemetry is synthetic; no real sensor is connected.">Simulation</Badge>
export const DemoBadge = ({ children = 'Synthetic data' }) => <Badge tone="amber">{children}</Badge>
