import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'

export const COLORS = { blue: '#2563eb', slate: '#94a3b8', green: '#22a06b', amber: '#dc8b0f', red: '#d92d20', ink: '#344054' }
export const CONFIG_COLORS = { A_baseline: '#94a3b8', B_unrestricted: '#d92d20', C_validated: '#dc8b0f', D_validated_rollback: '#2563eb' }
export const CONFIG_SHORT = { A_baseline: 'A · Baseline', B_unrestricted: 'B · Unrestricted', C_validated: 'C · Validated', D_validated_rollback: 'D · Validated + rollback' }
const axis = { stroke: '#98a2b3', fontSize: 11, tickLine: false, axisLine: { stroke: '#e4e7ec' } }
const tip = { contentStyle: { borderRadius: 8, border: '1px solid #e4e7ec', fontSize: 12, boxShadow: '0 4px 14px rgba(16,24,40,.08)' } }
const Wrap = ({ h, children }) => <ResponsiveContainer width="100%" height={h} initialDimension={{ width: 640, height: h }}>{children}</ResponsiveContainer>

export function WaveformChart({ samples = [], height = 220 }) {
  const data = samples.map((v, i) => ({ t: i, v }))
  return (
    <Wrap h={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#eef0f3" vertical={false} />
        <XAxis dataKey="t" {...axis} label={{ value: 'sample (1 kHz)', position: 'insideBottom', offset: -2, fontSize: 11, fill: '#98a2b3' }} height={34} />
        <YAxis {...axis} width={44} domain={['auto', 'auto']} />
        <Tooltip {...tip} formatter={(v) => [Number(v).toFixed(3) + ' g', 'accel']} labelFormatter={(l) => `sample ${l}`} />
        <Line type="monotone" dataKey="v" stroke={COLORS.blue} strokeWidth={1.6} dot={false} isAnimationActive={false} />
      </LineChart>
    </Wrap>
  )
}

export function ProbabilityChart({ points = [], height = 180 }) {
  return (
    <Wrap h={height}>
      <LineChart data={points} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
        <CartesianGrid stroke="#eef0f3" vertical={false} />
        <XAxis dataKey="n" {...axis} hide />
        <YAxis {...axis} width={40} domain={[0, 1]} ticks={[0, 0.5, 1]} />
        <Tooltip {...tip} formatter={(v) => [Number(v).toFixed(3), 'anomaly probability']} labelFormatter={() => ''} />
        <ReferenceLine y={0.5} stroke="#98a2b3" strokeDasharray="4 4" />
        <Line type="monotone" dataKey="p" stroke={COLORS.red} strokeWidth={1.6} dot={{ r: 2 }} isAnimationActive={false} />
      </LineChart>
    </Wrap>
  )
}

export function ComparisonBars({ rows, metric, height = 230, fmt = (v) => `${(v * 100).toFixed(0)}%`, domain = [0, 1] }) {
  const data = rows.map((r) => ({ name: CONFIG_SHORT[r.config], config: r.config, value: r[metric] }))
  return (
    <Wrap h={height}>
      <BarChart data={data} margin={{ top: 16, right: 8, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="#eef0f3" vertical={false} />
        <XAxis dataKey="name" {...axis} interval={0} tick={{ fontSize: 10.5, fill: '#667085' }} />
        <YAxis {...axis} width={44} domain={domain} tickFormatter={fmt} />
        <Tooltip {...tip} formatter={(v) => [fmt(v), metric.replace(/_/g, ' ')]} cursor={{ fill: '#f6f7f9' }} />
        <Bar dataKey="value" radius={[4, 4, 0, 0]} isAnimationActive={false} label={{ position: 'top', fontSize: 11, fill: '#344054', formatter: fmt }}>
          {data.map((d) => <Cell key={d.config} fill={CONFIG_COLORS[d.config]} />)}
        </Bar>
      </BarChart>
    </Wrap>
  )
}

export function TrajectoryChart({ trajectories, height = 260 }) {
  const configs = Object.keys(trajectories)
  const steps = trajectories[configs[0]]?.map((t) => t.step) || []
  const data = steps.map((s, i) => ({ step: s, ...Object.fromEntries(configs.map((c) => [c, trajectories[c][i]?.task_success_rate])) }))
  return (
    <Wrap h={height}>
      <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -8 }}>
        <CartesianGrid stroke="#eef0f3" vertical={false} />
        <XAxis dataKey="step" {...axis} interval={0} tick={{ fontSize: 10, fill: '#667085' }} />
        <YAxis {...axis} width={44} domain={[0.4, 1.05]} tickFormatter={(v) => `${(v * 100).toFixed(0)}%`} />
        <Tooltip {...tip} formatter={(v, n) => [`${(v * 100).toFixed(1)}%`, CONFIG_SHORT[n]]} />
        <Legend formatter={(n) => CONFIG_SHORT[n]} wrapperStyle={{ fontSize: 12 }} />
        {configs.map((c) => <Line key={c} type="stepAfter" dataKey={c} stroke={CONFIG_COLORS[c]} strokeWidth={c === 'D_validated_rollback' ? 2.4 : 1.6} dot={false} isAnimationActive={false} />)}
      </LineChart>
    </Wrap>
  )
}

export function BeforeAfterBars({ before, after, height = 120 }) {
  const data = [{ name: 'Before update', v: before }, { name: 'After update', v: after }]
  return (
    <Wrap h={height}>
      <BarChart data={data} layout="vertical" margin={{ top: 4, right: 36, bottom: 0, left: 24 }}>
        <XAxis type="number" domain={[0, 1]} hide />
        <YAxis type="category" dataKey="name" {...axis} width={92} />
        <Bar dataKey="v" radius={4} isAnimationActive={false} barSize={18} label={{ position: 'right', fontSize: 11, formatter: (v) => `${(v * 100).toFixed(0)}%` }}>
          <Cell fill="#94a3b8" /><Cell fill={after >= before ? COLORS.green : COLORS.red} />
        </Bar>
      </BarChart>
    </Wrap>
  )
}
