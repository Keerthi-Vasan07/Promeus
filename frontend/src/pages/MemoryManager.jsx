import { useState } from 'react'
import { Layers, RotateCcw, Save } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useToast } from '../hooks/useToast'
import { Badge, Banner, Btn, Card, ConfirmBtn, ErrorNote, Field, JsonView, KV, Loading, PageHead, Stat, StatusBadge, Table, Tabs } from '../components/ui'
import { dateTime, label, short, time } from '../components/format'

const CONDITIONS = ['motor_startup', 'motor_shutdown', 'steady_state', 'high_load']
const OBSERVATIONS = ['temporary_high_vibration', 'sustained_high_vibration', 'high_vibration_spikes', 'elevated_temperature']
const BEHAVIORS = ['observe_before_fault_classification', 'continue_monitoring', 'flag_fault', 'escalate_to_operator']

export default function MemoryManager() {
  const toast = useToast()
  const { data: mem, error, reload } = useApi(api.memory.get, [], { poll: 8000 })
  const { data: ver, reload: reloadVer } = useApi(api.memory.versions, [], { poll: 8000 })
  const { data: sources } = useApi(api.feedback.sources, [])
  const [tab, setTab] = useState('validated'), [busy, setBusy] = useState(null), [err, setErr] = useState(null), [result, setResult] = useState(null)
  const [form, setForm] = useState({ condition: 'motor_startup', observation: 'temporary_high_vibration', recommended_behavior: 'observe_before_fault_classification', reason: '', source_id: 'maintenance_engineer', class_code: '' })
  if (!mem) return <div className="page"><PageHead title="Adaptive memory manager" />{error ? <ErrorNote error={error} /> : <Loading />}</div>
  const pol = mem.policy, versions = ver?.items || []
  const refresh = () => { reload(); reloadVer() }
  const act = async (name, fn, msg) => { setBusy(name); setErr(null); try { const r = await fn(); if (msg) toast(typeof msg === 'function' ? msg(r) : msg); refresh(); return r } catch (e) { setErr(e.message) } finally { setBusy(null) } }

  return (
    <div className="page">
      <PageHead title="Adaptive memory manager">Adaptation changes only memory, agent instructions, tool preferences, workflow steps and validated semantic knowledge. Every change is a new immutable policy version that can be rolled back. Model weights are never touched.</PageHead>
      <ErrorNote error={err} />
      <div className="grid g4">
        <Stat label="Active policy version" value={`v${pol.version}`} hint={`${pol.policy.rules.length} validated rule${pol.policy.rules.length === 1 ? '' : 's'}`} />
        <Stat label="Validated observations" value={mem.counts.validated_active} hint={`${mem.counts.validated_total} created in total`} />
        <Stat label="Short-term entries" value={mem.short_term.length} hint="Recent decisions, auto-expiring" />
        <Stat label="Semantic classes" value={mem.semantic_knowledge.length} hint="Active validated knowledge" />
      </div>
      <Card flush>
        <Tabs value={tab} onChange={setTab} tabs={[['validated', 'Validated observations'], ['policy', 'Active policy'], ['versions', 'Versions and rollback'], ['short', 'Short-term'], ['long', 'Long-term'], ['semantic', 'Semantic knowledge'], ['feedback', 'Feedback history']]} />
        <div className="card-body flush">
          {tab === 'validated' && <Table maxHeight={440} empty="No validated observations yet. Approved feedback appears here." rows={mem.validated_observations} columns={[
            { key: 'id', title: '#', render: (m) => <b>#{m.id}</b> }, { key: 'st', title: 'Status', render: (m) => <StatusBadge status={m.status} /> },
            { key: 'c', title: 'Knowledge', render: (m) => <div><b>{label(m.condition)}</b> · {label(m.observation)} → {label(m.behavior)}<div className="muted small">{short(m.content, 170)}</div></div> },
            { key: 'f', title: 'Feedback', render: (m) => (m.feedback_id ? `FB_${String(m.feedback_id).padStart(3, '0')}` : '–') }, { key: 'v', title: 'Policy', right: true, render: (m) => (m.policy_version_id ? `v${m.policy_version_id}` : '–') },
            { key: 's', title: 'Support', right: true, render: (m) => m.support_count }, { key: 't', title: 'Created', render: (m) => <span className="muted">{dateTime(m.created_at)}</span> }]} />}
          {tab === 'policy' && (
            <div className="card-body stack">
              <div className="grid g2">
                <div className="stack"><h3>Agent instructions</h3><ul className="small" style={{ margin: 0, paddingLeft: 18 }}>{[...pol.policy.instructions, ...Object.values(pol.policy.rule_instructions || {})].map((t) => <li key={t}>{t}</li>)}</ul></div>
                <div className="stack"><h3>Tool-selection preferences</h3><JsonView data={pol.policy.tool_preferences} max={170} /></div>
              </div>
              <h3>Rules</h3>
              <Table empty="No feedback-derived rules: the agent follows the baseline policy." rows={pol.policy.rules.map((r) => ({ ...r, id: r.rule_id }))} columns={[
                { key: 'rule_id', title: 'Rule', render: (r) => <b>{r.rule_id}</b> }, { key: 'condition', title: 'Condition', render: (r) => label(r.condition) }, { key: 'observation', title: 'Observation', render: (r) => label(r.observation) },
                { key: 'behavior', title: 'Behavior', render: (r) => <Badge tone="blue">{label(r.behavior)}</Badge> }, { key: 'memory_id', title: 'Memory', render: (r) => `#${r.memory_id}` }]} />
              <h3>Workflow steps</h3><JsonView data={pol.policy.workflow} max={180} />
            </div>)}
          {tab === 'versions' && <Table maxHeight={460} rows={versions} empty="No versions." columns={[
            { key: 'v', title: 'Version', render: (v) => <b>v{v.version}</b> }, { key: 'st', title: 'Status', render: (v) => <StatusBadge status={v.status} /> },
            { key: 'sum', title: 'Change', render: (v) => <div>{v.change_summary}<div className="muted small">{short(v.rollback_reason || v.reason, 140)}</div></div> },
            { key: 'by', title: 'By', render: (v) => v.created_by }, { key: 'at', title: 'Created', render: (v) => <span className="muted">{dateTime(v.created_at)}</span> },
            { key: 'a', title: '', render: (v) => (v.status === 'active' && v.parent_id ? <ConfirmBtn icon={RotateCcw} busy={busy === 'rb'} onConfirm={() => act('rb', () => api.memory.rollback({ version_id: v.id, actor: 'maintenance_engineer', reason: 'manual rollback from dashboard' }), `Rolled back v${v.version}`)}>Roll back</ConfirmBtn> : null) }]} />}
          {tab === 'short' && <Table maxHeight={420} empty="No short-term memory." rows={mem.short_term} columns={[{ key: 't', title: 'Time', render: (m) => <span className="muted num">{time(m.created_at)}</span> }, { key: 'c', title: 'Condition', render: (m) => label(m.condition) }, { key: 'x', title: 'Entry', render: (m) => m.content }]} />}
          {tab === 'long' && <Table maxHeight={420} empty="No long-term memory yet. Consolidate short-term decisions below." rows={mem.long_term} columns={[{ key: 't', title: 'Created', render: (m) => <span className="muted">{dateTime(m.created_at)}</span> }, { key: 'c', title: 'Condition', render: (m) => label(m.condition) }, { key: 'x', title: 'Entry', render: (m) => m.content }]} />}
          {tab === 'semantic' && <Table maxHeight={420} rows={mem.semantic_knowledge} columns={[{ key: 'code', title: 'Code', render: (c) => <b>{c.code}</b> }, { key: 'name', title: 'Class' }, { key: 'description', title: 'Description' }, { key: 'version', title: 'Version', right: true, render: (c) => `v${c.version}` }]} />}
          {tab === 'feedback' && <Table maxHeight={420} empty="No feedback yet." rows={mem.feedback_history} columns={[{ key: 'id', title: 'ID', render: (f) => `FB_${String(f.id).padStart(3, '0')}` }, { key: 'text', title: 'Feedback', render: (f) => short(f.text, 100) }, { key: 'source_id', title: 'Source' }, { key: 'status', title: 'Status', render: (f) => <StatusBadge status={f.status} /> }]} />}
        </div>
      </Card>
      <div className="grid g2">
        <Card title="Manual structured update" sub="Uses the same validation pipeline as natural-language feedback; there is no back door.">
          <div className="stack">
            <div className="grid g2">
              <Field label="Condition"><select value={form.condition} onChange={(e) => setForm({ ...form, condition: e.target.value })}>{CONDITIONS.map((c) => <option key={c} value={c}>{label(c)}</option>)}</select></Field>
              <Field label="Observation"><select value={form.observation} onChange={(e) => setForm({ ...form, observation: e.target.value })}>{OBSERVATIONS.map((c) => <option key={c} value={c}>{label(c)}</option>)}</select></Field>
              <Field label="Recommended behavior"><select value={form.recommended_behavior} onChange={(e) => setForm({ ...form, recommended_behavior: e.target.value })}>{BEHAVIORS.map((c) => <option key={c} value={c}>{label(c)}</option>)}</select></Field>
              <Field label="Source"><select value={form.source_id} onChange={(e) => setForm({ ...form, source_id: e.target.value })}>{(sources?.items || []).map((s) => <option key={s.id} value={s.id}>{s.display_name}</option>)}</select></Field>
            </div>
            <Field label="Reason"><input type="text" value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} placeholder="Why should the agent behave this way?" /></Field>
            <div className="row"><Btn kind="primary" icon={Save} busy={busy === 'upd'} onClick={async () => { const r = await act('upd', () => api.memory.update({ ...form, class_code: form.class_code || null }), (x) => `${x.feedback.public_id}: ${label(x.feedback.status)}`); if (r) setResult(r) }}>Submit update</Btn></div>
            {result && <Banner tone={result.feedback.status === 'MEMORY_UPDATED' ? 'ok' : result.feedback.status === 'PENDING_CONFIRMATION' ? 'warn' : 'danger'}><b>{result.feedback.public_id}: {label(result.feedback.status)}.</b> {result.feedback.decision_reason}</Banner>}
          </div>
        </Card>
        <Card title="Maintenance" sub="Short-term memory expires automatically; consolidation summarises repeated decisions into long-term memory.">
          <div className="stack">
            <Btn icon={Layers} busy={busy === 'cons'} onClick={() => act('cons', () => api.memory.consolidate(), (r) => `Consolidated ${r.short_term_consolidated} entries → ${r.long_term_created} long-term`)}>Consolidate short-term memory</Btn>
            <KV items={[['Policy reason', pol.reason], ['Active policy id', pol.id]]} />
          </div>
        </Card>
      </div>
    </div>
  )
}
