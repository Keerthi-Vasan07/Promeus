export const pct = (v, d = 0) => (v == null ? '–' : `${(v * 100).toFixed(d)}%`)
export const num = (v, d = 2) => (v == null || Number.isNaN(v) ? '–' : Number(v).toFixed(d))
export const ms = (v, d = 2) => (v == null ? '–' : `${Number(v).toFixed(d)} ms`)
export const short = (s, n = 90) => (s && s.length > n ? `${s.slice(0, n - 1)}…` : s || '')
export const hash8 = (h) => (h ? `${h.slice(0, 8)}…${h.slice(-6)}` : '–')
export const label = (s) => {
  if (!s) return '–'
  const t = String(s).replace(/_/g, ' ')
  return /^[A-Z ]+$/.test(t) ? t.charAt(0) + t.slice(1).toLowerCase() : t   // MEMORY_UPDATED -> "Memory updated"
}
export function time(ts) {
  if (!ts) return '–'
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? String(ts) : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}
export function dateTime(ts) {
  if (!ts) return '–'
  const d = new Date(ts)
  return Number.isNaN(d.getTime()) ? String(ts) : d.toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
export const STATUS_TONE = {
  MEMORY_UPDATED: 'green', APPROVED: 'green', REJECTED: 'red', ROLLED_BACK: 'red', PENDING_CONFIRMATION: 'amber', ANALYSIS_PENDING: 'amber',
  SUBMITTED: 'neutral', ANALYZED: 'blue', CLASS_MATCHED: 'blue', CLASS_PROPOSED: 'blue', VALIDATING: 'blue',
  active: 'green', pending: 'amber', rejected: 'red', merged: 'neutral', deprecated: 'neutral', superseded: 'neutral', rolled_back: 'red',
  passed: 'green', failed: 'red', warning: 'amber', skipped: 'neutral', approve: 'green', reject: 'red', defer: 'amber',
}
