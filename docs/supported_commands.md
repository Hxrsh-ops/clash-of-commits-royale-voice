# Voice: supported commands and contract (Member 1)

Voice converts speech into validated actions; the controller never parses text.
There are two kinds of action:

- **Deploy** a card in battle -> `Command(card, location, ...)` on the `CommandQueue`
- **UI** button/menu action anywhere in the game -> `UiCommand(action, number, ...)`

## The command dictionary (data/command_grammar.json)

Speech is split into clauses on `then` / `and` / `next` / `also` / `after`.
Each word in a clause is classified, fillers are dropped, and the remaining
sequence must **exactly** match one pattern. Anything else is ignored.

| Pattern | Example | Result |
|---|---|---|
| `CARD LOCATION` | "drop valk in the middle" | deploy valkyrie @ middle |
| `UI` | "open shop" | `tab_shop` |
| `UI NUMBER` | "deck two" | `select_deck(2)` |

Ignored (reported as `rejected` events with a reason, never passed on):

| Said | Reason |
|---|---|
| "valk" | `not a command pattern: CARD` (no area) |
| "middle valk" | `not a command pattern: LOCATION CARD` (troop must come first) |
| "valk hog middle" | `not a command pattern: CARD CARD LOCATION` |
| "valk banana middle" / "bro pass the charger" | `unknown words: ...` |
| "valk [unclear] middle" | `unknown words: (unclear)` |
| "deck" | `select_deck needs a number` |

Fillers (ignored inside a clause): drop, play, put, deploy, cast, send, place,
throw, use, the, a, an, in, on, at, to, into, of, it, my, go, please, now,
quickly, open, tap, click, press, select, hit, show, view.
Numbers: one … eight, first … fifth.

To allow another shape (e.g. area before troop), add it to `patterns`, e.g.
`"deploy": ["CARD LOCATION", "LOCATION CARD"]`.

### When a command is passed

A clause is passed **only when it is complete**: its pattern matches and no
further word could still change it into a different valid command.

- "valk middle" -> passed immediately (nothing longer starts with "middle")
- "valk left" -> waits; could still become "left back"
- "battle" -> waits; could become "battle log"
- "deck" -> waits for the number; "open chest" waits in case a number follows
- A clause ended by "then" or by the end of the sentence is decided right away.

The recognizer ends a sentence after a short silence; that only closes the
sentence. Nothing incomplete or invalid is passed because time ran out.
Each clause is passed once per sentence; an invalid clause doesn't block the
valid clauses around it ("banana middle then valk middle" -> only valkyrie).

Unclear noise **around** commands is tolerated ("[unk] valk middle"); unclear
words **inside** a command make it invalid.

## Cards (data/card_aliases.json)

| Card id | Say |
|---|---|
| valkyrie | valkyrie, valk |
| fireball | fireball, fire ball |
| hog_rider | hog rider, hog |
| musketeer | musketeer, musk, musket |
| the_log | the log, log |
| skeletons | skeletons, skeleton, skelly |
| ice_spirit | ice spirit, spirit |
| cannon | cannon |
| knight, giant, arrows, zap, minions | (same word) |
| mini_pekka | mini pekka, mini |

## Locations (data/location_aliases.json)

| Location id | Say |
|---|---|
| middle | middle, mid, center |
| left_bridge | left bridge, left lane, left |
| right_bridge | right bridge, right lane, right |
| left_back | left back, back left, behind left tower |
| right_back | right back, back right, behind right tower |
| behind_king | behind king, behind king tower, back middle |
| left_tower | left tower, enemy left tower, left princess |
| right_tower | right tower, enemy right tower, right princess |

## UI actions (data/ui_actions.json)

| Action id | Say | Number | Screen |
|---|---|---|---|
| start_battle | battle, start battle, start match, find match | – | lobby |
| training_camp | training, training camp, practice | – | lobby |
| party_mode | party, party mode | – | lobby |
| mode_2v2 | two versus two, team battle | – | lobby |
| friendly_battle | friendly battle | – | clan |
| tab_shop / tab_cards / tab_home / tab_clan / tab_events | shop, store / cards, collection / home, lobby, main menu / clan, social / events, tournaments | – | menus |
| select_deck | deck N, switch deck N | required | cards, lobby |
| select_chest | chest N | required | lobby |
| open_chest | open chest, unlock chest, unlock (+ optional N) | optional | lobby |
| collect_reward | collect, claim, collect reward | – | rewards |
| skip | skip | – | rewards |
| upgrade_card / card_info | upgrade, upgrade card / info, card info | – | cards |
| confirm / close / back | yes, confirm / no, close, dismiss / back, go back, return | – | dialogs, menus |
| ok / play_again / leave | ok, okay, done / play again, rematch / leave, exit | – | results |
| emote | emote N | required | match |
| scroll_up/down/left/right | scroll up / down / left / right | – | menus |
| open_settings, open_profile, open_trophy_road, open_quests, open_chat, open_battle_log, open_leaderboard | settings, profile, trophy road, quests / missions, chat, battle log, leaderboard | – | menus |

Purchases (buy, gems, offers) are deliberately **not** voice actions.
"cancel" always means pause (safety); use "close" / "no" for a dialog's cancel button.

## Control words (highest priority, not actions)

| Say | Action |
|---|---|
| pause, cancel, stop | `CommandQueue.pause()`: clears pending plays; anything else in the sentence is dropped |
| resume | `CommandQueue.resume()` |

## Output contract

### Deploys -> `CommandQueue.submit(Command(card, location, timestamp, confidence))`

- `timestamp` = speech end of that instruction (`time.monotonic()` of the audio chunk
  that completed it). `confidence` = Vosk word confidence on final results, else `None`.
- Queue order = spoken order. `Command.id` is generated by `core/schemas.py`.

### UI -> `VoiceService(on_ui_command=callback)` receives `UiCommand`

```python
UiCommand(action="select_deck", number=2, timestamp=..., confidence=..., id="...")
```

Defined in `voice/parser.py`. In the Lexi app (`api_server.py`) both spoken and typed
UI actions go to `run_ui()`, which executes them with the UI executor and adds them to
the dashboard history as `UI <action>` (rejected while paused, like card plays):

- `controller/ui_executor.py`: `MockUiExecutor` (default; records "Simulated tap") and
  `AdbUiExecutor` (taps over ADB, reusing the card adapter's phone calibration).
- `data/ui_buttons.json`: tap position per action as `[x, y]` fractions of the phone
  content; numbered actions (deck, chest, emote) have one point per number. All `null`
  until calibrated on the demo phone. `AdbUiExecutor` refuses any `null` button.
- Still open (Members 2/3): calibrate the positions, check the current screen with
  vision before tapping (`screens` in `data/ui_actions.json`), then switch
  `app.state.ui_executor` to `AdbUiExecutor`.

### Events (`VoiceService(on_event=...)`)

```json
{"type":"transcript","text":"valk middle","final":false,"t_s":100.0}
{"type":"command","id":"<Command.id>","batch":"b1","order":1,"card":"valkyrie","location":"middle","speech_end_s":100.0,"confidence":null,"accepted":true}
{"type":"ui_command","id":"<UiCommand.id>","batch":"b1","order":2,"action":"emote","number":2,"speech_end_s":100.4,"confidence":0.91,"accepted":true}
{"type":"rejected","batch":"b2","text":"valk hog middle","reason":"not a command pattern: CARD CARD LOCATION","t_s":103.2}
{"type":"control","action":"pause","t_s":105.0}
```

`order` counts deploys and UI actions together in spoken order. Transcripts never
contain `[unk]`. A failing event consumer is logged and never stalls voice.

## Vocabulary check

Every word must exist in the Vosk model's vocabulary, or Vosk ignores it.
After editing any data file:

```
python -c "import json;from vosk import Model,KaldiRecognizer,SetLogLevel;from voice.parser import _load;from voice.recognizer import build_grammar;SetLogLevel(0);KaldiRecognizer(Model('models/vosk'),16000,json.dumps(build_grammar(_load('card_aliases.json'),_load('location_aliases.json'))))"
```

Any `Ignoring word missing in vocabulary` warning names a word to replace.

## Testing

```
python -m pytest tests/test_voice.py tests/test_voice_grammar.py tests/test_ui_commands.py tests/test_voice_recorded.py -q
python main.py --dashboard                          # http://127.0.0.1:8000: type or speak commands
python -m voice.voice_service                       # live microphone test
python scripts/record_voice_sample.py valk_mid_fireball_right --expect valkyrie:middle fireball:right_bridge
python scripts/replay_voice.py tests/fixtures/voice/valk_mid_fireball_right.wav
```
