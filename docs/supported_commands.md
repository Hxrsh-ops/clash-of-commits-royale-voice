# Supported Voice Commands

Voice converts spoken phrases into `Command` dataclasses; the controller never parses text.

Pattern: `<card> <location>` in any order, with optional filler words
(drop, play, put, the, in, on, at, ...). Chain commands with `then` / `and` / `next`.

Example: "Drop Valkyrie in the middle, then Fireball the right bridge"
-> `valkyrie @ middle`, `fireball @ right_bridge`

## Cards (data/card_aliases.json, flat `{"phrase": "card_id"}`) — full names only

Nicknames ("valk", "hog", "musk", "log", "mini") are NOT accepted.

| Card id | Say |
|---|---|
| valkyrie | valkyrie |
| fireball | fireball |
| hog_rider | hog rider |
| musketeer | musketeer |
| knight | knight |
| arrows | arrows |
| skeletons | skeletons |
| giant | giant |
| the_log | the log |
| mini_pekka | mini pekka |
| zap | zap |
| minions | minions |

## Locations (data/location_aliases.json, flat `{"phrase": "location_id"}`) — controller maps these ids to coordinates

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

## Control words (not Commands)

| Say | Action |
|---|---|
| cancel, stop, pause | calls `CommandQueue.pause()`: clears pending commands, rejects new ones |
| resume | calls `CommandQueue.resume()` |

## Behaviour notes

- Commands fire on partial speech as soon as card + location are certain.
  "valkyrie left" waits, because it could still become "left back".
- Each command fires once per utterance (no duplicates from partial + final results).
- Close mis-recognitions of a full name are corrected ("valkyre" -> valkyrie,
  "valkyries" -> valkyrie), but short words are never fuzzed, so nicknames don't sneak in.

## Output contract (core/schemas.py, controller/command_queue.py)

Each recognized command is sent individually with `CommandQueue.submit()`:

```python
Command(card="valkyrie", location="middle", timestamp=<monotonic>, confidence=0.93)
```

- `timestamp` = `time.monotonic()` when the audio chunk that completed the command was
  captured, so controller latency covers recognition + parsing + execution.
- `confidence` = Vosk's average word confidence on final results, `None` on partials.
- Each command is submitted once per utterance; partial results never resubmit it.
- `voice.voice_service.publish_mock_commands(queue)` is kept for `main.py`'s mock run.
