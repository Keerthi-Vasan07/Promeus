import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { ToastProvider } from '../hooks/useToast'
import { LiveProvider } from '../hooks/useLive'
import { calls } from './mockHttp'
import fixtures from './fixtures.json'
import Overview from '../pages/Overview'
import EdgeIntelligence from '../pages/EdgeIntelligence'
import AgentCenter from '../pages/AgentCenter'
import FeedbackIntelligence from '../pages/FeedbackIntelligence'
import ClassExplorer from '../pages/ClassExplorer'
import ValidationCenter from '../pages/ValidationCenter'
import MemoryManager from '../pages/MemoryManager'
import EvaluationCenter from '../pages/EvaluationCenter'

vi.mock('axios', async () => ({ default: (await import('./mockHttp')).mockAxios }))

const mount = (ui, route = '/') => render(<ToastProvider><LiveProvider><MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter></LiveProvider></ToastProvider>)
const find = (t, o) => screen.findByText(t, o, { timeout: 4000 })

describe('pages render REAL backend responses without errors', () => {
  it('Overview: health, counts, demonstration card, model status', async () => {
    mount(<Overview />)
    await find('Recent system activity'); expect(screen.getByText('End-to-end demonstration')).toBeInTheDocument()
    expect(screen.getByText('Feedback received')).toBeInTheDocument(); expect(screen.getByText('Model status')).toBeInTheDocument()
    expect(screen.getAllByText('Verified').length).toBe(2); expect(screen.getByText('Startup transient')).toBeEnabled()
    expect(screen.getAllByText(/offline demo analyzer/i).length).toBeGreaterThan(0)
  })

  it('Edge intelligence: simulation controls, prediction, features, history, SIMULATION label', async () => {
    mount(<EdgeIntelligence />)
    await find('Inference history'); expect(screen.getAllByText('Simulation').length).toBeGreaterThan(0)
    expect(screen.getByText('Extracted features')).toBeInTheDocument(); expect(screen.getByText('rms')).toBeInTheDocument(); expect(screen.getByText(/Simulation, not sensor acquisition/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Start/ })).toBeEnabled(); expect(screen.getByRole('button', { name: /Step once/ })).toBeEnabled()
  })

  it('Edge intelligence: manual mode validates a 128-sample window before shared inference', async () => {
    mount(<EdgeIntelligence />)
    await userEvent.click(screen.getByRole('tab', { name: 'Manual input' }))
    await find('Manual sensor input')
    await userEvent.click(screen.getByRole('button', { name: 'Run inference' }))
    expect(await screen.findByText(/exactly 128 vibration samples/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Example input' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run inference' }))
    await find('Submitted manual window')
    const call = calls.find((c) => c.method === 'POST' && c.url === '/api/acquisition/manual/infer')
    expect(call.body.samples).toHaveLength(128)
    expect(call.body).toMatchObject({ rpm: 1480, phase: 'steady' })
  })

  it('Agent center: frozen foundation model, decision explanation, tools, history', async () => {
    mount(<AgentCenter />)
    await find('Latest decision'); expect(screen.getByText('Frozen')).toBeInTheDocument(); expect(screen.getByText('Selected tools')).toBeInTheDocument(); expect(screen.getByText('Decision history')).toBeInTheDocument()
    expect(screen.getByText('Decisions by action')).toBeInTheDocument()
  })

  it('Feedback intelligence: shows the full result of a submitted feedback incl. JSON', async () => {
    mount(<FeedbackIntelligence />)
    await find('Submit feedback', { selector: 'h2' })
    await userEvent.click(screen.getByRole('button', { name: /Submit feedback/ }))
    await find('Structured JSON'); expect(screen.getByText('Feedback model analysis')).toBeInTheDocument(); expect(screen.getByText('Semantic class')).toBeInTheDocument()
    expect(screen.getAllByText(/requires_validation/).length).toBeGreaterThan(0); expect(screen.getAllByText(/never used as evidence/).length).toBeGreaterThan(0)
    expect(calls.at(-1).url.startsWith('/api/feedback/')).toBe(true)
    const post = calls.find((c) => c.method === 'POST' && c.url === '/api/feedback/submit')
    expect(post.body).toMatchObject({ source_id: 'maintenance_engineer', auto_process: true })
  })

  it('Feedback intelligence: analysis-pending feedback offers retry and explains why', async () => {
    mount(<FeedbackIntelligence />, '/feedback?fb=14')
    await waitFor(() => expect(screen.getAllByText(/analysis pending/i).length).toBeGreaterThan(0), { timeout: 4000 })
    expect(screen.getByRole('button', { name: /Retry analysis/ })).toBeInTheDocument()
  })

  it('Semantic class explorer: hierarchy, pending proposals, duplicates, relationships', async () => {
    mount(<ClassExplorer />)
    await find('Class hierarchy'); expect(screen.getAllByText('Mechanical Fault').length).toBeGreaterThan(0); expect(screen.getByText('Pending class proposals')).toBeInTheDocument()
    expect(screen.getByText('Duplicate classes')).toBeInTheDocument(); expect(screen.getByText('Class relationships')).toBeInTheDocument()
    await userEvent.click(screen.getAllByText('Bearing Wear')[0]); await find('Class history')
  })

  it('Validation center: pipeline stages, trust, regression for a rolled-back update', async () => {
    mount(<ValidationCenter />, '/validation?fb=10')
    await find('Validation history'); await waitFor(() => expect(screen.getByText(/rolled back automatically/i)).toBeInTheDocument(), { timeout: 4000 })
    for (const s of ['structure', 'intent', 'duplicate', 'contradiction', 'context', 'reliability', 'trust', 'regression']) expect(screen.getAllByText(s).length).toBeGreaterThan(0)
    await userEvent.click(screen.getByRole('tab', { name: 'Regression' })); expect(screen.getByText('Rolled back automatically')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: /Trust/ })); expect(screen.getByText(/weight 0/)).toBeInTheDocument()
    expect(screen.getByText(/Chain verified/)).toBeInTheDocument()
  })

  it('Adaptive memory: observations, versions and two-step rollback control', async () => {
    mount(<MemoryManager />)
    await find('Active policy version'); expect(screen.getByText('Manual structured update')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: /Versions/ }))
    expect(screen.getAllByText('rolled back').length).toBeGreaterThan(0)
    const rb = screen.queryAllByRole('button', { name: /Roll back/ })
    if (rb.length) { await userEvent.click(rb[0]); expect(screen.getByRole('button', { name: 'Confirm' })).toBeInTheDocument() }
    await userEvent.click(screen.getByRole('tab', { name: /Active policy/ })); expect(screen.getByText('Tool-selection preferences')).toBeInTheDocument()
  })

  it('Evaluation center: comparison, honest not-measured cells, scenario outcomes, integrity', async () => {
    mount(<EvaluationCenter />)
    await find('Experiment comparison'); expect(screen.getByText(/Synthetic data\./)).toBeInTheDocument()
    expect(screen.getAllByText('A · Baseline').length).toBeGreaterThan(0); expect(screen.getAllByText('D · Validated + rollback').length).toBeGreaterThan(0)
    expect(screen.getAllByText('not measured').length).toBeGreaterThanOrEqual(4)                      // Ollama latency was never measured in this run
    expect(screen.getByText('Scenario outcomes')).toBeInTheDocument(); expect(screen.getAllByText(/rolled back/).length).toBeGreaterThan(0)
    expect(screen.getByText('All frozen artifacts verified')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Run with live Ollama/ })).toBeDisabled()   // no real Ollama: live mode is not offered
  })
})

describe('fixtures come from the real backend', () => {
  it('contain every lifecycle state', () => {
    const st = new Set(Object.entries(fixtures).filter(([k]) => /^GET \/api\/feedback\/\d+$/.test(k)).map(([, v]) => v.feedback.status))
    expect([...st].sort()).toEqual(['ANALYSIS_PENDING', 'MEMORY_UPDATED', 'REJECTED', 'ROLLED_BACK'])
  })
})
