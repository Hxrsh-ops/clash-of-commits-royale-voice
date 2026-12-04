# Voice: supported commands and contract (Member 1)

Voice converts spoken phrases into `Command` dataclasses; the controller never parses text.

Pattern: `<card> <location>` in any order, with optional filler words
(drop, play, put, the, in, on, at, please, ...). Chain instructions with
`then` / `and` / `next`; order is preserved.

Example: "Valk middle, then Fireball right bridge"
-> `valkyrie @ middle` (order 1), `fireball @ right_bridge` (order 2)

## Cards (data/card_aliases.json, flat `{"phrase": "card_id"}`)

| Card id | Say |
|---|---|
| valkyrie | valkyrie, valk |
| fireball | fireball, fire ball |
| hog_rider | hog rider, hog |
| musketeer | musketeer, musk, musket |
| knight | knight |
| arrows | arrows |
| skeletons | skeletons, skeleton, skelly |
| giant | giant |
| the_log | the log, log |
| mini_pekka | mini pekka, mini |
| zap | zap |
| minions | minions |

Edit this file to match the team's final eight-card deck.

## Locations (data/location_aliases.json) — controller maps these ids to positions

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

## Control words (not Commands, highest priority)

| Say | Action |
|---|---|
| pause, cancel, stop | `CommandQueue.pause()`: clears pending plays, rejects new ones. Any play in the same utterance is dropped. |
| resume | `CommandQueue.resume()` |

## Behaviour

- **Commit once:** each instruction is submitted once, as soon as its card and
  location are certain on partial speech. "valk left" waits, because it could
  still become "left back". Final results never resubmit it.
- **Ambiguity is rejected, not guessed:** two different cards ("valk hog middle")
  or two locations ("valk middle left") in one clause -> `rejected` event, other
  clauses in the sentence still play.
- **Conservative fuzzy matching:** only words of 6+ letters, similarity >= 85, and
  no correction when two different words are nearly as close. Common accent slips
  are mapped explicitly ("walk" -> valk, "hug" -> hog, "night" -> knight).
- **Silence / chatter:** empty or `[unk]` results and sentences without a card and
  location produce no commands.
- **Repeats:** a stutter ("valk valk middle") is one command; a repeated instruction
  ("skelly middle then skelly middle") is two.

## Output contract

### Command queue (core/schemas.py, controller/command_queue.py — unchanged)

Each instruction: `CommandQueue.submit(Command(card, location, timestamp, confidence))`

- `timestamp` = `speech_end_s` = `time.monotonic()` of the audio chunk that completed
  the instruction (includes Vosk's endpoint delay when it fires on a final result).
- `confidence` = Vosk average word confidence on final results, `None` on partials.
- Queue order = spoken order.

### Events for dashboard / overlay (`VoiceService(on_event=...)`)

```json
{"type":"transcript","text":"valk middle","final":false,"t_s":100.0}
{"type":"command","id":"b1-1","batch":"b1","order":1,"card":"valkyrie","location":"middle","speech_end_s":100.0,"confidence":null,"accepted":true}
{"type":"command","id":"b1-2","batch":"b1","order":2,"card":"fireball","location":"right_bridge","speech_end_s":100.4,"confidence":0.91,"accepted":true}
{"type":"rejected","batch":"b2","text":"valk hog middle","reason":"ambiguous card","t_s":103.2}
{"type":"control","action":"pause","t_s":105.0}
```

`accepted` is false when the queue refused it (paused, full or duplicate).
A failing event consumer is logged and never stalls the voice worker.

### Proposed schema extension (needs Member 3's agreement)

The brief's result messages reference a command `id`. To link controller results
back to voice commands, add optional fields to `Command` in `core/schemas.py`:

```python
id: str | None = None      # "b1-2"
batch: str | None = None   # utterance id, "b1"
order: int | None = None   # 1-based position in the utterance
```

`voice.parser.make_command` already fills any of these fields the schema defines,
so no voice change is needed once they are added.

## Testing

```
python -m pytest tests/test_voice.py tests/test_voice_recorded.py -q --noconftest
python -m voice.voice_service                       # live microphone test
python scripts/record_voice_sample.py valk_mid_fireball_right --expect valkyrie:middle fireball:right_bridge
python scripts/replay_voice.py tests/fixtures/voice/valk_mid_fireball_right.wav
```

`tests/test_voice_recorded.py` replays every `tests/fixtures/voice/*.wav` against its
`.json` expectations; it is skipped until the Vosk model is in `models/vosk/`.
Record samples with different speakers/accents and with game audio playing.

Every alias word must exist in the Vosk model's vocabulary, or Vosk silently ignores it.
Check after editing the alias files:

```
python -c "import json;from vosk import Model,KaldiRecognizer,SetLogLevel;from voice.parser import _load;from voice.recognizer import build_grammar;SetLogLevel(0);KaldiRecognizer(Model('models/vosk'),16000,json.dumps(build_grammar(_load('card_aliases.json'),_load('location_aliases.json'))))"
```

Any `Ignoring word missing in vocabulary` warning names a word to replace
(e.g. "skellies" and "peka" are not in vosk-model-small-en-us-0.15; "skelly" and "pekka" are).
