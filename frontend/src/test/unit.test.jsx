import { render, screen, act } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { errorMessage } from '../services/api'
import { dateTime, hash8, label, ms, num, pct, short, STATUS_TONE } from '../components/format'
import { JsonView, Badge, StatusBadge, Banner, Table } from '../components/ui'
import { StepTracker } from '../pages/FeedbackIntelligence'
import { LiveProvider, useLive } from '../hooks/useLive'
import { FakeSocket } from './setup'

vi.mock('axios', async () => ({ default: (await import('./mockHttp')).mockAxios }))

describe('format helpers', () => {
  it('formats numbers defensively', () => {
    expect(pct(0.756, 1)).toBe('75.6%'); expect(pct(null)).toBe('–'); expect(num(undefined)).toBe('–'); expect(ms(1.23456, 3)).toBe('1.235 ms')
    expect(label('motor_startup')).toBe('motor startup'); expect(short('x'.repeat(100), 10)).toHaveLength(10); expect(hash8('a'.repeat(64))).toMatch(/^a{8}…a{6}$/)
    expect(dateTime('not a date')).toBe('not a date'); expect(STATUS_TONE.ROLLED_BACK).toBe('red')
  })
})

describe('api error normalisation', () => {
  it('prefers backend detail, flattens validation errors and explains network failures', () => {
    expect(errorMessage({ response: { data: { detail: 'unknown source' } } })).toBe('unknown source')
    expect(errorMessage({ response: { data: { detail: [{ loc: ['body', 'text'], msg: 'too short' }] } } })).toBe('text: too short')
    expect(errorMessage({ code: 'ERR_NETWORK' })).toMatch(/backend/)
  })
})

describe('ui components', () => {
  it('JsonView escapes HTML so feedback text cannot inject markup', () => {
    const { container } = render(<JsonView data={{ text: '<img src=x onerror=alert(1)>' }} />)
    expect(container.querySelector('img')).toBeNull(); expect(container.textContent).toContain('<img src=x')
  })
  it('renders badges, banners and tables incl. empty state', () => {
    render(<><Badge tone="green">ok</Badge><StatusBadge status="ROLLED_BACK" /><Banner tone="danger">boom</Banner><Table columns={[{ key: 'a', title: 'A' }]} rows={[]} empty="nothing here" /></>)
    expect(screen.getByText('ok')).toBeInTheDocument(); expect(screen.getByText('Rolled back')).toBeInTheDocument(); expect(screen.getByRole('alert')).toHaveTextContent('boom'); expect(screen.getByText('nothing here')).toBeInTheDocument()
  })
  it('StepTracker shows each lifecycle outcome', () => {
    const { rerender } = render(<StepTracker status="MEMORY_UPDATED" />)
    expect(screen.getByText('Approved')).toBeInTheDocument()
    rerender(<StepTracker status="ROLLED_BACK" />); expect(screen.getByText('Rolled back')).toBeInTheDocument()
    rerender(<StepTracker status="REJECTED" />); expect(screen.getByText('Rejected')).toBeInTheDocument()
    rerender(<StepTracker status="PENDING_CONFIRMATION" />); expect(screen.getByText('Awaiting confirmations')).toBeInTheDocument()
    rerender(<StepTracker status="ANALYSIS_PENDING" />); expect(screen.getByText('Ollama pending')).toBeInTheDocument()
  })
})

describe('live stream', () => {
  it('collects telemetry events and simulation state from the websocket', async () => {
    const Probe = () => { const l = useLive(); return <div>conn:{String(l.connected)} n:{l.events.length} sim:{String(l.simulation?.running)} fb:{l.lastFeedback?.status}</div> }
    render(<LiveProvider><Probe /></LiveProvider>)
    await act(async () => { await new Promise((r) => setTimeout(r, 5)) })
    const ws = FakeSocket.instances.at(-1)
    expect(ws.url).toMatch(/\/ws\/live$/); expect(screen.getByText(/conn:true/)).toBeInTheDocument()
    act(() => { ws.emit({ type: 'hello', simulation: { running: true } }); ws.emit({ type: 'telemetry', data: { event: { id: 1 }, decision: {} } }); ws.emit({ type: 'feedback', id: 3, status: 'MEMORY_UPDATED' }) })
    expect(screen.getByText(/n:1 sim:true fb:MEMORY_UPDATED/)).toBeInTheDocument()
  })
})
