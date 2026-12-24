import '@testing-library/jest-dom/vitest'
import { afterEach } from 'vitest'
import { cleanup } from '@testing-library/react'

afterEach(() => cleanup())

class RO { observe() {} unobserve() {} disconnect() {} }
globalThis.ResizeObserver = globalThis.ResizeObserver || RO

// A WebSocket that never connects: pages must work with REST alone, and reconnect logic must not throw.
export class FakeSocket {
  static instances = []
  constructor(url) { this.url = url; FakeSocket.instances.push(this); setTimeout(() => this.onopen?.(), 0) }
  send() {} close() { this.onclose?.() }
  emit(obj) { this.onmessage?.({ data: JSON.stringify(obj) }) }
}
globalThis.WebSocket = FakeSocket
