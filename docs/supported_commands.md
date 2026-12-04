# Supported Voice Commands

Pattern: `<card> <location>` in any order, with optional filler words
(drop, play, put, the, in, on, at, ...). Chain commands with `then` / `and` / `next`.

Example: "Drop Valkyrie in the middle, then Fireball the right bridge"
-> `valkyrie @ middle`, `fireball @ right_bridge`

## Cards (data/card_aliases.json) — full names only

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

## Locations (data/location_aliases.json) — controller maps these ids to coordinates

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

## Control words (not Commands — sent through on_control)

| Say | Action |
|---|---|
| cancel, stop, pause | `pause`: emergency pause, controller clears pending commands |
| resume | `resume` |

## Behaviour notes

- Commands fire on partial speech as soon as card + location are certain.
  "valkyrie left" waits, because it could still become "left back".
- Each command fires once per utterance (no duplicates from partial + final results).
- Close mis-recognitions of a full name are corrected ("valkyre" -> valkyrie,
  "valkyries" -> valkyrie), but short words are never fuzzed, so nicknames don't sneak in.

## Output contract (core/schemas.py)

Each item the voice worker puts on the command queue is a `list[Command]`:

```python
[Command(card="valkyrie", location="middle"), Command(card="fireball", location="right_bridge")]
```

Timing is not inside Command. It is reported through VoiceService callbacks:
`on_commands(list[Command], capture_time)` and `on_metric(name, ms)` with
`recognize_ms`, `parse_ms` and `speech_to_command_ms`.
