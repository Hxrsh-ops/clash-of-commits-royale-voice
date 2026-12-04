from types import SimpleNamespace

from fastapi.testclient import TestClient

from api_server import app
from controller.adb_executor import AdbExecutor, PhoneCalibration
from core.schemas import Card


def test_dashboard_handoff_and_reconnect():
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert "controller-demo" in client.get("/controller-demo.js").text
        with client.websocket_connect("/ws/events") as ws:
            assert ws.receive_json()["state"]["elixir"] == 6
            response = client.post("/api/command/text", json={"text": "Valk middle, then Fireball right bridge"})
            ids = response.json()["ids"]
            for _ in range(4):
                message = ws.receive_json()
                if len(message["history"]) >= 3:
                    break
            events = message["history"]
            assert [(e["command_id"], e["status"]) for e in events] == [
                (ids[0], "dispatched"), (ids[0], "confirmed"), (ids[1], "rejected")]
            assert events[-1]["reason"] == "Insufficient elixir"
            assert message["state"]["elixir"] == 2
            assert len(app.state.controller.executor.actions) == 1
        with client.websocket_connect("/ws/events") as ws:
            assert ws.receive_json()["history"] == events
        client.post("/api/pause")
        assert client.post("/api/command/text", json={"text":"Valk middle"}).status_code == 409
        client.post("/api/resume")
        assert not client.get("/api/state").json()["state"]["paused"]


def test_rotated_device_taps_use_phone_pixels():
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        output = "Physical size: 501x1001" if "size" in args else "SurfaceOrientation: 1"
        return SimpleNamespace(stdout=output)
    calibration = PhoneCalibration("test", (501, 1001), 1, ((.2, .9),)*4, (.1, .1, .9, .7))
    AdbExecutor(calibration, run).dispatch(Card("valkyrie", 1, 4), (.5, .5))
    assert [args[-2:] for args in calls if "tap" in args] == [["200","450"], ["500","200"]]


def test_dashboard_voice_to_controller(monkeypatch):
    from queue import Queue, Empty
    from time import monotonic
    from voice import voice_service
    from voice.recognizer import RecognitionResult

    chunks = Queue()

    class Microphone:
        def __init__(self, device=None): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, timeout):
            try:
                return chunks.get(timeout=timeout), monotonic()
            except Empty:
                return None

    class Recognizer:
        def __init__(self, *args): pass
        def feed(self, chunk):
            return RecognitionResult(chunk, True, 0.9)

    monkeypatch.setattr(voice_service, "Microphone", Microphone)
    monkeypatch.setattr(voice_service, "Recognizer", Recognizer)
    with TestClient(app) as client:
        assert client.post("/api/start").json() == {"listening": True}
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json()["state"]["listening"]
            chunks.put("valk mid then fireball right bridge")
            while True:
                msg = ws.receive_json()
                if len(msg["history"]) == 3:
                    break
            submitted = [e["id"] for e in msg["state"]["voice_events"] if e["type"] == "command"]
            assert [e["command_id"] for e in msg["history"]] == [submitted[0], submitted[0], submitted[1]]
            assert msg["history"][-1]["reason"] == "Insufficient elixir"
        assert client.post("/api/stop").json() == {"listening": False, "paused": True}
