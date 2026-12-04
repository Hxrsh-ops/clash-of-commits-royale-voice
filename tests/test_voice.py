"""Parser tests: text in, commands out. No microphone or model needed."""
import pytest

from voice.parser import CommandParser


@pytest.fixture
def parser():
    return CommandParser()


def final(parser, text):
    parser.reset()
    r = parser.parse(text, is_final=True)
    return [(c.card, c.location) for c in r.commands]


@pytest.mark.parametrize("text, expected", [
    ("drop valkyrie in the middle then fireball the right bridge",
     [("valkyrie", "middle"), ("fireball", "right_bridge")]),
    ("valkyrie mid", [("valkyrie", "middle")]),
    ("hog rider left", [("hog_rider", "left_bridge")]),
    ("hog rider right bridge", [("hog_rider", "right_bridge")]),
    ("fireball right bridge", [("fireball", "right_bridge")]),
    ("knight behind king", [("knight", "behind_king")]),
    ("musketeer back left", [("musketeer", "left_back")]),
    ("musketeer left back", [("musketeer", "left_back")]),
    ("arrows left tower", [("arrows", "left_tower")]),
    ("fireball enemy right tower", [("fireball", "right_tower")]),
    ("the log left lane", [("the_log", "left_bridge")]),
    ("the log right", [("the_log", "right_bridge")]),
    ("mini pekka right bridge", [("mini_pekka", "right_bridge")]),
    ("giant behind king tower", [("giant", "behind_king")]),
    ("skeletons center", [("skeletons", "middle")]),
    ("valkyrie behind left tower", [("valkyrie", "left_back")]),
    ("hog rider left and zap right tower", [("hog_rider", "left_bridge"), ("zap", "right_tower")]),
    ("valkyrie middle then hog rider left then fireball right tower",
     [("valkyrie", "middle"), ("hog_rider", "left_bridge"), ("fireball", "right_tower")]),
    ("middle valkyrie", [("valkyrie", "middle")]),               # reversed order
    ("play the valkyrie on the middle please", [("valkyrie", "middle")]),
    ("fire ball right bridge", [("fireball", "right_bridge")]),     # split word
    ("knight middle", [("knight", "middle")]),
    ("night middle", [("knight", "middle")]),                    # mishear
    ("valkyries middle", [("valkyrie", "middle")]),               # plural slip
    ("valkyre middle", [("valkyrie", "middle")]),                 # fuzzy near-miss
    ("musketter right back", [("musketeer", "right_back")]),      # fuzzy near-miss
    ("musketeers right back", [("musketeer", "right_back")]),     # fuzzy plural
    ("hello there", []),
    ("valkyrie", []),                                             # no location
    ("middle", []),                                               # no card
])
def test_final_parses(parser, text, expected):
    assert final(parser, text) == expected


def test_scenario_output_shape(parser):
    from core.schemas import Command
    r = parser.parse("Drop Valkyrie in the middle, then Fireball the right bridge.",
                     is_final=True, timestamp=12.5, confidence=0.9)
    assert r.commands == [Command("valkyrie", "middle", 12.5, 0.9),
                          Command("fireball", "right_bridge", 12.5, 0.9)]


def test_default_timestamp_is_monotonic(parser):
    import time
    before = time.monotonic()
    cmd = parser.parse("knight middle", is_final=True).commands[0]
    assert before <= cmd.timestamp <= time.monotonic()


def test_parse_commands_helper():
    from voice.parser import parse_commands
    cmds = parse_commands("hog rider left")
    assert [(c.card, c.location) for c in cmds] == [("hog_rider", "left_bridge")]


def test_partial_waits_for_ambiguous_location(parser):
    assert parser.parse("valkyrie left", is_final=False).commands == []      # could be "left back"
    r = parser.parse("valkyrie left back", is_final=False)
    assert [(c.card, c.location) for c in r.commands] == [("valkyrie", "left_back")]


def test_partial_fires_early_when_unambiguous(parser):
    r = parser.parse("valkyrie middle", is_final=False)
    assert [(c.card, c.location) for c in r.commands] == [("valkyrie", "middle")]


def test_no_duplicate_between_partial_and_final(parser):
    first = parser.parse("valkyrie middle", is_final=False).commands
    second = parser.parse("valkyrie middle then fireball right", is_final=False).commands
    third = parser.parse("valkyrie middle then fireball right bridge", is_final=True).commands
    assert [c.card for c in first] == ["valkyrie"]
    assert second == []                                   # "right" may still grow
    assert [(c.card, c.location) for c in third] == [("fireball", "right_bridge")]


def test_earlier_segment_fires_once_later_segment_open(parser):
    r = parser.parse("hog rider left then", is_final=False)
    assert [(c.card, c.location) for c in r.commands] == [("hog_rider", "left_bridge")]


def test_reset_allows_same_command_next_utterance(parser):
    parser.parse("valkyrie middle", is_final=True)
    parser.reset()
    assert len(parser.parse("valkyrie middle", is_final=True).commands) == 1


@pytest.mark.parametrize("text, control", [
    ("cancel", "pause"), ("stop", "pause"), ("stop everything", "pause"), ("resume", "resume")])
def test_controls(parser, text, control):
    parser.reset()
    r = parser.parse(text, is_final=True)
    assert r.control == control and r.commands == []


def test_control_fires_once_per_utterance(parser):
    assert parser.parse("cancel", is_final=False).control == "pause"
    assert parser.parse("cancel", is_final=True).control is None


def test_parse_speed(parser):
    import time
    t = time.perf_counter()
    for _ in range(1000):
        parser.reset()
        parser.parse("drop valkyrie in the middle then fireball the right bridge", True)
    per_call_ms = (time.perf_counter() - t)
    assert per_call_ms < 10        # 1000 calls total under 10 s -> < 10 ms each


class _FakeMic:
    def __init__(self, **kw):
        self.n = 0

    def read(self, timeout=0.2):
        self.n += 1
        return (b"\0" * 1600, 100.0 + self.n)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def _run_service(monkeypatch, script):
    import threading
    from controller.command_queue import CommandQueue
    from voice import voice_service

    stop = threading.Event()

    class FakeRec:
        def __init__(self, *a, **kw):
            self.it = iter(script)

        def feed(self, chunk):
            r = next(self.it, None)
            if r is None:
                stop.set()
            return r

    monkeypatch.setattr(voice_service, "Microphone", _FakeMic)
    monkeypatch.setattr(voice_service, "Recognizer", FakeRec)
    queue, transcripts = CommandQueue(), []
    svc = voice_service.VoiceService(queue, stop,
                                     on_transcript=lambda t, f, ts: transcripts.append((t, f)))
    svc.start()
    svc.join(timeout=2)
    return queue, transcripts


def _drain(queue):
    from queue import Empty
    out = []
    while True:
        try:
            out.append(queue.get(timeout=0.01))
        except Empty:
            return out


def test_voice_service_submits_to_command_queue(monkeypatch):
    from voice.recognizer import RecognitionResult
    script = [RecognitionResult("valkyrie", False), RecognitionResult("valkyrie middle", False),
              RecognitionResult("valkyrie middle then fireball right", False),
              RecognitionResult("valkyrie middle then fireball right bridge", True, 0.92)]
    queue, transcripts = _run_service(monkeypatch, script)
    got = _drain(queue)
    assert [(c.card, c.location) for c in got] == [("valkyrie", "middle"),
                                                   ("fireball", "right_bridge")]
    assert got[0].timestamp < got[1].timestamp          # audio capture times
    assert got[1].confidence == 0.92
    assert transcripts[-1] == ("valkyrie middle then fireball right bridge", True)


def test_voice_cancel_pauses_and_clears_queue(monkeypatch):
    from voice.recognizer import RecognitionResult
    script = [RecognitionResult("knight middle", True, 0.9), RecognitionResult("cancel", True),
              RecognitionResult("giant left", True, 0.9)]
    queue, _ = _run_service(monkeypatch, script)
    assert queue.paused is True
    assert _drain(queue) == []                          # knight cleared, giant rejected


def test_publish_mock_commands():
    from controller.command_queue import CommandQueue
    from voice.voice_service import publish_mock_commands
    q = CommandQueue()
    publish_mock_commands(q)
    got = _drain(q)
    assert [(c.card, c.location) for c in got] == [("valkyrie", "middle"),
                                                   ("fireball", "right_bridge")]


@pytest.mark.parametrize("text", [
    "valk middle", "hog left", "musk right back", "log right", "mini right bridge",
    "fire right bridge", "skellies middle", "musket left", "arrow left tower"])
def test_nicknames_rejected(parser, text):
    assert final(parser, text) == []
