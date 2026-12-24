import axios from 'axios'

const http = axios.create({ baseURL: import.meta.env?.VITE_API_BASE || '', timeout: 180000 })

export function errorMessage(e) {
  const d = e?.response?.data?.detail
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((x) => `${(x.loc || []).slice(1).join('.')}: ${x.msg}`).join('; ')
  if (e?.code === 'ERR_NETWORK') return 'Cannot reach the PROMEUS backend. Is it running on port 8000?'
  return e?.message || 'Unexpected error'
}

const call = (p) => p.then((r) => r.data).catch((e) => { const err = new Error(errorMessage(e)); err.status = e?.response?.status; throw err })
const get = (url, params) => call(http.get(url, { params }))
const post = (url, body) => call(http.post(url, body ?? {}))

export const api = {
  health: () => get('/api/health'),
  status: () => get('/api/system/status'),
  audit: (limit = 100) => get('/api/system/audit', { limit }),
  sensors: {
    latest: () => get('/api/sensors/latest'),
    history: (params) => get('/api/sensors/history', params),
    simStatus: () => get('/api/sensors/simulation/status'),
    simStart: (body) => post('/api/sensors/simulation/start', body),
    simStop: () => post('/api/sensors/simulation/stop'),
    simStep: (body) => post('/api/sensors/simulation/step', body),
    benchmark: (runs = 300) => get('/api/sensors/benchmark', { runs }),
  },
  acquisition: {
    manual: (body) => post('/api/acquisition/manual/infer', body),
    capabilities: () => get('/api/acquisition/capabilities'),
    plcConfig: () => get('/api/acquisition/plc/config'),
    savePlcConfig: (body) => http.put('/api/acquisition/plc/config', body).then((r) => r.data).catch((e) => { throw new Error(errorMessage(e)) }),
    saveMapping: (mapping) => http.put('/api/acquisition/plc/mapping', { mapping }).then((r) => r.data).catch((e) => { throw new Error(errorMessage(e)) }),
    testPlc: () => post('/api/acquisition/plc/test'),
    plcDeviceInfo: () => post('/api/acquisition/plc/device-info'),
    readPlc: () => post('/api/acquisition/plc/read'),
    plcAction: (action) => post(`/api/acquisition/plc/acquisition/${action}`),
    disconnectPlc: () => post('/api/acquisition/plc/disconnect'),
  },
  agent: {
    decide: (body) => post('/api/agent/decide', body),
    history: (limit = 50) => get('/api/agent/history', { limit }),
    status: () => get('/api/agent/status'),
  },
  feedback: {
    submit: (body) => post('/api/feedback/submit', body),
    analyze: (feedback_id) => post('/api/feedback/analyze', { feedback_id }),
    history: (limit = 50) => get('/api/feedback/history', { limit }),
    get: (id) => get(`/api/feedback/${id}`),
    sources: () => get('/api/feedback/sources'),
    llmStatus: () => get('/api/feedback/llm-status'),
  },
  classes: {
    list: () => get('/api/classes'),
    get: (id) => get(`/api/classes/${id}`),
    propose: (body) => post('/api/classes/propose', body),
    approve: (id, body) => post(`/api/classes/${id}/approve`, body),
    reject: (id, body) => post(`/api/classes/${id}/reject`, body),
    merge: (id, body) => post(`/api/classes/${id}/merge`, body),
  },
  validation: {
    run: (feedback_id) => post('/api/validation/run', { feedback_id }),
    history: (limit = 50) => get('/api/validation/history', { limit }),
    config: () => get('/api/validation/config'),
  },
  memory: {
    get: () => get('/api/memory'),
    versions: () => get('/api/memory/versions'),
    update: (body) => post('/api/memory/update', body),
    rollback: (body) => post('/api/memory/rollback', body),
    consolidate: () => post('/api/memory/consolidate'),
  },
  evaluation: {
    metrics: () => get('/api/evaluation/metrics'),
    run: (body) => post('/api/evaluation/run', body),
    experiments: () => get('/api/evaluation/experiments'),
    experiment: (id) => get(`/api/evaluation/experiments/${id}`),
    integrity: () => get('/api/evaluation/integrity'),
    regressions: (limit = 30) => get('/api/evaluation/regressions', { limit }),
  },
}
