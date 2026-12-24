import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import DemoRunner from '../components/DemoRunner'
import { Badge, Banner, Card, Dot, ErrorNote, Loading, PageHead, SimBadge, Stat, Table } from '../components/ui'
import { dateTime, hash8, label, pct, short } from '../components/format'

export default function Overview() {
  const { data: st, error, reload } = useApi(api.status, [], { poll: 4000 })
  if (!st) return <div className="page"><PageHead title="Overview" />{error ? <ErrorNote error={error} /> : <Loading />}</div>
  const o = st.health.ollama, c = st.counts
  const degraded = !st.integrity_ok || !o.available
  const rows = [
    ['API and database', true, `SQLAlchemy · ${st.health.database_url_kind}`],
    ['Feedback analysis', o.available, o.is_real ? (o.available ? `Ollama · ${o.model}${o.model_present ? '' : ' (model not pulled)'}` : `Ollama unreachable — feedback stays pending`) : 'Offline demo analyzer (keyword rules, not an LLM)'],
    ['Semantic search', true, `${st.health.embedding.name} · ${st.health.vector_index.toUpperCase()}`],
    ['Foundation model (frozen)', true, `${st.health.foundation.model} · ${st.health.foundation.backend}`],
    ['Frozen model integrity (SHA-256)', st.integrity_ok, st.integrity_ok ? 'Edge model and foundation artifact match their registered hashes' : 'Hash mismatch detected'],
    ['Telemetry source', true, st.health.simulation?.running ? `Simulation running · ${label(st.health.simulation.scenario)}` : 'Simulation stopped (synthetic data only)'],
  ]
  return (
    <div className="page">
      <PageHead title="Overview" actions={<SimBadge />}>Edge inference, agent decisions and the safe feedback loop at a glance. All figures come from the live backend.</PageHead>
      {o.is_real && !o.available && <Banner tone="warn"><b>Ollama is not reachable.</b> Feedback is still accepted and stored, but analysis is marked pending until the server is back. Start Ollama and pull <code>{o.model}</code>, then retry from Feedback intelligence. Everything else keeps working.</Banner>}
      {o.is_real === false && <Banner tone="info">An <b>offline demo analyzer</b> (keyword rules, not an LLM) is active. Set <code>FEEDBACK_BACKEND=ollama</code> to use real Ollama analysis.</Banner>}
      <div className="grid g4">
        <Stat label="System health" value={degraded ? 'Degraded' : 'Healthy'} tone={degraded ? 'amber' : 'green'} hint={degraded ? 'See component health below' : 'All components responding'} />
        <Stat label="Edge inference" value={st.latest_edge ? label(st.latest_edge.label) : 'No data'} tone={st.latest_edge?.label === 'anomaly' ? 'red' : undefined} hint={st.latest_edge ? `${pct(st.latest_edge.confidence)} confidence · simulated` : 'Start the simulation'} />
        <Stat label="Operating condition" value={label(st.current_condition)} hint="Inferred from telemetry" />
        <Stat label="Active agent policy" value={`v${st.policy.version}`} hint={`${st.policy.rules} validated rule${st.policy.rules === 1 ? '' : 's'}`} />
      </div>
      <div className="grid g4">
        <Stat label="Feedback received" value={c.feedback_total} />
        <Stat label="Approved" value={c.approved} tone="green" hint="Applied to memory and policy" />
        <Stat label="Rejected" value={c.rejected} tone={c.rejected ? 'red' : undefined} hint={c.rolled_back ? `${c.rolled_back} rolled back by regression` : 'Failed validation'} />
        <Stat label="Pending" value={c.pending} tone={c.pending ? 'amber' : undefined} hint="Awaiting analysis or confirmations" />
      </div>
      <div className="grid g4">
        <Stat label="Active semantic classes" value={c.active_classes} hint={`${c.pending_classes} proposal${c.pending_classes === 1 ? '' : 's'} pending`} />
        <Stat label="Memory updates" value={c.memory_updates} hint="Active validated observations" />
        <Stat label="Sensor windows stored" value={c.sensor_events} hint="Simulated telemetry" />
        <Stat label="Agent decisions" value={c.decisions} />
      </div>
      <DemoRunner onDone={reload} />
      <div className="grid g-main">
        <Card title="Component health" flush>
          <table className="t"><tbody>
            {rows.map(([n, ok, d]) => <tr key={n}><td style={{ width: 28 }}><Dot tone={ok ? 'green' : 'red'} /></td><td><b>{n}</b></td><td className="muted">{d}</td></tr>)}
          </tbody></table>
        </Card>
        <Card title="Recent system activity" sub="Tamper-evident audit log" flush>
          <Table maxHeight={330} empty="No activity yet." columns={[
            { key: 'ts', title: 'Time', render: (r) => <span className="muted num">{dateTime(r.ts)}</span> },
            { key: 'action', title: 'Event', render: (r) => <Badge tone="blue">{r.action}</Badge> },
            { key: 'message', title: 'Detail', render: (r) => <span className="small">{short(r.message, 96)}</span> }]}
            rows={st.recent_activity.map((r, i) => ({ ...r, id: i }))} />
        </Card>
      </div>
      <Card title="Model status" sub="Frozen artifacts are never modified by feedback; hashes are verified on every status refresh." flush>
        <Table columns={[
          { key: 'name', title: 'Artifact', render: (m) => <b>{m.name}</b> }, { key: 'role', title: 'Role', render: (m) => label(m.role) },
          { key: 'sha', title: 'SHA-256', render: (m) => <code>{hash8(m.actual_sha256)}</code> },
          { key: 'frozen', title: 'State', render: (m) => <Badge tone="blue">{m.frozen ? 'Frozen' : 'Mutable'}</Badge> },
          { key: 'ok', title: 'Integrity', render: (m) => <Badge tone={m.ok ? 'green' : 'red'}>{m.ok ? 'Verified' : 'Mismatch'}</Badge> }]}
          rows={st.models.map((m) => ({ ...m, id: m.name }))} />
      </Card>
    </div>
  )
}
