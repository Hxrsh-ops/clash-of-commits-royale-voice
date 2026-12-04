"""Recorded speech -> ordered commands. Skips unless the Vosk model and samples exist.

Add samples with scripts/record_voice_sample.py (see docs/supported_commands.md).
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "voice"
MODEL = ROOT / "models" / "vosk"
SAMPLES = sorted(FIXTURES.glob("*.wav"))

pytestmark = pytest.mark.skipif(not (MODEL / "am").is_dir() or not SAMPLES,
                                reason="needs models/vosk and tests/fixtures/voice/*.wav")


@pytest.mark.parametrize("wav", SAMPLES, ids=[w.stem for w in SAMPLES])
def test_recorded_sample(wav):
    sys.path.insert(0, str(ROOT / "scripts"))
    from replay_voice import replay
    expected = json.loads(wav.with_suffix(".json").read_text())["expect"]
    got = [{"card": c, "location": l} for c, l, _ in replay(wav, MODEL, verbose=False)]
    assert got == expected
