// ws/WSClient.js — WebSocket client with auto-reconnect and exponential backoff
export class WSClient {
  constructor(url = 'ws://localhost:8000/ws') {
    this.url             = url
    this.ws              = null
    this.onMessage       = null   // callback(parsedMessage)
    this.onStatusChange  = null   // callback('connected'|'disconnected'|'error')
    this._reconnDelay    = 2000
    this._reconnTimer    = null
  }

  connect() {
    try {
      this.ws = new WebSocket(this.url)

      this.ws.onopen = () => {
        console.log('[WS] Connected to', this.url)
        this.onStatusChange?.('connected')
        clearTimeout(this._reconnTimer)
        this._reconnDelay = 2000
      }

      this.ws.onmessage = (e) => {
        try { this.onMessage?.(JSON.parse(e.data)) }
        catch (err) { console.warn('[WS] Parse error:', err) }
      }

      this.ws.onclose = () => {
        this.onStatusChange?.('disconnected')
        this._reconnTimer = setTimeout(() => {
          this._reconnDelay = Math.min(this._reconnDelay * 1.5, 15000)
          this.connect()
        }, this._reconnDelay)
      }

      this.ws.onerror = () => this.onStatusChange?.('error')
    } catch (err) {
      this.onStatusChange?.('error')
    }
  }

  send(data) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(data))
      return true
    }
    return false
  }

  disconnect() {
    clearTimeout(this._reconnTimer)
    this.ws?.close()
  }

  get isConnected() { return this.ws?.readyState === WebSocket.OPEN }
}
