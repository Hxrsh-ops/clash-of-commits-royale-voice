"""Voice/typed UI (menu) commands flow through the main Lexi app (api_server.py)."""
import pytest
from fastapi.testclient import TestClient

from api_server import app, run_ui
from controller.adb_executor import AdbExecutor, PhoneCalibration
from controller.ui_executor import AdbUiExecutor, MockUiExecutor
from voice.parser import UiCommand, parse_actions


def history(client):
    return client.get("/api/state").json()["history"]


def test_typed_ui_command_is_executed_and_shown():
    with TestClient(app) as client:
        r = client.post("/api/command/text", json={"text": "deck two"})
        assert r.status_code == 200
        assert [(u["action"], u["number"], u["status"]) for u in r.json()["ui"]] == [
            ("select_deck", 2, "dispatched")]
        assert app.state.ui_executor.actions == [("select_deck", 2)]
        item = history(client)[-1]
        assert (item["card_name"], item["zone"], item["status"]) == ("UI select_deck", "2", "dispatched")


def test_mixed_typed_sentence_plays_card_and_ui():
    with TestClient(app) as client:
        r = client.post("/api/command/text", json={"text": "valk middle then emote one"})
        assert r.status_code == 200
        body = r.json()
        assert len(body["ids"]) == 1 and body["ui"][0]["action"] == "emote"


def test_nonsense_typed_sentence_is_refused():
    with TestClient(app) as client:
        r = client.post("/api/command/text", json={"text": "bro pass the charger"})
        assert r.status_code == 422 and "unknown words" in r.json()["detail"]


def test_ui_command_rejected_while_paused():
    with TestClient(app) as client:
        client.post("/api/pause")
        assert client.post("/api/command/text", json={"text": "open shop"}).status_code == 409
        assert run_ui(parse_actions("open shop")[0]) == "rejected"
        assert history(client)[-1]["reason"] == "Controller paused"
        client.post("/api/resume")


def test_voice_service_is_wired_to_ui_executor(monkeypatch):
    import api_server
    seen = {}

    class FakeVoice:
        def __init__(self, commands, stop, **kw):
            seen.update(kw)
            import threading
            self.ready, self.error = threading.Event(), None
            self.ready.set()
        def start(self): pass
        def is_alive(self): return True

    monkeypatch.setattr(api_server, "VoiceService", FakeVoice)
    with TestClient(app) as client:
        assert client.post("/api/start").status_code == 200
        assert seen["on_ui_command"] is run_ui
        app.state.voice = None


def _adb_ui(buttons):
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        return type("R", (), {"stdout": ""})()
    cal = PhoneCalibration("serial", (1080, 2400), 0, ((.2, .9),) * 4, (0, 0, 1, .8))
    return AdbUiExecutor(AdbExecutor(cal, run), buttons), calls


def test_adb_ui_refuses_uncalibrated_buttons():
    ex, calls = _adb_ui({"tab_shop": None, "select_deck": [None] * 5})
    for text in ("open shop", "deck two"):
        with pytest.raises(ValueError, match="not calibrated"):
            ex.execute(parse_actions(text)[0])
    assert calls == []


def test_adb_ui_taps_calibrated_points():
    ex, calls = _adb_ui({"tab_shop": [0.1, 0.95], "select_deck": [[0.1, 0.2], [0.3, 0.2]],
                         "select_chest": [[0.2, 0.7], [0.4, 0.7]], "open_chest": None})
    ex.execute(parse_actions("open shop")[0])
    ex.execute(parse_actions("deck two")[0])
    ex.execute(parse_actions("open chest two")[0])
    taps = [c[-2:] for c in calls]
    assert taps == [["108", "2279"], ["324", "480"], ["432", "1679"]]
    with pytest.raises(ValueError, match="no button for number"):
        ex.execute(UiCommand("select_deck", 5, 0.0))


def test_mock_ui_executor_records():
    ex = MockUiExecutor()
    assert ex.execute(UiCommand("ok", None, 0.0)) == "Simulated tap: ok"
    assert ex.actions == [("ok", None)]


def test_every_ui_action_has_a_button_entry():
    import json
    from config import DATA_DIR
    actions = json.loads((DATA_DIR / "ui_actions.json").read_text())["actions"]
    buttons = json.loads((DATA_DIR / "ui_buttons.json").read_text())["buttons"]
    assert set(actions) == set(buttons)
