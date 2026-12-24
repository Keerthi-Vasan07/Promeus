import { createContext, useContext, useEffect, useMemo, useRef, useState } from 'react'

const LiveCtx = createContext({ connected: false, events: [], latest: null, simulation: null, lastFeedback: null })
const MAX = 120

/** Single WebSocket (/ws/live) shared by all pages: telemetry, decisions, feedback and policy events. */
export function LiveProvider({ children }) {
  const [connected, setConnected] = useState(false)
  const [events, setEvents] = useState([])
  const [simulation, setSimulation] = useState(null)
  const [lastFeedback, setLastFeedback] = useState(null)
  const [lastPolicy, setLastPolicy] = useState(null)
  const retry = useRef(0)

  useEffect(() => {
    let ws, timer, closed = false
    const connect = () => {
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      try { ws = new WebSocket(`${proto}://${window.location.host}/ws/live`) } catch { return }
      ws.onopen = () => { retry.current = 0; setConnected(true) }
      ws.onclose = () => {
        setConnected(false)
        if (!closed) { retry.current += 1; timer = setTimeout(connect, Math.min(1000 * 2 ** retry.current, 15000)) }
      }
      ws.onerror = () => ws.close()
      ws.onmessage = (m) => {
        let msg
        try { msg = JSON.parse(m.data) } catch { return }
        if (msg.type === 'hello') setSimulation(msg.simulation)
        else if (msg.type === 'telemetry') setEvents((prev) => [msg.data, ...prev].slice(0, MAX))
        else if (msg.type === 'simulation') setSimulation(msg.data)
        else if (msg.type === 'feedback') setLastFeedback(msg)
        else if (msg.type === 'policy') setLastPolicy(msg)
      }
    }
    connect()
    return () => { closed = true; clearTimeout(timer); if (ws) { ws.onclose = null; ws.close() } }
  }, [])

  const value = useMemo(() => ({ connected, events, latest: events[0] || null, simulation, lastFeedback, lastPolicy }), [connected, events, simulation, lastFeedback, lastPolicy])
  return <LiveCtx.Provider value={value}>{children}</LiveCtx.Provider>
}

export const useLive = () => useContext(LiveCtx)
