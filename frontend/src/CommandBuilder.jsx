import { useEffect, useState } from 'react'
import {
  ArrowUpRight, Crosshair, Flame, Gamepad2, Play, Plus, Sparkles, Swords, Trash2, Zap,
} from 'lucide-react'
import './CommandBuilder.css'

const CARDS_PALETTE = [
  'Valkyrie', 'Fireball', 'Hog Rider', 'Musketeer', 'Giant', 'Mega Knight',
  'Skeleton King', 'Wizard', 'Witch', 'Inferno Dragon', 'Cannon', 'The Log',
  'Arrows', 'Goblin Barrel', 'Ice Spirit', 'Skeletons',
]

const PRO_ZONES = [
  { id: 'left bridge', label: 'Left Bridge', x: 3.5, y: 16.5 },
  { id: 'right bridge', label: 'Right Bridge', x: 14.5, y: 16.5 },
  { id: '4 3', label: '4-3 Anti-Hog', x: 9.0, y: 20.5 },
  { id: 'middle', label: 'Center', x: 9.0, y: 20.5 },
  { id: 'defend left', label: 'Defend Left', x: 4.0, y: 22.5 },
  { id: 'defend right', label: 'Defend Right', x: 14.0, y: 22.5 },
  { id: 'back left', label: 'Back Left', x: 2.5, y: 29.5 },
  { id: 'back right', label: 'Back Right', x: 15.5, y: 29.5 },
]

const LUMBERLOVE_PRESETS = [
  {
    name: 'PS-AI-01 Mid-Sentence Demo',
    badge: 'STREAMING',
    phrase: 'deploy valkyrie in the middle and then fireball the right bridge',
    desc: 'Fires Valkyrie mid-sentence while Fireball queues automatically for 4 elixir.',
  },
  {
    name: 'Lumberlove 4-3 Anti-Hog Pull',
    badge: 'ARENA 25',
    phrase: 'deploy cannon 4 3',
    desc: '4 tiles from river, 3 from lane — pulls Hog Rider / Battle Ram into BOTH Princess Towers.',
  },
  {
    name: 'Giant Bridge + Right Defense',
    badge: 'COMBO',
    phrase: 'deploy giant left bridge and then defend right tower',
    desc: 'Pressures left bridge while instantly covering opposite-lane bridge spam.',
  },
  {
    name: 'Anti-Balloon High Snipe',
    badge: 'AIR DEFENSE',
    phrase: 'counter air and then defend left',
    desc: 'Prioritizes ranged air defense (Musketeer/Wizard/Inferno Dragon) off-tower.',
  },
]

const QUICK_MENU = [
  ['Start Battle', 'start battle'],
  ['Switch Mode', 'switch mode'],
  ['Open Decks', 'open decks'],
  ['Open Shop', 'open shop'],
  ['Open Social', 'open social'],
  ['Tap OK', 'tap ok'],
  ['Click Cancel', 'click cancel'],
  ['Go Home', 'go home'],
  ['Go Back', 'go back'],
]

export default function CommandBuilder({ onSendCommand, flashKey }) {
  const [macros, setMacros] = useState([])
  const [phrase, setPhrase] = useState('')
  const [selectedCard, setSelectedCard] = useState('Valkyrie')
  const [selectedZone, setSelectedZone] = useState(PRO_ZONES[2]) // 4-3 Anti-Hog
  const [steps, setSteps] = useState([
    { card: 'Valkyrie', zone: 'middle', x: 9.0, y: 20.5 },
  ])
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    fetch('/api/commands/custom')
      .then((r) => r.json())
      .then((d) => setMacros(d.macros || []))
      .catch(() => {})
  }, [])

  const composedCommand = steps
    .map((s) => `deploy ${s.card.toLowerCase()} ${s.zone}`)
    .join(' and then ')

  const addStep = () => {
    if (steps.length >= 3) return
    setSteps((prev) => [...prev, { card: selectedCard, zone: selectedZone.id, x: selectedZone.x, y: selectedZone.y }])
  }

  const updateCurrentStep = (card, zoneObj) => {
    setSteps((prev) => {
      if (!prev.length) return [{ card, zone: zoneObj.id, x: zoneObj.x, y: zoneObj.y }]
      const copy = prev.slice()
      copy[copy.length - 1] = { card, zone: zoneObj.id, x: zoneObj.x, y: zoneObj.y }
      return copy
    })
  }

  const handleGridClick = (e) => {
    const rect = e.currentTarget.getBoundingClientRect()
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height))
    const tx = Number((nx * 18).toFixed(1))
    const ty = Number((ny * 32).toFixed(1))
    // Snap to closest named Clash Royale zone
    let best = PRO_ZONES[0]
    let bestDist = 999
    for (const z of PRO_ZONES) {
      const d = Math.hypot(z.x - tx, z.y - ty)
      if (d < bestDist) { bestDist = d; best = z }
    }
    setSelectedZone(best)
    updateCurrentStep(selectedCard, best)
  }

  const saveMacro = async () => {
    if (!phrase.trim() || !composedCommand) return
    setSaving(true)
    try {
      const res = await fetch('/api/commands/custom', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          phrase: phrase.trim(),
          command: composedCommand,
          description: steps.map((s) => `${s.card} → ${s.zone}`).join(' → '),
        }),
      })
      const d = await res.json()
      if (d.macros) setMacros(d.macros)
      setPhrase('')
    } finally {
      setSaving(false)
    }
  }

  const deleteMacro = async (id) => {
    const res = await fetch(`/api/commands/custom/${id}`, { method: 'DELETE' })
    const d = await res.json()
    if (d.macros) setMacros(d.macros)
  }

  return (
    <div className="cb-layout">
      {/* Left: Visual Voice Macro Studio */}
      <div className="glass-card cb-studio">
        <div className="card-head">
          <div>
            <h3><Sparkles size={15} color="#a78bfa" /> Visual Voice Macro Studio</h3>
            <span className="card-sub">Map any custom spoken phrase to instant multi-card Clash Royale combos</span>
          </div>
          <span className="live-pill-violet">&lt;15 ms Local</span>
        </div>

        <div className="cb-form-row">
          <label className="cb-label">1. VOICE TRIGGER PHRASE</label>
          <input
            className="cb-input"
            value={phrase}
            onChange={(e) => setPhrase(e.target.value)}
            placeholder='e.g. "lumber push", "anti hog", "mega defense"'
          />
        </div>

        <div className="cb-workspace">
          <div className="cb-picker-col">
            <label className="cb-label">2. PICK CARD ({selectedCard})</label>
            <div className="cb-card-grid">
              {CARDS_PALETTE.map((card) => (
                <button
                  key={card}
                  type="button"
                  className={`cb-card-btn ${selectedCard === card ? 'active' : ''}`}
                  onClick={() => { setSelectedCard(card); updateCurrentStep(card, selectedZone) }}
                >
                  <img src={`/static/cards/${encodeURIComponent(card)}.png`} alt={card} onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />
                  <span>{card}</span>
                </button>
              ))}
            </div>

            <label className="cb-label" style={{ marginTop: 8 }}>3. PRO PLACEMENT ZONE</label>
            <div className="cb-zone-pills">
              {PRO_ZONES.map((z) => (
                <button
                  key={z.id}
                  type="button"
                  className={selectedZone.id === z.id ? 'active' : ''}
                  onClick={() => { setSelectedZone(z); updateCurrentStep(selectedCard, z) }}
                >
                  {z.label}
                </button>
              ))}
            </div>
          </div>

          <div className="cb-board-col">
            <label className="cb-label"><Crosshair size={11} /> CLICK ARENA TILE</label>
            <div className="cb-arena-grid" onClick={handleGridClick} role="button" tabIndex={0} aria-label="Click to select arena placement">
              <div className="cb-river" />
              <span className="cb-bridge left" />
              <span className="cb-bridge right" />
              <span className="cb-tower e-k" /><span className="cb-tower e-l" /><span className="cb-tower e-r" />
              <span className="cb-tower p-k" /><span className="cb-tower p-l" /><span className="cb-tower p-r" />
              {steps.map((s, idx) => (
                <span
                  key={idx}
                  className="cb-pin"
                  style={{ left: `${(s.x / 18) * 100}%`, top: `${(s.y / 32) * 100}%` }}
                  title={`Step ${idx + 1}: ${s.card} → ${s.zone}`}
                >
                  {idx + 1}
                </span>
              ))}
            </div>
            <span className="card-sub" style={{ textAlign: 'center' }}>
              Tile ({selectedZone.x}, {selectedZone.y}) · {selectedZone.label}
            </span>
          </div>
        </div>

        <div className="cb-chain-bar">
          <div className="cb-chain-chips">
            {steps.map((s, idx) => (
              <span key={idx} className="cb-chip">
                <b>{idx + 1}.</b> {s.card} → {s.zone}
                {steps.length > 1 && (
                  <button type="button" onClick={() => setSteps((p) => p.filter((_, i) => i !== idx))}>×</button>
                )}
              </span>
            ))}
            {steps.length < 3 && (
              <button type="button" className="btn btn-sm" onClick={addStep}><Plus size={12} /> Chain Step</button>
            )}
          </div>
          <div className="cb-preview-cmd">
            <span>Compiled:</span> <code>{composedCommand}</code>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <button type="button" className="btn btn-primary" disabled={saving || !phrase.trim()} onClick={saveMacro}>
              <Zap size={13} /> {saving ? 'Saving…' : 'Save Voice Macro'}
            </button>
            <button type="button" className="btn btn-primary" onClick={() => onSendCommand(composedCommand, 'macro-test')}>
              <Play size={13} /> Send phrase to phone
            </button>
          </div>
        </div>
      </div>

      {/* Right: Lumberlove Cabin Pro Presets + Saved Macros + Quick Controls */}
      <div className="cb-right-col">
        <div className="glass-card">
          <div className="card-head">
            <h3><Flame size={15} color="#fbbf24" /> Example Commands</h3>
            <span className="card-sub">Review before sending to phone</span>
          </div>
          <div className="cb-preset-list">
            {LUMBERLOVE_PRESETS.map((p) => (
              <div key={p.name} className="cb-preset-row">
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                    <strong>{p.name}</strong>
                    <span className="live-pill-violet">{p.badge}</span>
                  </div>
                  <p>{p.desc}</p>
                </div>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  onClick={() => onSendCommand(p.phrase, p.name)}
                >
                  <Play size={11} /> Send
                </button>
              </div>
            ))}
          </div>
        </div>

        <div className="glass-card">
          <div className="card-head">
            <h3><Swords size={15} color="#34d399" /> Your Saved Voice Macros</h3>
            <span className="card-sub">{macros.length} active</span>
          </div>
          <div className="queue-list">
            {macros.length ? macros.map((m) => (
              <div key={m.id} className="queue-row">
                <div style={{ minWidth: 0 }}>
                  <strong>“{m.phrase}”</strong>
                  <div className="card-sub">{m.description}</div>
                </div>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button type="button" className="btn btn-sm" onClick={() => onSendCommand(m.phrase, m.id)}><Play size={11} /> Run</button>
                  <button type="button" className="btn btn-sm btn-icon" onClick={() => deleteMacro(m.id)} aria-label="Delete"><Trash2 size={12} /></button>
                </div>
              </div>
            )) : <p className="insight-text">No custom voice macros yet. Build one on the left (e.g. say “lumber push”) and save it for instant &lt;15 ms recall!</p>}
          </div>
        </div>

        <div className="glass-card">
          <div className="card-head"><h3><Gamepad2 size={14} color="#a78bfa" /> Quick Phone &amp; Menu Taps</h3></div>
          <div className="quick-grid">
            {QUICK_MENU.map(([label, cmd]) => (
              <button key={cmd} className={`quick-btn ${flashKey === cmd ? 'ok' : ''}`} onClick={() => onSendCommand(cmd, cmd)}>
                <span>{label}</span><ArrowUpRight size={12} />
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
