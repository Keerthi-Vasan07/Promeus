import fixtures from './fixtures.json'

/** axios replacement that serves REAL backend responses captured by scripts/export_fixtures.py. */
export const calls = []
const strip = (u) => u.split('?')[0]

function resolve(method, url, body) {
  calls.push({ method, url, body })
  const key = `${method} ${strip(url)}`
  if (fixtures[key] !== undefined) return fixtures[key]
  if (method === 'POST' && strip(url) === '/api/acquisition/manual/infer') return fixtures['POST /api/sensors/simulation/step']
  const m = strip(url).match(/^\/api\/(feedback|classes)\/(\d+)$/)
  if (m && method === 'GET') return fixtures[`GET /api/${m[1]}/1`]
  if (method === 'POST' && strip(url) === '/api/validation/run') return fixtures['GET /api/feedback/1']
  if (method === 'POST' && strip(url) === '/api/feedback/analyze') return fixtures['GET /api/feedback/1']
  if (method === 'POST' && strip(url).startsWith('/api/classes/')) return { ok: true }
  if (method === 'POST' && strip(url) === '/api/memory/update') return fixtures['GET /api/feedback/1']
  if (method === 'POST' && strip(url) === '/api/memory/consolidate') return { short_term_consolidated: 3, long_term_created: 1 }
  if (method === 'POST' && strip(url) === '/api/memory/rollback') return { rolled_back_version: 2, active_version: 1 }
  throw Object.assign(new Error(`no fixture for ${key}`), { response: { status: 404, data: { detail: `no fixture for ${key}` } } })
}

export const mockAxios = {
  create: () => ({
    get: async (url, cfg) => ({ data: resolve('GET', url, cfg?.params) }),
    post: async (url, body) => ({ data: resolve('POST', url, body) }),
    put: async (url, body) => ({ data: resolve('PUT', url, body) }),
  }),
}
