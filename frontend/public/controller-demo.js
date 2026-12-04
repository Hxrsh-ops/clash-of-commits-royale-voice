class ControllerDemo extends HTMLElement {
  connectedCallback() {
    this.innerHTML = `<main><h1>Lexi · Simulated arena</h1><p class="state">Connecting…</p><ol class="hand"></ol>
      <form><label>Typed command <input value="Valk middle, then Fireball right bridge" required></label>
      <button>Send</button></form><p role="alert"></p><button class="pause">Pause</button>
      <button class="mic">Enable microphone</button><p class="speech" aria-live="polite"></p>
      <h2>Command history</h2><ol class="events" aria-live="polite"></ol></main>`
    this.querySelector('form').onsubmit = async e => {
      e.preventDefault()
      await this.post('/api/command/text', {text: this.querySelector('input').value})
    }
    this.querySelector('.pause').onclick = () => this.post(this.paused ? '/api/resume' : '/api/pause')
    this.querySelector('.mic').onclick = () => this.post(this.listening ? '/api/stop' : '/api/start')
    if (!this.hasAttribute('embedded')) this.connect()
  }
  async post(path, body) {
    const alert = this.querySelector('[role=alert]')
    try {
      const res = await fetch(path, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)})
      alert.textContent = res.ok ? '' : (await res.json()).detail
    } catch { alert.textContent = 'Controller unreachable' }
  }
  connect() {
    this.ws = new WebSocket(location.origin.replace(/^http/, 'ws') + '/ws/events')
    this.ws.onmessage = e => this.render(JSON.parse(e.data))
    this.ws.onclose = () => {
      if (this.isConnected) {
        this.querySelector('.state').textContent = 'Reconnecting…'
        this.retry = setTimeout(() => this.connect(), 1000)
      }
    }
  }
  disconnectedCallback() { clearTimeout(this.retry); if (this.ws) { this.ws.onclose = null; this.ws.close() } }
  render({state,history}) {
    if (!this.querySelector('main')) return
    this.paused = state.paused
    this.listening = state.listening
    this.querySelector('.mic').textContent = this.listening ? 'Stop microphone' : 'Enable microphone'
    const latest = (state.voice_events || []).filter(e => ['transcript','rejected'].includes(e.type) && e.text).at(-1)
    this.querySelector('.speech').textContent = state.voice_error || (latest ? [latest.text, latest.reason].filter(Boolean).join(' · ') : '')
    this.querySelector('.pause').textContent = this.paused ? 'Resume' : 'Pause'
    this.querySelector('form button').disabled = this.paused
    this.querySelector('.state').textContent = (this.paused ? 'Paused' : 'Ready') + ' · ' + (state.elixir ?? 'Unknown') + ' elixir'
    const item = text => { const li = document.createElement('li'); li.textContent = text; return li }
    this.querySelector('.hand').replaceChildren(...state.hand.map(c => item(c.card_name + ' (' + c.cost + ' elixir)')))
    this.querySelector('.events').replaceChildren(...history.map(e => item(e.card_name + ' → ' + e.zone + ' · ' + e.status + ' · ' + e.reason + ' · ' + e.latency.total_ms + ' ms')))
  }
}
customElements.define('controller-demo', ControllerDemo)
