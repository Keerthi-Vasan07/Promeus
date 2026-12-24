import { useMemo, useState } from 'react'
import { Bot, Play } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useLive } from '../hooks/useLive'
import { Badge, Banner, Bar, Btn, Card, ErrorNote, Field, JsonView, KV, Loading, PageHead, Stat, Table } from '../components/ui'
import { label, ms, num, time } from '../components/format'

const TONE = { flag_fault: 'red', escalate_to_operator: 'red', observe_before_fault_classification: 'blue', continue_monitoring: 'green' }
export const ActionBadge = ({ a }) => <Badge tone={TONE[a] || 'neutral'}>{label(a)}</Badge>

export default function AgentCenter() {
  const live = useLive()
  const { data: ag, error } = useApi(api.agent.status, [], { poll: 5000 })
  const { data: hist, reload } = useApi(() => api.agent.history(40), [], { poll: live.connected ? 0 : 5000 })
  const { data: mem } = useApi(api.memory.get, [], { poll: 8000 })
  const [sel, setSel] = useState(null), [manual, setManual] = useState(null)
  const [phase, setPhase] = useState('startup'), [fault, setFault] = useState('none'), [busy, setBusy] = useState(false), [err, setErr] = useState(null)

  const items = hist?.items || []
  const lookup = useMemo(() => Object.fromEntries((mem?.validated_observations || []).map((m) => [m.id, m])), [mem])
  const raw = manual || (sel != null ? items.find((d) => d.id === sel) : null) || live.latest?.decision || items[0]
  const d = raw && {
    ...raw, memories: raw.retrieved_memories || (raw.retrieved_memory_ids || []).map((id) => lookup[id] || { id, content: `memory #${id}` }),
    rules: raw.applied_rule_ids || [], condition: raw.operating_condition, edge: raw.edge_label, policy: raw.policy_version ?? raw.policy_version_id,
  }
  const decide = async () => {
    setBusy(true); setErr(null)
    try { const r = await api.agent.decide({ phase, fault: fault === 'none' ? null : fault }); setManual(r.decision); setSel(null); reload() } catch (e) { setErr(e.message) } finally { setBusy(false) }
  }
  if (!ag) return <div className="page"><PageHead title="AI agent center" />{error ? <ErrorNote error={error} /> : <Loading />}</div>
  const byAction = Object.entries(ag.decisions_by_action || {}), total = ag.decisions_total || 1

  return (
    <div className="page">
      <PageHead title="AI agent center">The agent interprets edge predictions, retrieves validated memory, applies the versioned policy through a frozen foundation model, runs tools and explains each decision.</PageHead>
      <div className="grid g4">
        <Stat label="Agent status" value="Active" tone="green" hint={`${ag.decisions_total} decisions recorded`} />
        <Stat label="Foundation model" value="Frozen" hint={`${ag.foundation.model}`} />
        <Stat label="Active policy" value={`v${ag.policy_version}`} hint={`${ag.policy.rules.length} validated rules`} />
        <Stat label="Mean decision latency" value={ms(ag.avg_latency_ms)} hint="Host CPU, includes tool execution" />
      </div>
      <Banner tone="info">{ag.foundation.note} The foundation model is a configurable adapter, separate from the Ollama model that analyses feedback.</Banner>
      <ErrorNote error={err} />
      <div className="grid g-main">
        <Card title="Latest decision" sub={d ? `${label(d.condition)} · edge says ${label(d.edge)} · policy v${d.policy ?? '?'}` : ''} actions={d && <ActionBadge a={d.action} />}>
          {!d ? <div className="empty">No decisions yet.</div> : (
            <div className="stack">
              <div><h3>Why</h3><p style={{ marginTop: 4 }}>{d.explanation}</p>{d.llm_explanation && <p className="muted small" style={{ marginTop: 6 }}>LLM narration: {d.llm_explanation}</p>}</div>
              <div className="grid g2">
                <div className="stack"><h3>Selected tools</h3><div className="chips">{(d.tools || []).map((t) => <Badge key={t} tone="blue">{t}</Badge>)}</div><h3>Applied policy rules</h3>
                  <div className="chips">{d.rules.length ? d.rules.map((r) => <Badge key={r} tone="green">{r}</Badge>) : <span className="muted small">None — default behavior</span>}</div></div>
                <div className="stack"><h3>Retrieved memory</h3>
                  {d.memories.length ? d.memories.map((m) => <div key={m.id} className="small"><Badge>#{m.id}</Badge> {m.content}</div>) : <span className="muted small">No validated memory matched this context.</span>}</div>
              </div>
              <details><summary className="small muted" style={{ cursor: 'pointer' }}>Tool results</summary><JsonView data={d.tool_results} max={240} /></details>
              <KV items={[['Severity', d.severity], ['Latency', ms(d.latency_ms)], ['Foundation backend', d.foundation_backend]]} />
            </div>
          )}
        </Card>
        <div className="stack">
          <Card title="Request a decision" sub="Generates a simulated window and asks the agent">
            <div className="stack">
              <Field label="Operating phase"><select value={phase} onChange={(e) => setPhase(e.target.value)}>{['startup', 'steady', 'high_load', 'shutdown'].map((p) => <option key={p} value={p}>{label(p)}</option>)}</select></Field>
              <Field label="Injected fault"><select value={fault} onChange={(e) => setFault(e.target.value)}>{['none', 'bearing', 'imbalance', 'looseness', 'overheating'].map((p) => <option key={p} value={p}>{label(p)}</option>)}</select></Field>
              <Btn kind="primary" icon={Play} busy={busy} onClick={decide}>Ask the agent</Btn>
            </div>
          </Card>
          <Card title="Decisions by action">
            <div className="stack">{byAction.length === 0 ? <span className="muted small">No decisions yet.</span> : byAction.map(([a, n]) => (
              <div key={a}><div className="row between small"><span>{label(a)}</span><b className="num">{n}</b></div><Bar value={n / total} tone={TONE[a] === 'red' ? 'red' : TONE[a] === 'green' ? 'green' : ''} /></div>))}</div>
          </Card>
        </div>
      </div>
      <Card title="Decision history" sub="Select a row to inspect it" flush actions={<Bot size={16} className="faint" />}>
        <Table maxHeight={420} selected={sel} onRowClick={(r) => { setSel(r.id); setManual(null) }} columns={[
          { key: 'ts', title: 'Time', render: (r) => <span className="muted num">{time(r.ts)}</span> }, { key: 'c', title: 'Condition', render: (r) => label(r.operating_condition) },
          { key: 'e', title: 'Edge', render: (r) => <Badge tone={r.edge_label === 'anomaly' ? 'red' : 'green'}>{label(r.edge_label)}</Badge> }, { key: 'a', title: 'Agent action', render: (r) => <ActionBadge a={r.action} /> },
          { key: 'r', title: 'Rules', render: (r) => (r.applied_rule_ids?.length ? r.applied_rule_ids.join(', ') : '–') }, { key: 'v', title: 'Policy', right: true, render: (r) => `v${r.policy_version_id ?? '?'}` },
          { key: 'l', title: 'Latency', right: true, render: (r) => ms(r.latency_ms) }]} rows={items} />
      </Card>
    </div>
  )
}
