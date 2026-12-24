import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { AlertTriangle, CircleCheck, Minus, OctagonAlert } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { BeforeAfterBars } from '../charts/charts'
import { Badge, Banner, Bar, Card, ErrorNote, KV, Loading, PageHead, Stat, StatusBadge, Table, Tabs } from '../components/ui'
import { dateTime, label, num, pct, time } from '../components/format'

const ICON = { passed: [CircleCheck, '#22a06b'], failed: [OctagonAlert, '#d92d20'], warning: [AlertTriangle, '#dc8b0f'], skipped: [Minus, '#98a2b3'] }
const COMPONENTS = [['reliability', 'Source reliability', 'w_reliability'], ['context', 'Context verification', 'w_context'], ['consistency', 'Consistency', 'w_consistency'], ['quality', 'Analysis quality', 'w_quality'], ['corroboration', 'Independent corroboration', 'w_corroboration']]

export default function ValidationCenter() {
  const [params, setParams] = useSearchParams()
  const { data: hist, error } = useApi(() => api.validation.history(50), [], { poll: 6000 })
  const { data: cfg } = useApi(api.validation.config, [])
  const { data: audit } = useApi(() => api.audit(25), [], { poll: 10000 })
  const selected = params.get('fb') ? Number(params.get('fb')) : hist?.items?.[0]?.feedback_id
  const { data: det, error: derr } = useApi(() => api.feedback.get(selected), [selected], { enabled: selected != null })
  const [tab, setTab] = useState('pipeline')
  useEffect(() => { setTab('pipeline') }, [selected])
  if (!hist) return <div className="page"><PageHead title="Validation center" />{error ? <ErrorNote error={error} /> : <Loading />}</div>
  const c = cfg?.config, t = det?.trust, reg = det?.regression, fb = det?.feedback
  const sum = hist.summary

  return (
    <div className="page">
      <PageHead title="Validation center">Every feedback passes structure, intent, similarity, duplicate, contradiction, context and reliability checks, a trust score and independent-confirmation gate, then a regression test after a provisional update.</PageHead>
      <div className="grid g4">
        <Stat label="Trust threshold" value={c ? c.trust_threshold.toFixed(2) : '–'} hint="configurable (TRUST_THRESHOLD)" />
        <Stat label="Independent sources required" value={c?.required_confirmations} hint="distinct humans; LLM output never counts" />
        <Stat label="Regression tasks per update" value={c?.regression_tasks} hint={`rollback if success drops > ${c ? pct(c.max_success_drop) : '–'} or a safety task regresses`} />
        <Stat label="Decisions" value={`${sum.approved} / ${sum.rejected} / ${sum.deferred}`} hint="approved / rejected / awaiting confirmations" />
      </div>
      <div className="grid g-side">
        <Card title="Validation history" flush>
          <Table maxHeight={640} selected={selected} onRowClick={(r) => setParams({ fb: r.feedback_id })} empty="No validated feedback yet. Submit feedback to see the pipeline." columns={[
            { key: 'p', title: 'Feedback', render: (r) => <div><b>{r.public_id}</b> <StatusBadge status={r.status} /><div className="muted small">{r.source_id} · {time(r.decided_at)}</div></div> },
            { key: 'tr', title: 'Trust', right: true, render: (r) => (r.trust ? num(r.trust.score) : '–') }]} rows={hist.items.map((i) => ({ ...i, id: i.feedback_id }))} />
        </Card>
        <div className="stack">
          {derr && <ErrorNote error={derr} />}
          {!det ? <Card><div className="empty">Select a feedback record.</div></Card> : (
            <>
              <Card title={`${fb.public_id} · ${label(fb.decision || fb.status)}`} sub={`${fb.source_id} · ${dateTime(fb.submitted_at)}`} actions={<StatusBadge status={fb.status} />}>
                <p className="small" style={{ borderLeft: '3px solid var(--line-strong)', paddingLeft: 10 }}>“{fb.text}”</p>
                <p style={{ marginTop: 10 }}><b>Reason:</b> {fb.decision_reason || 'Not yet validated.'}</p>
                {fb.status === 'ROLLED_BACK' && <div style={{ marginTop: 10 }}><Banner tone="danger">Validation approved this feedback, but the regression engine detected a performance drop and the update was <b>rolled back automatically</b>. The previous memory and policy were restored.</Banner></div>}
              </Card>
              <Card actions={null} flush>
                <Tabs value={tab} onChange={setTab} tabs={[['pipeline', 'Pipeline'], ['trust', 'Trust and confirmations'], ['regression', 'Regression'], ['audit', 'Audit trail']]} />
                <div className="card-body">
                  {tab === 'pipeline' && (det.validation_stages.length === 0 ? <div className="empty">No validation run recorded.</div> : det.validation_stages.map((s) => {
                    const [I, col] = ICON[s.status] || ICON.skipped
                    return <div key={s.id} className="stage"><I size={18} color={col} /><span className="name">{s.stage}</span><span className="num muted">{s.score != null ? num(s.score) : ''}</span><span className="msg">{s.message}</span></div>
                  }))}
                  {tab === 'trust' && (!t ? <div className="empty">No trust score (feedback was not validated).</div> : (
                    <div className="stack">
                      <div><div className="row between"><b>Trust score</b><b className="num">{num(t.score, 3)} <span className="muted">/ threshold {t.threshold}</span></b></div><Bar value={t.score} mark={t.threshold} tone={t.passed ? 'green' : 'amber'} /></div>
                      {COMPONENTS.map(([k, name, w]) => <div key={k}><div className="row between small"><span>{name} <span className="muted">× {c?.[w]}</span></span><span className="num">{num(t[k])} → {num(t[k] * (c?.[w] ?? 0), 3)}</span></div><Bar value={t[k]} /></div>)}
                      <KV items={[['Independent sources', `${t.independent_sources} of ${t.required_sources} required`], ['Authorised source', t.authorized ? <Badge tone="green">Yes — may approve alone</Badge> : <Badge>No</Badge>],
                        ['LLM confidence', <span>Recorded as {det.analysis?.llm_confidence ?? 'n/a'}, <b>weight 0</b> — never used as evidence</span>]]} />
                    </div>))}
                  {tab === 'regression' && (!reg ? <div className="empty">No regression run: the update was not applied.</div> : (
                    <div className="stack">
                      <BeforeAfterBars before={reg.success_before} after={reg.success_after} />
                      <KV items={[['Tasks in suite', reg.tasks_total], ['Success-rate drop', `${(reg.drop * 100).toFixed(1)} pp (limit ${(reg.max_drop * 100).toFixed(0)} pp)`], ['Safety-critical regressions', reg.safety_regressions],
                        ['Regressed tasks', reg.regressed_tasks.length ? reg.regressed_tasks.join(', ') : 'none'], ['Fixed tasks', reg.fixed_tasks.length ? reg.fixed_tasks.join(', ') : 'none'],
                        ['Outcome', reg.rolled_back ? <Badge tone="red">Rolled back automatically</Badge> : reg.regression_detected ? <Badge tone="amber">Regression detected (rollback disabled)</Badge> : <Badge tone="green">No regression</Badge>]]} />
                      <p className="muted small">Task suite is synthetic (simulated telemetry through the frozen edge model) and evaluates the agent layer only.</p>
                    </div>))}
                  {tab === 'audit' && <div className="timeline">{det.timeline.map((e, i) => <div key={i}><i className="pt" /><div><b>{e.action}</b><small>{dateTime(e.ts)}</small><div className="small">{e.message}</div></div></div>)}</div>}
                </div>
              </Card>
            </>
          )}
        </div>
      </div>
      <Card title="System audit log" sub="Hash-chained: each entry commits to the previous one" actions={audit && <Badge tone={audit.chain.ok ? 'green' : 'red'}>{audit.chain.ok ? `Chain verified · ${audit.chain.entries} entries` : 'Chain broken'}</Badge>} flush>
        <Table maxHeight={300} rows={(audit?.items || []).map((a) => ({ ...a }))} columns={[
          { key: 'ts', title: 'Time', render: (a) => <span className="muted num">{dateTime(a.ts)}</span> }, { key: 'actor', title: 'Actor' }, { key: 'action', title: 'Event', render: (a) => <Badge tone="blue">{a.action}</Badge> },
          { key: 'message', title: 'Detail', render: (a) => <span className="small">{a.message}</span> }]} />
      </Card>
    </div>
  )
}
