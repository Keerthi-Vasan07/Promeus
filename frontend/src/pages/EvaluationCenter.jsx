import { useEffect, useState } from 'react'
import { Cpu, FlaskConical, ShieldCheck } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useToast } from '../hooks/useToast'
import { CONFIG_SHORT, ComparisonBars, TrajectoryChart } from '../charts/charts'
import { Badge, Banner, Btn, Card, DemoBadge, ErrorNote, KV, Loading, PageHead, Stat, Table } from '../components/ui'
import { dateTime, hash8, label, ms, pct } from '../components/format'

const CONFIGS = ['A_baseline', 'B_unrestricted', 'C_validated', 'D_validated_rollback']
const P = (v) => pct(v, 1)
const DEFS = [
  ['Outcome', null],
  ['task_success_rate', 'Task success rate', P], ['safety_task_success_rate', 'Safety-critical task success', P], ['transient_task_success_rate', 'Startup/shutdown transient tasks', P], ['normal_task_success_rate', 'Normal-operation tasks', P],
  ['Feedback handling', null],
  ['feedback_acceptance_accuracy', 'Feedback acceptance accuracy', P], ['incorrect_feedback_rejection_rate', 'Incorrect feedback rejected (incl. rollback)', P], ['incorrect_feedback_blocked_by_validation_only', 'Incorrect feedback blocked by validation alone', P],
  ['semantic_class_matching_accuracy', 'Semantic class matching accuracy', P], ['duplicate_detection_rate', 'Duplicate detection rate', P],
  ['Adaptation and safety', null],
  ['regression_rate', 'Regression rate (applied updates)', P], ['rollback_count', 'Rollbacks', (v) => v], ['memory_updates_created', 'Memory updates created', (v) => v], ['memory_updates_active', 'Memory updates active at end', (v) => v],
  ['foundation_model_integrity', 'Foundation-model integrity (SHA-256)', (v) => (v === 1 ? 'verified' : 'FAILED')],
  ['Latency (host CPU)', null],
  ['agent_latency_ms_mean', 'Agent response latency', (v) => ms(v, 3)], ['edge_latency_ms_mean', 'Edge inference latency (host)', (v) => ms(v, 3)], ['ollama_latency_ms_mean', 'Ollama processing latency', (v) => ms(v, 1)],
]

export default function EvaluationCenter() {
  const toast = useToast()
  const { data: list, reload: reloadList } = useApi(api.evaluation.experiments, [])
  const { data: met, reload: reloadMet } = useApi(api.evaluation.metrics, [], { poll: 15000 })
  const { data: regs, reload: reloadRegs } = useApi(() => api.evaluation.regressions(15), [], { poll: 15000 })
  const { data: llm } = useApi(api.feedback.llmStatus, [])
  const [sel, setSel] = useState(null), [busy, setBusy] = useState(null), [err, setErr] = useState(null)
  const items = list?.items || []
  useEffect(() => { if (sel == null && items.length) setSel(items[0].id) }, [items, sel])
  const { data: exp, reload: reloadExp } = useApi(() => api.evaluation.experiment(sel), [sel], { enabled: sel != null })

  const run = async (mode) => {
    setBusy(mode); setErr(null)
    try { const r = await api.evaluation.run({ llm_mode: mode, name: `Dashboard run ${new Date().toLocaleTimeString()}` }); toast('Experiment completed'); await reloadList(); setSel(r.experiment.id); reloadMet() }
    catch (e) { setErr(e.message) } finally { setBusy(null) }
  }
  const M = exp?.metrics, S = exp?.experiment?.summary, live = met?.live
  const val = (c, k) => M?.[c]?.[k]?.value
  const rows = M ? CONFIGS.map((c) => ({ config: c, task_success_rate: val(c, 'task_success_rate'), safety_task_success_rate: val(c, 'safety_task_success_rate') })) : []

  return (
    <div className="page">
      <PageHead title="Evaluation center" actions={<>
        <Btn kind="primary" icon={FlaskConical} busy={busy === 'scripted'} disabled={!!busy} onClick={() => run('scripted')}>Run experiment</Btn>
        <Btn icon={Cpu} busy={busy === 'live'} disabled={!!busy || !(llm?.is_real && llm?.available)} title={llm?.is_real && llm?.available ? '' : 'Requires a reachable Ollama server'} onClick={() => run('live')}>Run with live Ollama</Btn></>}>
        Four configurations are run on identical synthetic scenarios, each in an isolated database: baseline, unrestricted adaptation (control only), validated adaptation, and validated adaptation with automatic rollback.
      </PageHead>
      <ErrorNote error={err} />
      {busy && <Banner tone="info">Running four configurations in isolated databases… this takes a few seconds.</Banner>}
      <Banner tone="warn"><b>Synthetic data.</b> Scenarios, telemetry and (by default) LLM analyses are scripted test data created for demonstration. The numbers below are computed from real runs of this system on that data; they are not field performance. Values that were not measured are shown as “not measured”.</Banner>
      {!exp ? (sel == null ? <Card><div className="empty">No experiment has been run yet. Click “Run experiment”.</div></Card> : <Loading />) : (
        <>
          <Card title={exp.experiment.name} sub={`${dateTime(exp.experiment.started_at)} · seed ${exp.experiment.seed} · ${S?.duration_s}s`} actions={<><DemoBadge>{exp.experiment.dataset_label}</DemoBadge>
            <select value={sel} onChange={(e) => setSel(Number(e.target.value))} style={{ width: 'auto' }} aria-label="Experiment">{items.map((i) => <option key={i.id} value={i.id}>#{i.id} {i.name}</option>)}</select></>}>
            <p className="muted small">{exp.experiment.notes}</p>
          </Card>
          <div className="grid g4">
            {CONFIGS.map((c) => <Stat key={c} label={CONFIG_SHORT[c]} value={P(val(c, 'task_success_rate'))} tone={c === 'D_validated_rollback' ? 'blue' : c === 'B_unrestricted' ? 'red' : undefined} hint={`safety tasks ${P(val(c, 'safety_task_success_rate'))}`} />)}
          </div>
          <div className="grid g2">
            <Card title="Task success by configuration" sub="Final policy evaluated on the full synthetic task pool"><ComparisonBars rows={rows} metric="task_success_rate" /></Card>
            <Card title="Safety-critical task success" sub="Real faults must never be silently ignored"><ComparisonBars rows={rows} metric="safety_task_success_rate" /></Card>
          </div>
          <Card title="Success rate after each feedback" sub="Pool success after every scenario in the sequence (S11 is the plausible-but-wrong consensus)">{S?.trajectories && <TrajectoryChart trajectories={S.trajectories} />}</Card>
          <Card title="Experiment comparison" flush>
            <div className="scroll-x"><table className="t">
              <thead><tr><th>Metric</th>{CONFIGS.map((c) => <th key={c} className="r">{CONFIG_SHORT[c]}</th>)}</tr></thead>
              <tbody>{DEFS.map((d) => d[1] === null
                ? <tr key={d[0]}><td colSpan={5} style={{ background: 'var(--surface-2)', fontWeight: 600, color: 'var(--ink-2)' }}>{d[0]}</td></tr>
                : <tr key={d[0]}><td>{d[1]}</td>{CONFIGS.map((c) => {
                  const m = M?.[c]?.[d[0]]
                  return <td key={c} className="r">{m == null || m.value == null ? <span className="faint" title={m?.note || 'not applicable'}>{d[0] === 'ollama_latency_ms_mean' ? 'not measured' : 'n/a'}</span> : d[2](m.value)}</td>
                })}</tr>)}</tbody>
            </table></div>
          </Card>
          <Card title="Scenario outcomes" sub="Validation decision per scenario versus the labelled expectation. Green = as expected." flush>
            <div className="scroll-x"><table className="t">
              <thead><tr><th>Scenario</th><th>Source</th><th>Expected</th>{CONFIGS.slice(1).map((c) => <th key={c}>{CONFIG_SHORT[c].split(' · ')[0]}</th>)}</tr></thead>
              <tbody>{(S?.scenarios || []).map((s) => <tr key={s.key}>
                <td><b>{s.key}</b> <span className="muted">{s.title}</span></td><td>{s.source}</td><td><Badge>{s.expected}</Badge></td>
                {CONFIGS.slice(1).map((c) => { const o = S.outcomes[c]?.[s.key]; return <td key={c}>{o ? <Badge tone={o.decision === s.expected ? 'green' : 'red'}>{o.decision}{o.rolled_back ? ' → rolled back' : ''}</Badge> : '–'}</td> })}
              </tr>)}</tbody>
            </table></div>
          </Card>
        </>
      )}
      <div className="grid g2">
        <Card title="Model integrity verification" actions={<Btn size="sm" icon={ShieldCheck} onClick={() => { reloadMet(); reloadExp?.() }}>Verify now</Btn>}>
          {!met ? <Loading /> : (
            <div className="stack">
              <div className="row"><Badge tone={met.integrity.ok ? 'green' : 'red'}>{met.integrity.ok ? 'All frozen artifacts verified' : 'Integrity failure'}</Badge>
                {S?.integrity && <Badge tone={S.integrity.ok ? 'green' : 'red'}>{S.integrity.ok ? 'Unchanged during experiment' : 'Changed during experiment'}</Badge>}</div>
              {met.integrity.models.map((m) => <KV key={m.name} items={[['Artifact', <b>{m.name}</b>], ['Registered SHA-256', <code>{hash8(m.expected_sha256)}</code>], ['Current SHA-256', <code>{hash8(m.actual_sha256)}</code>], ['Size', `${m.size_bytes} bytes`]]} />)}
              {S?.integrity?.before && <p className="muted small">Before/after experiment hashes: foundation <code>{hash8(S.integrity.before.foundation_reasoner)}</code> → <code>{hash8(S.integrity.after.foundation_reasoner)}</code></p>}
            </div>)}
        </Card>
        <Card title="Live system measurements" sub="Measured on this machine from real runs">
          {!live ? <Loading /> : <KV items={[['Agent decisions measured', live.agent_decisions], ['Agent latency (mean)', ms(live.agent_latency_ms_mean, 3)], ['Edge latency (mean, host CPU)', ms(live.edge_latency_ms_mean, 3)],
            ['Ollama latency (mean)', live.ollama_calls ? `${ms(live.ollama_latency_ms_mean, 0)} over ${live.ollama_calls} calls` : <span className="muted">not measured — {live.ollama_latency_note}</span>], ['Regression runs', live.regression_runs], ['Rollbacks', live.rollbacks],
            ['Embedded targets', <span className="muted">15 ms / 20 mW / 100 KB / 50 KB are design targets; no MCU measurement exists</span>]]} />}
        </Card>
      </div>
      <Card title="Regression and rollback results (live system)" sub="Every approved update is tested against a stratified task suite" flush actions={<Btn size="sm" onClick={reloadRegs}>Refresh</Btn>}>
        <Table maxHeight={320} empty="No updates have been applied yet." rows={regs?.items || []} columns={[
          { key: 'id', title: 'Run', render: (r) => `#${r.id}` }, { key: 'fb', title: 'Feedback', render: (r) => (r.feedback_id ? `FB_${String(r.feedback_id).padStart(3, '0')}` : '–') },
          { key: 'ba', title: 'Success before → after', render: (r) => `${P(r.success_before)} → ${P(r.success_after)}` }, { key: 'd', title: 'Drop', right: true, render: (r) => `${(r.drop * 100).toFixed(1)} pp` },
          { key: 'rg', title: 'Regressed / fixed', right: true, render: (r) => `${r.regressed_tasks.length} / ${r.fixed_tasks.length}` }, { key: 'sf', title: 'Safety regressions', right: true, render: (r) => r.safety_regressions },
          { key: 'o', title: 'Outcome', render: (r) => <Badge tone={r.rolled_back ? 'red' : r.regression_detected ? 'amber' : 'green'}>{r.rolled_back ? 'Rolled back' : r.regression_detected ? 'Regression' : 'Passed'}</Badge> }]} />
      </Card>
    </div>
  )
}
