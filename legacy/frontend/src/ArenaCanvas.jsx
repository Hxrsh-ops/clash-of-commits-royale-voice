import { useEffect, useRef } from 'react'
import { Bot, Play, RotateCcw, Swords } from 'lucide-react'

export default function ArenaCanvas({ arena, gameState, onToggleArena, onToggleAutoPlay, onReset, onWave, onSelectSlot, onPlaceAt, selectedSlot }) {
  const canvasRef = useRef(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    const w = canvas.width
    const h = canvas.height

    // Turf background
    ctx.fillStyle = '#14261a'
    ctx.fillRect(0, 0, w, h)
    for (let row = 0; row < 32; row += 1) {
      if (row % 2 === 0) {
        ctx.fillStyle = 'rgba(255,255,255,0.025)'
        ctx.fillRect(0, (row / 32) * h, w, h / 32)
      }
    }

    // River & bridges
    ctx.fillStyle = '#15445a'
    ctx.fillRect(0, h * 0.475, w, h * 0.05)
    ctx.fillStyle = '#8b683e'
    ctx.fillRect(w * (2.3 / 18), h * 0.455, w * (2.4 / 18), h * 0.09)
    ctx.fillRect(w * (13.3 / 18), h * 0.455, w * (2.4 / 18), h * 0.09)

    const toX = (tx) => (tx / 18) * w
    const toY = (ty) => (ty / 32) * h

    // Towers
    for (const t of arena?.towers || []) {
      const cx = toX(t.x)
      const cy = toY(t.y)
      const size = t.lane === 'king' ? 24 : 18
      ctx.fillStyle = t.hp <= 0 ? '#2b3230' : t.owner === 'player' ? '#3898ec' : '#de4d5f'
      ctx.fillRect(cx - size / 2, cy - size / 2, size, size)
      ctx.strokeStyle = '#ffffff44'
      ctx.strokeRect(cx - size / 2, cy - size / 2, size, size)
      // HP bar
      const bw = size + 10
      const pct = Math.max(0, t.hp / Math.max(1, t.max_hp))
      ctx.fillStyle = '#090c0b'
      ctx.fillRect(cx - bw / 2, cy - size / 2 - 7, bw, 4)
      ctx.fillStyle = t.owner === 'player' ? '#67e3b0' : '#ff7b82'
      ctx.fillRect(cx - bw / 2, cy - size / 2 - 7, bw * pct, 4)
    }

    // Live units
    for (const u of arena?.units || []) {
      const cx = toX(u.x)
      const cy = toY(u.y)
      ctx.beginPath()
      ctx.arc(cx, cy, u.is_air ? 8 : 7, 0, Math.PI * 2)
      ctx.fillStyle = u.owner === 'player' ? '#c4f36b' : '#ff6c6c'
      ctx.fill()
      ctx.lineWidth = 2
      ctx.strokeStyle = u.is_air ? '#ffffff' : '#0b0e0e'
      ctx.stroke()

      // Unit HP + name
      const pct = Math.max(0, u.hp / Math.max(1, u.max_hp))
      ctx.fillStyle = '#090c0b'
      ctx.fillRect(cx - 12, cy - 14, 24, 3)
      ctx.fillStyle = u.owner === 'player' ? '#67e3b0' : '#ff827b'
      ctx.fillRect(cx - 12, cy - 14, 24 * pct, 3)

      ctx.fillStyle = '#edf2ee'
      ctx.font = '600 9px Inter, system-ui, sans-serif'
      ctx.textAlign = 'center'
      ctx.fillText(u.name.slice(0, 10), cx, cy + 17)
    }
  }, [arena])

  const active = Boolean(arena?.active)
  const autoPlay = Boolean(arena?.auto_play)

  return (
    <section className="arena-sandbox" role="region" aria-label="Interactive 18 by 32 Clash Royale Arena Sandbox">
      <div className="arena-toolbar" role="toolbar" aria-label="Arena simulation controls">
        <button type="button" aria-pressed={active} className={`btn btn-sm ${active ? 'btn-primary' : ''}`} onClick={() => onToggleArena(!active)}>
          <Play size={12} aria-hidden="true" /> {active ? 'Simulation Running' : 'Start Simulation'}
        </button>
        <button type="button" aria-pressed={autoPlay} className={`btn btn-sm ${autoPlay ? 'btn-primary' : ''}`} disabled={!active} onClick={() => onToggleAutoPlay(!autoPlay)}>
          <Bot size={12} aria-hidden="true" /> {autoPlay ? 'Simulation AI ON' : 'Simulation AI OFF'}
        </button>
        <button type="button" className="btn btn-sm" aria-label="Spawn enemy wave" disabled={!active} onClick={onWave}>
          <Swords size={12} aria-hidden="true" /> + Wave
        </button>
        <button type="button" className="btn btn-sm btn-icon" aria-label="Reset Arena" title="Reset Arena" disabled={!active} onClick={onReset}>
          <RotateCcw size={13} aria-hidden="true" />
        </button>
      </div>

      <div className="arena-thought" role="status" aria-live="polite">
        <b>SANDBOX STATE:</b> {arena?.ai_thought || 'Practice only. Start the local simulation to explore card placement; this does not control Clash Royale.'}
      </div>

      <div className="arena-canvas-wrap">
        <canvas
          ref={canvasRef}
          width={300}
          height={410}
          tabIndex={0}
          role="img"
          aria-label="Clash Royale 18 by 32 arena grid. Select a card slot below and click or press Enter to deploy."
          className={`arena-canvas ${selectedSlot !== null ? 'placement-armed' : ''}`}
          onKeyDown={(event) => {
            if ((event.key === 'Enter' || event.key === ' ') && selectedSlot !== null && active) {
              event.preventDefault()
              onPlaceAt?.(selectedSlot, 9.0, 20.5)
            }
          }}
          onClick={(event) => {
            if (selectedSlot === null || !active) return
            const rect = event.currentTarget.getBoundingClientRect()
            const x = (event.clientX - rect.left) / rect.width * 18
            const y = (event.clientY - rect.top) / rect.height * 32
            if (y < 16) return
            onPlaceAt?.(selectedSlot, x, y)
          }}
        />
        {selectedSlot !== null && <div className="placement-hint" role="status" aria-live="polite">Slot {selectedSlot + 1} selected · click below the river or press Enter for center</div>}
      </div>

      {active && (
        <div className="hand-cards" role="group" aria-label="Active 4-card hand">
          {(gameState?.hand || []).slice(0, 4).map((slot) => (
            <button
              key={slot.slot}
              type="button"
              aria-pressed={selectedSlot === slot.slot}
              aria-label={`Slot ${slot.slot + 1}: ${slot.card_name}, costs ${slot.elixir_cost} elixir${slot.affordable ? ', ready to deploy' : ', waiting for elixir'}`}
              className={`hand-card ${slot.affordable ? 'affordable' : ''} ${selectedSlot === slot.slot ? 'selected' : ''}`}
              onClick={() => onSelectSlot(slot.slot)}
            >
              <img src={`/static/cards/${encodeURIComponent(slot.card_name)}.png`} alt="" aria-hidden="true" onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
              <span className="card-cost" aria-hidden="true">{slot.elixir_cost}</span>
              <span className="card-name">{slot.card_name}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  )
}
