"""Run recorded speech through Vosk + the parser, exactly like the live worker.

    python scripts/replay_voice.py tests/fixtures/voice/valk_mid_fireball_right.wav

Prints transcripts, the ordered commands and when each fired (audio seconds).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice.parser import CommandParser, UiCommand, _load  # noqa: E402
from voice.recognizer import Recognizer, build_grammar, wav_chunks  # noqa: E402
from voice.voice_service import DEFAULT_MODEL  # noqa: E402


def replay(wav: Path, model: Path = DEFAULT_MODEL, verbose: bool = True) -> list[tuple]:
    """Return [(card, location, audio_time_s)] in spoken order."""
    cards, locations = _load("card_aliases.json"), _load("location_aliases.json")
    parser = CommandParser(cards, locations)
    rec = Recognizer(model, build_grammar(cards, locations))
    out = []
    t = 0.0
    for chunk, t in wav_chunks(wav):
        res = rec.feed(chunk)
        if res is None:
            continue
        if verbose:
            print(f"{t:6.2f}s {'FINAL ' if res.is_final else '  ... '}{res.text}")
        parsed = parser.parse(res.text, res.is_final, timestamp=t, confidence=res.confidence)
        out += [(c.card, c.location, t) for c in parsed.commands]
        if verbose:
            for a in parsed.actions:
                if isinstance(a, UiCommand):
                    print(f"  -> UI {a.action}{'' if a.number is None else ' ' + str(a.number)}"
                          f"  (fired at {t:.2f}s of audio)")
            for r in parsed.rejected:
                print(f"  !! ignored '{r.text}': {r.reason}")
        if res.is_final:
            parser.reset()
    res = rec.flush()
    if res.text:
        if verbose:
            print(f"{t:6.2f}s FINAL {res.text}")
        out += [(c.card, c.location, t) for c in parser.parse(res.text, True, timestamp=t).commands]
    if verbose:
        for card, loc, at in out:
            print(f"  -> {card} @ {loc}  (fired at {at:.2f}s of audio)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("wav", type=Path)
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    a = ap.parse_args()
    replay(a.wav, a.model)
