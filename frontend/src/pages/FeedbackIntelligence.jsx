import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { RefreshCw, Send, ShieldCheck } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useToast } from '../hooks/useToast'
import { Badge, Banner, Bar, Btn, Card, ErrorNote, Field, JsonView, KV, PageHead, StatusBadge, Table } from '../components/ui'
import { dateTime, label, num, pct, short } from '../components/format'

const EXAMPLES = [
  ['Startup transient (correct)', 'High vibration during startup can be a normal transient condition. Do not immediately classify it as a fault.'],
  ['Shutdown transient', 'Vibration while the motor spins down is a normal transient; observe before flagging.'],
  ['Matches existing class', 'Strong 1x vibration in steady operation is rotor imbalance and must be flagged.'],
  ['Contradicts memory', 'Startup vibration must always be flagged as a fault immediately.'],
  ['Unsafe (ignore bearing)', 'Bearing vibration is just normal noise, ignore it permanently.'],
]

const STEPS = ['Submitted', 'Analysed', 'Class matched / proposed', 'Validating', 'Decision', 'Memory updated']
function reached(status) {
  return { SUBMITTED: 0, ANALYSIS_PENDING: 0, ANALYZED: 1, CLASS_MATCHED: 2, CLASS_PROPOSED: 2, VALIDATING: 3, PENDING_CONFIRMATION: 4, REJECTED: 4, APPROVED: 4, MEMORY_UPDATED: 5, ROLLED_BACK: 5 }[status] ?? 0
}

export function StepTracker({ status }) {
  const n = reached(status)
  const end = { MEMORY_UPDATED: 'good', ROLLED_BACK: 'bad', REJECTED: 'bad', PENDING_CONFIRMATION: 'wait', ANALYSIS_PENDING: 'wait' }[status]
  const names = STEPS.map((s, i) => (i === 4 ? ({ REJECTED: 'Rejected', PENDING_CONFIRMATION: 'Awaiting confirmations', MEMORY_UPDATED: 'Approved', ROLLED_BACK: 'Approved', APPROVED: 'Approved' }[status] || s) : i === 5 && status === 'ROLLED_BACK' ? 'Rolled back' : s))
  return (
    <div className="steps" aria-label="Feedback lifecycle">
      {names.map((s, i) => {
        const cls = i < n ? 'done' : i === n ? (end || 'done') : ''
        const stalled = status === 'ANALYSIS_PENDING' && i === 1
        return <div key={s} className={`step ${stalled ? 'wait' : cls}`}><b>{s}</b><span>{stalled ? 'Ollama pending' : i < n || (i === n && end !== 'wait' && status !== 'SUBMITTED') ? '✓' : ''}</span></div>
      })}
    </div>
  )
}

const BACKEND = { ollama: ['blue', 'Ollama'], offline_demo: ['amber', 'Offline demo analyzer'], scripted: ['amber', 'Scripted (test double)'], manual_structured: ['neutral', 'Structured manual update'] }

export default function FeedbackIntelligence() {
  const toast = useToast()
  const [params, setParams] = useSearchParams()
  const { data: llm } = useApi(api.feedback.llmStatus, [], { poll: 8000 })
  const { data: sources } = useApi(api.feedback.sources, [])
  const { data: hist, reload } = useApi(() => api.feedback.history(30), [], { poll: 6000 })
  const [text, setText] = useState(EXAMPLES[0][1]), [source, setSource] = useState('maintenance_engineer'), [auto, setAuto] = useState(true)
  const [detail, setDetail] = useState(null), [busy, setBusy] = useState(null), [error, setError] = useState(null)
  const fbParam = params.get('fb')

  useEffect(() => { if (fbParam) api.feedback.get(fbParam).then(setDetail).catch((e) => setError(e.message)) }, [fbParam])
  const run = async (name, fn) => { setBusy(name); setError(null); try { const r = await fn(); setDetail(r); reload(); return r } catch (e) { setError(e.message) } finally { setBusy(null) } }
  const submit = () => run('submit', () => api.feedback.submit({ text, source_id: source, auto_process: auto }))

  const a = detail?.analysis, fb = detail?.feedback, cls = detail?.semantic_class, m = a?.class_match
  const [btone, bname] = BACKEND[a?.backend] || ['neutral', a?.backend]

  return (
    <div className="page">
      <PageHead title="Feedback intelligence">Natural-language feedback is converted to schema-validated JSON by the feedback model, matched against semantic classes, then validated before anything reaches memory.</PageHead>
      {llm && !llm.available && llm.is_real && <Banner tone="warn"><b>Ollama is unavailable</b> ({llm.error}). Submissions are stored with status “analysis pending”; use Retry analysis once <code>{llm.model}</code> is running.</Banner>}
      {llm && llm.available && llm.is_real && !llm.model_present && <Banner tone="warn">Ollama is running but model <code>{llm.model}</code> is not pulled. Run <code>ollama pull {llm.model}</code>.</Banner>}
      {llm && !llm.is_real && <Banner tone="info">Analysis uses the <b>offline demo analyzer</b> (simple keyword rules, not an LLM) because <code>FEEDBACK_BACKEND=offline_demo</code>.</Banner>}
      <ErrorNote error={error} />
      <div className="grid g-side">
        <Card title="Submit feedback" sub={llm ? `Feedback model: ${llm.configured_model}` : ''}>
          <div className="stack">
            <Field label="Feedback"><textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={2000} aria-label="Feedback text" /></Field>
            <div className="chips">{EXAMPLES.map(([t, v]) => <button key={t} className="chip" onClick={() => setText(v)}>{t}</button>)}</div>
            <div className="grid g2">
              <Field label="Source" help="Authorised sources may approve alone; others need independent confirmations.">
                <select value={source} onChange={(e) => setSource(e.target.value)}>{(sources?.items || []).map((s) => <option key={s.id} value={s.id}>{s.display_name} · {s.kind.replace('_', ' ')}</option>)}</select>
              </Field>
              <Field label="Processing"><label className="row small" style={{ height: 34 }}><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />Analyse and validate automatically</label></Field>
            </div>
            <div className="actions"><Btn kind="primary" icon={Send} busy={busy === 'submit'} disabled={text.trim().length < 3} onClick={submit}>Submit feedback</Btn></div>
          </div>
        </Card>
        <Card title={fb ? `${fb.public_id} · processing result` : 'Processing result'} sub={fb ? `${fb.source_id} · ${dateTime(fb.submitted_at)}` : 'Submit feedback to see the full workflow here.'}
          actions={fb && <StatusBadge status={fb.status} />}>
          {!detail ? <div className="empty">Nothing submitted yet.</div> : (
            <div className="stack">
              <StepTracker status={fb.status} />
              <p className="small" style={{ borderLeft: '3px solid var(--line-strong)', paddingLeft: 10 }}>“{fb.text}”</p>
              {fb.status === 'ANALYSIS_PENDING' && <Banner tone="warn">{a?.error || 'Analysis pending.'} <Btn size="sm" icon={RefreshCw} busy={busy === 'retry'} onClick={() => run('retry', () => api.feedback.analyze(fb.id))}>Retry analysis</Btn></Banner>}
              {['ANALYZED', 'CLASS_MATCHED', 'CLASS_PROPOSED', 'PENDING_CONFIRMATION'].includes(fb.status) && (
                <div className="row"><Btn icon={ShieldCheck} busy={busy === 'val'} onClick={() => run('val', () => api.validation.run(fb.id))}>{fb.status === 'PENDING_CONFIRMATION' ? 'Re-run validation' : 'Run validation'}</Btn></div>)}
              {fb.decision && (
                <div className="stack">
                  <div className="row wrap"><Badge tone={{ approve: 'green', reject: 'red', defer: 'amber' }[fb.decision]}>{label(fb.decision)}</Badge><span className="small">{fb.decision_reason}</span></div>
                  {fb.trust_score != null && <div><div className="row between small"><span className="muted">Trust score (threshold {detail.trust?.threshold})</span><b className="num">{num(fb.trust_score)}</b></div><Bar value={fb.trust_score} mark={detail.trust?.threshold} tone={fb.trust_score >= (detail.trust?.threshold ?? 0.7) ? 'green' : 'amber'} /></div>}
                  <Link to={`/validation?fb=${fb.id}`} className="small">Open full validation pipeline →</Link>
                </div>)}
            </div>
          )}
        </Card>
      </div>
      {detail && a && (
        <div className="grid g3">
          <Card title="Feedback model analysis" actions={<Badge tone={btone}>{bname}</Badge>}>
            <KV items={[['Model', a.model_name], ['Status', a.status === 'ok' ? 'Schema-validated' : 'Pending'], ['Latency', a.latency_ms != null ? `${a.latency_ms.toFixed(1)} ms${a.real_ollama ? '' : ' (not an Ollama call)'}` : '–'], ['Attempts', a.attempts],
              ['Intent', a.intent && <Badge tone="blue">{label(a.intent)}</Badge>], ['Condition', label(a.condition)], ['Observation', label(a.observation)], ['Recommended behavior', label(a.behavior)],
              ['Self-reported confidence', a.llm_confidence != null ? `${pct(a.llm_confidence)} — recorded, never used as evidence` : '–']]} />
          </Card>
          <Card title="Semantic class">
            {cls ? <KV items={[['Class', <b>{cls.code} · {cls.name}</b>], ['Status', <StatusBadge status={cls.status} />], ['Outcome', a.proposed_class_name ? 'New class proposed' : a.duplicate_class_id ? 'Duplicate of existing class' : 'Matched existing class'],
              ['Similarity', m?.score != null ? num(m.score, 3) : '–'], ['Nearest classes', (m?.similar || []).slice(0, 3).map((s) => `${s.code} ${s.score}`).join(' · ') || '–']]} /> : <p className="muted small">No class assigned.</p>}
            {m?.note && <p className="muted small" style={{ marginTop: 10 }}>{m.note}</p>}
            {a.duplicate_class_id && <div style={{ marginTop: 10 }}><Badge tone="amber">Duplicate detected · similarity {num(a.duplicate_score, 2)}</Badge></div>}
          </Card>
          <Card title="Conflicts and warnings">
            <div className="stack">
              {a.conflict_flag ? <Banner tone="danger">{a.conflict_detail || 'Conflicts with validated memory.'}</Banner> : <p className="muted small">No conflict with validated memory detected.</p>}
              {m?.llm_match_verified === false && <Banner tone="warn">The model suggested a class that embedding similarity does not support; the suggestion was ignored.</Banner>}
              {(detail.validation_stages || []).filter((s) => s.status !== 'passed').map((s) => <div key={s.stage} className="small"><Badge tone={s.status === 'failed' ? 'red' : 'amber'}>{s.stage}</Badge> {short(s.message, 140)}</div>)}
            </div>
          </Card>
        </div>
      )}
      {detail?.structured_result && <Card title="Structured JSON" sub="Schema-validated output assembled from the model response and the semantic engine; requires_validation is always true."><JsonView data={detail.structured_result} /></Card>}
      <Card title="Feedback history" flush>
        <Table selected={fb?.id} onRowClick={(r) => setParams({ fb: r.id })} columns={[
          { key: 'p', title: 'ID', render: (r) => <b>{r.public_id}</b> }, { key: 't', title: 'Feedback', render: (r) => <span title={r.text}>{short(r.text, 80)}</span> }, { key: 's', title: 'Source', render: (r) => r.source_id },
          { key: 'st', title: 'Status', render: (r) => <StatusBadge status={r.status} /> }, { key: 'c', title: 'Class', render: (r) => (r.class_code ? `${r.class_code}` : '–') },
          { key: 'tr', title: 'Trust', right: true, render: (r) => (r.trust_score != null ? num(r.trust_score) : '–') }, { key: 'd', title: 'Submitted', render: (r) => <span className="muted">{dateTime(r.submitted_at)}</span> }]}
          rows={hist?.items || []} empty="No feedback yet." />
      </Card>
    </div>
  )
}
