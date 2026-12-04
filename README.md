# LEXI — Voice-to-Action Clash Royale Controller (PS-AI-01)

LEXI lets a player play Clash Royale hands-free with natural voice callouts such as
**"Valk middle, then Fireball right bridge"** or **"deck two"**. Speech is recognised
fully offline on the laptop, validated against a strict command dictionary, checked
against the live game state (hand and elixir), and turned into phone input.

Project page: https://adheepsatish.github.io/LEXI/

## Run

```powershell
pip install -r requirements.txt
# one time: offline speech model (~40 MB) into models/vosk
python scripts/download_models.py      # or see docs/setup.md
python main.py --dashboard             # open http://127.0.0.1:8000
```

In the dashboard, type a command or click **Enable microphone** and speak.
`python main.py` runs a headless mock integration; `python -m pytest tests -q` runs the tests.
Voice alone: `python -m voice.voice_service`.

## How it works

```
Microphone -> Vosk (offline, game-word grammar) -> command dictionary parser
           -> ordered Commands  -> CommandQueue -> Controller -> input adapter -> phone
           -> UI actions        -> UI executor  ------------------------------^
Screen (scrcpy) -> vision -> latest GameState (hand, elixir) -> Controller validation
Controller / voice events -> FastAPI + WebSocket -> dashboard
```

| Module | Folder | Owner |
|---|---|---|
| Voice recognition and parsing | `voice/`, `data/*_aliases.json`, `data/command_grammar.json`, `data/ui_actions.json` | Member 1 |
| Screen capture and game state | `vision/` | Member 2 |
| Controller, queue, validation, ADB adapters | `controller/`, `core/` | Member 3 |
| Dashboard, API, overlay | `api_server.py`, `frontend/public/`, `ui/` | Member 4 |

Shared contracts are in `core/schemas.py`. Design brief: [Lexi.md](Lexi.md).

## Voice commands

- **Deploy:** `<card> <area>`, chained with "then" / "and": "hog left then zap right tower".
  Cards: valkyrie/valk, fireball, hog rider/hog, musketeer/musk, the log/log,
  skeletons/skelly, ice spirit, cannon, and more. Areas: middle, left/right bridge,
  left/right back, behind king, left/right tower.
- **Game UI:** battle, training camp, shop, cards, clan, events, deck N, chest N,
  open chest, collect, upgrade, ok, play again, back, close, emote N, scroll …
- **Control:** pause / cancel / stop (clears pending actions), resume.
- Anything that doesn't match a command pattern ("middle valk", "valk hog middle",
  chatter) is ignored with a reason, never executed.

Full list: [docs/supported_commands.md](docs/supported_commands.md).

## Status

| Part | State |
|---|---|
| Offline voice, command dictionary, UI commands | Working; unit- and integration-tested |
| Controller (queue, elixir/hand validation, verification, pause) | Working against simulated state |
| Dashboard and API | Working locally |
| Vision from the live phone | In progress — simulated hand/elixir in the main app |
| ADB input for cards and menu buttons | Implemented, disabled until calibrated on the demo phone |

`backend/` contains an alternative LEXI backend (streaming mirror, heuristics vision,
coach) developed in parallel; `legacy/` holds earlier prototypes.

Speech and vision run locally after setup; the game itself still needs its normal
network connection. Automated input may carry account risk — use a test account.
