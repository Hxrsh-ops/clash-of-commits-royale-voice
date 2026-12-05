from backend.core.incremental_parser import IncrementalCommandParser
from backend.core.voice_stream import AlwaysOnVoiceEngine, _speech_threshold


def test_negated_deployment_does_not_tap():
    parser = IncrementalCommandParser()
    assert parser.feed_partial("don't deploy giant left bridge", is_final=True) == []


def test_unspecified_bridge_side_asks_instead_of_tapping_a_random_lane():
    parser = IncrementalCommandParser()
    clauses = parser.feed_partial("deploy giant at the bridge", is_final=True)
    assert len(clauses) == 1
    assert clauses[0].kind == "clarify"
    assert clauses[0].intent == "bridge_side"


def test_vague_deck_change_asks_which_slot():
    parser = IncrementalCommandParser()
    clauses = parser.feed_partial("change my deck", is_final=True)
    assert len(clauses) == 1
    assert clauses[0].kind == "clarify"
    assert clauses[0].intent == "deck_slot"


def test_specific_deck_change_selects_requested_slot():
    parser = IncrementalCommandParser()
    clauses = parser.feed_partial("change my deck to deck two", is_final=True)
    assert len(clauses) == 1
    assert clauses[0].kind == "nav"
    assert clauses[0].intent == "nav_deck_2"


def test_same_command_can_be_repeated_in_a_new_utterance():
    parser = IncrementalCommandParser()
    first = parser.feed_partial("defend left", is_final=True)
    second = parser.feed_partial("defend left", is_final=True)
    assert len(first) == len(second) == 1


def test_mic_gate_is_sensitive_and_bounded_under_room_noise():
    quiet_gate = _speech_threshold(0.001)
    noisy_gate = _speech_threshold(0.03)
    assert 0 < quiet_gate < noisy_gate <= 0.022


def test_audio_open_retries_wasapi_after_selected_mme_driver_failure():
    class FakeStream:
        def __init__(self, device, **_kwargs):
            self.device = device

        def start(self):
            if self.device == 1:
                raise OSError("MME error 6: no driver")

        def stop(self):
            pass

        def close(self):
            pass

        def read(self, frames):
            return bytes(frames * 2), False

    class FakeSoundDevice:
        @staticmethod
        def query_devices():
            return [
                {"name": "Other output", "hostapi": 0, "max_input_channels": 0, "default_samplerate": 44100},
                {"name": "Broken headset alias", "hostapi": 0, "max_input_channels": 1, "default_samplerate": 44100},
                {"name": "Microphone Array", "hostapi": 1, "max_input_channels": 1, "default_samplerate": 48000},
            ]

        @staticmethod
        def query_hostapis():
            return [
                {"name": "MME", "default_input_device": 1},
                {"name": "Windows WASAPI", "default_input_device": 2},
            ]

        @staticmethod
        def RawInputStream(device, **kwargs):
            return FakeStream(device, **kwargs)

    engine = AlwaysOnVoiceEngine(lambda *_: None)
    engine.device_index = 1
    stream, rate, _block = engine._open_stream(FakeSoundDevice)
    assert rate == 16000
    assert engine.active_device_index == 2
    assert "Microphone Array" in engine.last_notice
    with stream as mic:
        assert len(mic.read(800)[0]) == 1600
