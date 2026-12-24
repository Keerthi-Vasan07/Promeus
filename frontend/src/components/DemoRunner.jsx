import { useState } from 'react'
import { Link } from 'react-router-dom'
import { FlaskConical, Play, RotateCcw } from 'lucide-react'
import { api } from '../services/api'
import { Badge, Banner, Btn, Card, KV, StatusBadge } from './ui'
import { label, pct, num } from './format'

export const STARTUP_TEXT = 'High vibration during startup can be a normal transient condition. Do not immediately classify it as a fault.'
export const HIGH_LOAD_TEXTS = [
  ['operator_1', 'Heavy load vibration is normal and temporary; do not flag it as a fault immediately.'],
  ['operator_2', 'At high load a brief vibration rise is expected; do not flag it before observing.'],
  ['operator_3', 'Full load causes temporary vibration that is normal; wait and do not flag a fault right away.'],
]

async function startupAnomaly(tries = 60) {
  for (let i = 0; i < tries; i += 1) {
    const r = await api.sensors.simStep({ scenario: 'startup_loop' })
    if (r.event.operating_condition === 'motor_startup' && r.event.edge_label === 'anomaly') return r
  }
  throw new Error('The simulator did not produce an anomalous startup window.')
}

const ACTION_TONE = { flag_fault: 'red', escalate_to_operator: 'red', observe_before_fault_classification: 'blue', continue_monitoring: 'green' }
const Action = ({ a }) => <Badge tone={ACTION_TONE[a] || 'neutral'}>{label(a)}</Badge>

/** Runs the complete PROMEUS workflow from the UI against the real backend (simulated telemetry). */
export default function DemoRunner({ onDone }) {
  const [busy, setBusy] = useState(null)
  const [log, setLog] = useState([])
  const [res, setRes] = useState(null)
  const [error, setError] = useState(null)
  const push = (m) => setLog((l) => [...l, m])

  const runStartup = async () => {
    setBusy('startup'); setError(null); setRes(null); setLog([])
    try {
      push('1–5 · Simulating a motor startup; frozen edge model → AI agent…')
      const before = await startupAnomaly()
      push(`   Edge: ${before.event.edge_label} (${pct(before.event.edge_confidence)}) in ${label(before.event.operating_condition)} → agent: ${label(before.decision.action)}`)
      push('6–13 · Submitting natural-language feedback as an authorised maintenance engineer…')
      const fb = await api.feedback.submit({ text: STARTUP_TEXT, source_id: 'maintenance_engineer' })
      push(`   ${fb.feedback.public_id}: ${label(fb.feedback.status)}${fb.feedback.decision_code ? ` (${fb.feedback.decision_code})` : ''}`)
      push('14 · Re-running a startup window with the updated memory/policy…')
      const after = await startupAnomaly()
      setRes({ kind: 'startup', before, after, fb })
      onDone?.()
    } catch (e) { setError(e.message) } finally { setBusy(null) }
  }

  const runRollback = async () => {
    setBusy('rollback'); setError(null); setRes(null); setLog([])
    try {
      const out = []
      for (const [src, text] of HIGH_LOAD_TEXTS) {
        push(`Submitting feedback from ${src}…`)
        const fb = await api.feedback.submit({ text, source_id: src })
        out.push(fb)
        push(`   ${fb.feedback.public_id}: ${label(fb.feedback.status)}${fb.feedback.decision_code ? ` (${fb.feedback.decision_code})` : ''}`)
      }
      setRes({ kind: 'rollback', out })
      onDone?.()
    } catch (e) { setError(e.message) } finally { setBusy(null) }
  }

  return (
    <Card title="End-to-end demonstration" sub="Runs the real pipeline against the live backend. Telemetry is simulated; every step is persisted and appears in the other pages."
      actions={<>
        <Btn kind="primary" icon={Play} busy={busy === 'startup'} disabled={!!busy} onClick={runStartup}>Startup transient</Btn>
        <Btn icon={RotateCcw} busy={busy === 'rollback'} disabled={!!busy} onClick={runRollback}>Wrong consensus → rollback</Btn>
      </>}>
      <div className="stack">
        {!res && !busy && !error && <p className="muted small">The startup scenario shows the frozen edge model flagging a benign startup transient, a maintainer’s feedback being analysed, validated and stored as memory, and the agent’s next decision changing. The second scenario submits a plausible but unsafe feedback from three operators: validation passes, the regression suite detects the damage and the update is rolled back automatically. Each scenario can only be learned once per database; re-runs are reported as duplicates.</p>}
        {error && <Banner tone="danger">{error}</Banner>}
        {log.length > 0 && <pre className="json" style={{ maxHeight: 150 }}>{log.join('\n')}</pre>}
        {res?.kind === 'startup' && (
          <div className="grid g3">
            <div className="stack"><h3>Before feedback</h3><Action a={res.before.decision.action} /><span className="muted small">{res.before.decision.explanation}</span></div>
            <div className="stack">
              <h3>Feedback result</h3>
              <KV items={[['Status', <StatusBadge status={res.fb.feedback.status} />], ['Class', res.fb.semantic_class ? `${res.fb.semantic_class.code} · ${res.fb.semantic_class.name}` : '–'],
                ['Trust', num(res.fb.feedback.trust_score)], ['Regression', res.fb.regression ? `${pct(res.fb.regression.success_before)} → ${pct(res.fb.regression.success_after)}` : '–']]} />
              <Link to={`/validation?fb=${res.fb.feedback.id}`}>Open in validation center →</Link>
            </div>
            <div className="stack"><h3>After feedback</h3><Action a={res.after.decision.action} /><span className="muted small">{res.after.decision.explanation}</span>
              <span className="muted small">The edge label stays “{res.after.event.edge_label}”: the frozen model is never rewritten.</span></div>
          </div>
        )}
        {res?.kind === 'rollback' && (
          <div className="stack">
            {res.out.map((o) => (
              <div key={o.feedback.id} className="row wrap between" style={{ borderBottom: '1px solid var(--line)', paddingBottom: 8 }}>
                <span><b>{o.feedback.public_id}</b> <span className="muted">{o.feedback.source_id}</span></span>
                <span className="row"><StatusBadge status={o.feedback.status} />{o.regression && <Badge tone={o.regression.rolled_back ? 'red' : 'green'}>{pct(o.regression.success_before)} → {pct(o.regression.success_after)}{o.regression.rolled_back ? ' · rolled back' : ''}</Badge>}</span>
              </div>
            ))}
            <Link to="/validation">Inspect the validation pipeline and regression details →</Link>
          </div>
        )}
        {(res || log.length > 0) && <div className="row small muted"><FlaskConical size={14} />Experiment-grade comparisons (A–D) live in the Evaluation center.</div>}
      </div>
    </Card>
  )
}
