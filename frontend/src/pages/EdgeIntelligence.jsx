import { useMemo, useState } from 'react'
import { Activity, Cpu, Play, SkipForward, Square } from 'lucide-react'
import { api } from '../services/api'
import { useApi } from '../hooks/useApi'
import { useLive } from '../hooks/useLive'
import { useToast } from '../hooks/useToast'
import { ProbabilityChart, WaveformChart } from '../charts/charts'
import { Badge, Banner, Bar, Btn, Card, ErrorNote, Field, JsonView, KV, PageHead, SimBadge, Stat, Table, Tabs } from '../components/ui'
import { label, ms, num, pct, time } from '../components/format'
import { ManualInput, PLCInput } from './AcquisitionModes'

const FEATURE_HELP = { rms: 'g', peak: 'g', dominant_freq_hz: 'Hz', spectral_centroid_hz: 'Hz', temperature_norm: '×100 °C', current_ratio: '× rated' }

export default function EdgeIntelligence() {
  const live = useLive(), toast = useToast()
  const { data: latest } = useApi(api.sensors.latest, [], { poll: live.latest ? 0 : 4000 })
  const { data: hist, reload: reloadHist } = useApi(() => api.sensors.history({ limit: 40 }), [], { poll: live.connected ? 0 : 5000 })
  const { data: sim, reload: reloadSim } = useApi(api.sensors.simStatus, [], { poll: 3000 })
  const [scenario, setScenario] = useState('motor_cycle'), [fault, setFault] = useState('none'), [interval, setIntervalS] = useState(1)
  const [busy, setBusy] = useState(null), [bench, setBench] = useState(null), [error, setError] = useState(null)
  const [mode, setMode] = useState('simulation')

  const cur = live.latest?.event ? live.latest : latest?.event ? { event: latest.event, decision: latest.decision } : null
  const ev = cur?.event, dec = cur?.decision
  const rows = useMemo(() => (live.events.length ? live.events.map((e) => ({ ...e.event, action: e.decision?.action })) : (hist?.items || [])), [live.events, hist])
  const chart = useMemo(() => rows.slice(0, 40).reverse().map((r, n) => ({ n, p: r.anomaly_prob })), [rows])
  const running = sim?.running || live.simulation?.running
  const act = async (name, fn, ok) => {
    setBusy(name); setError(null)
    try { await fn(); if (ok) toast(ok); await Promise.all([reloadSim(), reloadHist()]) } catch (e) { setError(e.message) } finally { setBusy(null) }
  }
  const body = { scenario, fault: fault === 'none' ? null : fault, interval_s: Number(interval) }

  return (
    <div className="page">
      <PageHead title="Edge intelligence" actions={mode === 'simulation' ? <SimBadge /> : <Badge tone={mode === 'plc' ? 'blue' : 'neutral'}>{mode === 'plc' ? 'PLC input' : 'Manual input'}</Badge>}>
        Sensors → preprocessing → feature extraction → INT8 model → prediction. Each input mode follows the existing validated edge inference and agent pipeline.
      </PageHead>
      <Card title="Sensor input mode" sub="Every accepted mode uses the existing validation, frozen INT8 model, and agent workflow."><Tabs value={mode} onChange={setMode} tabs={ [['simulation','Simulation'],['manual','Manual input'],['plc','PLC input']] } /></Card>
      {mode === 'manual' && <ManualInput onDone={async()=>{await reloadHist()}} />}
      {mode === 'plc' && <PLCInput />}
      {mode === 'simulation' && <>
      <Banner tone="info"><b>Simulation, not sensor acquisition.</b> Latency shown is host CPU time. The 15 ms / 20 mW / 100 KB / 50 KB targets are design goals; they are not claimed or measured here.</Banner>
      <ErrorNote error={error} />
      <Card title="Simulation control" sub={sim ? `${sim.ticks} windows generated this session` : ''}
        actions={running ? <Badge tone="green">Running</Badge> : <Badge>Stopped</Badge>}>
        <div className="grid g4" style={{ alignItems: 'end' }}>
          <Field label="Scenario"><select value={scenario} onChange={(e) => setScenario(e.target.value)}>{(sim?.available_scenarios || ['motor_cycle']).map((s) => <option key={s} value={s}>{label(s)}</option>)}</select></Field>
          <Field label="Injected fault"><select value={fault} onChange={(e) => setFault(e.target.value)}>{['none', ...(sim?.available_faults || [])].map((s) => <option key={s} value={s}>{label(s)}</option>)}</select></Field>
          <Field label="Interval (seconds)"><input type="number" min="0.2" max="10" step="0.1" value={interval} onChange={(e) => setIntervalS(e.target.value)} /></Field>
          <div className="actions">
            {running
              ? <Btn icon={Square} busy={busy === 'stop'} onClick={() => act('stop', () => api.sensors.simStop(), 'Simulation stopped')}>Stop</Btn>
              : <Btn kind="primary" icon={Play} busy={busy === 'start'} onClick={() => act('start', () => api.sensors.simStart(body), 'Simulation started')}>Start</Btn>}
            <Btn icon={SkipForward} busy={busy === 'step'} onClick={() => act('step', () => api.sensors.simStep(body))}>Step once</Btn>
          </div>
        </div>
      </Card>
      {!ev ? <Card><div className="empty">No telemetry yet. Start the simulation or step once.</div></Card> : (
        <>
          <div className="grid g4">
            <Stat label="Prediction" value={label(ev.edge_label)} tone={ev.edge_label === 'anomaly' ? 'red' : 'green'} hint={`${pct(ev.edge_confidence, 1)} confidence`} />
            <Stat label="Operating condition" value={label(ev.operating_condition)} hint="Inferred from RPM trend and load" />
            <Stat label="Edge latency" value={ms(ev.edge_latency_ms, 3)} hint="Host CPU, preprocess + features + model" />
            <Stat label="Agent decision" value={label(dec?.action)} hint={dec ? `severity ${dec.severity}` : ''} />
          </div>
          <div className="grid g-main">
            <Card title="Vibration window" sub="128 samples · 1 kHz · simulated accelerometer" actions={<Badge tone={ev.edge_label === 'anomaly' ? 'red' : 'green'}>{label(ev.edge_label)}</Badge>}>
              <WaveformChart samples={ev.samples || []} />
              <div className="grid g4" style={{ marginTop: 14 }}>
                {[['RPM', num(ev.rpm, 0)], ['Trend (rpm/s)', num(ev.rpm_trend, 0)], ['Current (A)', num(ev.current_a)], ['Temperature (°C)', num(ev.temperature_c, 1)]].map(([k, v]) => (
                  <div key={k}><div className="muted small">{k}</div><div className="num" style={{ fontSize: 18, fontWeight: 600 }}>{v}</div></div>
                ))}
              </div>
            </Card>
            <Card title="Prediction detail">
              <div className="stack">
                <div><div className="row between small"><span className="muted">Anomaly probability</span><b className="num">{num(ev.anomaly_prob, 3)}</b></div><Bar value={ev.anomaly_prob} tone={ev.anomaly_prob >= 0.5 ? 'red' : 'green'} mark={0.5} /></div>
                <KV items={[['Inference source', ev.inference_source === 'device' ? 'On-device (MCU)' : 'Host INT8 model (simulation)'], ['Load', `${num(ev.load_pct, 0)} %`], ['Window scenario', ev.scenario], ['Timestamp', time(ev.ts)]]} />
                {dec && <div><h3>Agent explanation</h3><p className="muted small" style={{ marginTop: 4 }}>{dec.explanation}</p></div>}
              </div>
            </Card>
          </div>
          <div className="grid g2">
            <Card title="Extracted features" sub="Inputs to the INT8 model" flush>
              <Table maxHeight={330} columns={[{ key: 'k', title: 'Feature', render: (r) => label(r.k) }, { key: 'v', title: 'Value', right: true, render: (r) => num(r.v, 4) }, { key: 'u', title: 'Unit', render: (r) => <span className="muted">{FEATURE_HELP[r.k] || '–'}</span> }]}
                rows={Object.entries(ev.features || {}).map(([k, v]) => ({ id: k, k, v }))} />
            </Card>
            <Card title="Anomaly probability history" sub="Latest 40 windows, dashed line = 0.5 decision threshold">
              <ProbabilityChart points={chart} />
            </Card>
          </div>
          <Card title="Inference history" flush>
            <Table maxHeight={380} columns={[
              { key: 'ts', title: 'Time', render: (r) => <span className="muted num">{time(r.ts)}</span> }, { key: 'c', title: 'Condition', render: (r) => label(r.operating_condition) },
              { key: 'l', title: 'Edge label', render: (r) => <Badge tone={r.edge_label === 'anomaly' ? 'red' : 'green'}>{label(r.edge_label)}</Badge> },
              { key: 'p', title: 'Confidence', right: true, render: (r) => pct(r.edge_confidence, 1) }, { key: 'a', title: 'Agent action', render: (r) => (r.action ? label(r.action) : <span className="faint">–</span>) },
              { key: 'm', title: 'Latency', right: true, render: (r) => ms(r.edge_latency_ms, 3) }]} rows={rows.slice(0, 14)} />
          </Card>
        </>
      )}
      <Card title="Host benchmark" sub="Measures the Python/NumPy reference pipeline on this machine. It is not an MCU measurement."
        actions={<Btn icon={Cpu} busy={busy === 'bench'} onClick={() => act('bench', async () => setBench(await api.sensors.benchmark(300)))}>Run benchmark</Btn>}>
        {!bench ? <p className="muted small">Run the benchmark to measure host latency and see the computed model footprint against the design targets.</p> : (
          <div className="grid g2">
            <KV items={[['Measured on', bench.measured_on], ['Runs', bench.runs], ['Mean latency', ms(bench.latency_ms_mean, 4)], ['p95 latency', ms(bench.latency_ms_p95, 4)],
              ['Parameters', bench.model.parameters], ['Estimated flash', `${(bench.model.estimated_flash_bytes / 1024).toFixed(2)} KB (computed)`], ['Estimated activation arena', `${(bench.model.estimated_activation_arena_bytes / 1024).toFixed(2)} KB (computed)`]]} />
            <div className="stack"><h3>Design targets</h3><JsonView data={bench.target_status} max={200} /></div>
          </div>
        )}
      </Card>
      </>}
    </div>
  )
}
