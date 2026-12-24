import { useCallback, useEffect, useRef, useState } from 'react'

/** Loads data from the backend; optional polling. `fn` must be stable or listed in deps. */
export function useApi(fn, deps = [], { poll = 0, enabled = true } = {}) {
  const [state, setState] = useState({ data: null, error: null, loading: enabled })
  const alive = useRef(true)
  const run = useCallback(async (silent = false) => {
    if (!silent) setState((s) => ({ ...s, loading: true }))
    try {
      const data = await fn()
      if (alive.current) setState({ data, error: null, loading: false })
      return data
    } catch (e) {
      if (alive.current) setState((s) => ({ data: s.data, error: e.message, loading: false }))
      return null
    }
  }, deps) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    alive.current = true
    if (!enabled) return undefined
    run()
    let t
    if (poll > 0) t = setInterval(() => run(true), poll)
    return () => { alive.current = false; if (t) clearInterval(t) }
  }, [run, poll, enabled])
  return { ...state, reload: run }
}
