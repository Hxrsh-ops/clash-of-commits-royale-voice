# Complete Clash Royale Knowledge Base (RoyaleVoice PS-AI-01)

This directory contains the complete, offline-ready Clash Royale dataset and strategic knowledge base powering **RoyaleVoice** (`PS-AI-01`).

---

## 1. Offline Datasets Stored Locally
All raw JSONs are stored in `knowledge/raw/` (sourced from `RoyaleAPI/cr-api-data`) and card icons in `demo_workspace/card_templates/`:

| File / Folder | Entries | Contents | Used By |
| :--- | :--- | :--- | :--- |
| `knowledge/raw/cards.json` | **120** | Every card (`name`, `key`, `elixir`, `type`, `rarity`, `arena`, `description`, `is_evolved`) | `backend/core/cards.py`, Voice `initial_prompt`, Parser |
| `knowledge/raw/cards_evo.json` | **128** | Card Evolution metadata & evolved variants | Parser & Coach |
| `knowledge/raw/cards_stats_troop.json` | **93** | Troop HP, damage, hit speed, range, speed, sight range, targets | Tactical Resolver & AI Coach |
| `knowledge/raw/cards_stats_spell.json` | **71** | Spell radius, duration, damage, crown tower % | Spell placement & Tower finish |
| `knowledge/raw/cards_stats_building.json` | **89** | Building HP, lifetime, sight range, spawn/attack stats | Anti-Hog / Pull calculations |
| `knowledge/raw/game_modes.json` | **380** | All Clash Royale battle modes & modifiers | Elixir rate & Strategy mode |
| `knowledge/raw/arenas.json` | **79** | All arenas & unlock progression | Context |
| `knowledge/raw/predefined_decks.json` | **182** | Classic & meta deck archetypes | AI Coach & Deck Synergy |
| `demo_workspace/card_templates/*.png` | **120** | Official `75×90` card PNG thumbnails (`RoyaleAPI/cr-api-assets`) | `backend/modules/vision.py` OpenCV Matcher |

---

## 2. Canonical 18×32 Arena Coordinate & Pro Placement System

Clash Royale's arena is an **18-tile wide (`x: 0..18`) × 32-tile tall (`y: 0..32`)** grid:
- `y = 0..15`: Opponent's half (`y = 7.5` = Opponent Princess Towers; `x = 3.5` left, `x = 14.5` right)
- `y = 16`: River (`x = 3.5` Left Bridge, `x = 14.5` Right Bridge)
- `y = 17..32`: Player's half (`y = 24.5` = Player Princess Towers, `y = 29.0` = Player King Tower)

### Pro Defensive Placements
| Placement Name | Grid `(x, y)` (Left / Right) | Purpose & Why It Works |
| :--- | :--- | :--- |
| **4-3 Optimal Pull** | `(9.0, 20.5)` | Standard anti-tank (Golem/Giant/E-Giant); forces max walk distance so both Princess Towers shoot. |
| **3-3 Tight Pull** | `(8.5, 20.5)` / `(9.5, 20.5)` | Prevents fast win-cons (Hog Rider, Ram Rider) from bypassing on the outer lane edge. |
| **4-2 Aggressive Pull** | `(9.0, 19.0)` | Fast emergency pull against bridge pushes; draws support troops too. |
| **Cross-Lane Kite** | `(11.5, 20.0)` / `(6.5, 20.0)` | Ice Golem / Knight placed 3 tiles into opposite lane drags P.E.K.K.A / Mini P.E.K.K.A across both towers. |
| **Anti-Goblin-Barrel Log/Arrows** | `(3.5, 26.0)` / `(14.5, 26.0)` | Hits all 3 Goblins around the Princess Tower regardless of tricky/deep barrel scatter. |
| **Tornado King Activation** | `(6.5, 27.0)` / `(11.5, 27.0)` | 3-tile Tornado radius pulls Hog Rider / Miner / Goblin Barrel directly onto King Tower. |
| **Anti-Spell Back Corner** | `(2.0, 30.0)` / `(16.0, 30.0)` | Safe starting-play cycle without giving opponent free Fireball/Poison tower value. |
| **Pocket Placement** *(1 tower down)* | `(9.0, 12.5)` | Drops troops directly inside opponent's broken-tower half for instant pressure. |

---

## 3. Game Modes & How Voice Strategy Adapts

| Mode | Elixir Speed | Core Rules | RoyaleVoice Tactical Adaptation |
| :--- | :--- | :--- | :--- |
| **1v1 Trophy Road / Path of Legends** | `1×` (0:00–2:00) → `2×` (2:00–3:00) → `3×` (OT 4:00+) | Standard crown-tower PvP; Path of Legends caps card levels by League. | Standard Smart Elixir Queue + conservative elixir trades early, aggressive combos in `2×`. |
| **2v2** | `0.85×` per player | 2 teammates share arena & defenses. | Emphasize `"defend left/right"` and spell callouts (`"fireball"`, `"arrows"`) to avoid double-committing with partner. |
| **Triple Elixir (`3×`)** | `3×` from `0:00` | Rapid elixir flood; heavy beatdown & fast spell cycle. | Lower queue wait thresholds; favor multi-step combo chains (`"valkyrie middle and then fireball right bridge"`). |
| **Sudden Death** | `1×` → `2×` → `3×` | **First tower destroyed wins immediately.** | Prioritize `"defend"` & building pulls above greedy opposite-lane pushes. |
| **Ramp Up** | `1×` → `2×` → `3×` every 60s | Speeds up every minute. | Auto-adjusts `elixir_rate` tracker at 60s and 120s. |
| **Rage Battle** | Permanent Rage | +35% troop movement & attack speed everywhere. | Shave reaction-window delays; prioritize instant spells (`Zap`, `The Log`, `Arrows`) and `"defend"` hotkeys. |
| **Draft Mode** | Standard | Unfamiliar/random decks picked before battle. | OpenCV 4-card hand template matcher (`120` templates!) shines here—adapts to *any* drafted deck automatically without hardcoding! |

---

## 4. Card Types, Champions, Evolutions & Tower Troops
- **Standard Troops, Buildings & Spells:** 120 cards spanning 1–9 Elixir (`Mirror` = `last_card + 1`).
- **Tower Troops (Passive 5th Slot):** `Tower Princess` (balanced), `Cannoneer` (high single-target DPS, weak vs swarms), `Dagger Duchess` (burst magazine, weak vs sustained tanks), `Royal Chef` (cooks level-up pancakes).
- **Champions (8 Cards with Active Abilities):** `Little Prince` (3), `Mighty Miner` (4), `Skeleton King` (4), `Golden Knight` (4), `Archer Queen` (5), `Monk` (5), `Goblinstein` (5), `Boss Bandit` (6). *Voice hook: `"ability"` taps the Champion ability button!*
- **Card Evolutions (20+ Cards):** Cycle every 1–2 plays (`Evo Knight`, `Evo Firecracker`, `Evo Valkyrie`, `Evo Skeletons`, `Evo Mega Knight`, `Evo P.E.K.K.A`, `Evo Cannon`, `Evo Tesla`, etc.) with boosted stats/effects.

---

## 5. Archetype Counter Matrix & Win-Con Counter Table

### Archetype Triangle Summary
- **Beatdown** (*Golem, Lava Hound, Giant, E-Giant*) beats **Bait & Siege**, loses to **Cycle & Control**.
- **Cycle** (*Hog 2.6, Miner WB*) beats **Beatdown, Control & Bridge Spam**, loses to **Bait & Siege**.
- **Control** (*Miner Poison, SplashYard*) beats **Beatdown, Bait & Siege**, loses to **Cycle & Bridge Spam**.
- **Bait** (*Log Bait*) beats **Cycle & Siege**, loses to **Beatdown & Control**.
- **Siege** (*X-Bow, Mortar*) beats **Cycle**, loses to **Beatdown, Bait & Bridge Spam**.
- **Bridge Spam** (*PEKKA BS*) beats **Control, Bait & Siege**, loses to **Cycle**.

### Top Enemy Threats → Best Counters
- **Hog Rider:** `Cannon` (4-3/3-3), `Tesla`, `Tornado` (King activation), `Mini P.E.K.K.A`, `Skeleton Army` / `Goblin Gang`.
- **Goblin Barrel:** `The Log` / `Barbarian Barrel` (center tower), `Arrows`, `Firecracker` / `Valkyrie` (back-tile splash).
- **Balloon / Lava Hound:** `Musketeer`, `Electro Wizard`, `Tesla`, `Inferno Tower`, `Executioner`, `Fireball` + `Zap` / `Ice Spirit`.
- **Mega Knight:** `P.E.K.K.A`, `Mini P.E.K.K.A`, `Knight` + Princess Tower, `Valkyrie` (center pull), `Inferno Tower`.
- **X-Bow / Mortar:** `Giant` / `Hog Rider` / `Earthquake` / `Fireball` + tank in front.
- **Swarms (Skarmy / Minion Horde / Goblin Gang):** `The Log`, `Arrows`, `Zap`, `Valkyrie`, `Firecracker`, `Baby Dragon`.

---

## 6. Open-Source Technical References Researched
- **`RoyaleAPI/cr-api-data` & `RoyaleAPI/cr-api-assets`**: Official structured card JSONs, stats, game modes, and card icon PNGs (downloaded locally).
- **`wty-yy/katacr`**: Demonstrates `scrcpy`/frame-grab + YOLOv8 arena troop detection + hand card classification on the 18×32 grid.
- **`Pbatch/ClashRoyaleBuildABot`**: Modular ADB screen-capture + action-dispatch bot architecture.
