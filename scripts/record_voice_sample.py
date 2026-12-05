"""Record a voice test sample (16 kHz mono WAV) plus its expected commands.

    python scripts/record_voice_sample.py valk_mid_fireball_right \
        --expect valkyrie:middle fireball:right_bridge --seconds 4

Creates tests/fixtures/voice/<name>.wav and <name>.json; tests/test_voice_recorded.py
replays every pair. Recordings stay local unless you choose to commit them.
"""
from __future__ import annotations

import argparse
import json
import wave
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "voice"


def main() -> None:
    import sounddevice as sd

    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--expect", nargs="*", default=[], help="card:location in spoken order")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--device", default=None)
    a = ap.parse_args()

    FIXTURES.mkdir(parents=True, exist_ok=True)
    input(f"Press Enter, then speak for {a.seconds:.0f} s...")
    audio = sd.rec(int(a.seconds * 16000), samplerate=16000, channels=1, dtype="int16",
                   device=a.device)
    sd.wait()
    wav = FIXTURES / f"{a.name}.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(audio.tobytes())
    expected = [dict(zip(("card", "location"), e.split(":"))) for e in a.expect]
    (FIXTURES / f"{a.name}.json").write_text(json.dumps({"expect": expected}, indent=2))
    print(f"Saved {wav} and expected commands {expected}")


if __name__ == "__main__":
    main()
