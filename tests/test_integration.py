"""End-to-end integration tests for the FastAPI voice-to-action pipeline."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app


def test_health_and_state_endpoints() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ready"
        assert "mode" in body

        state_resp = client.get("/api/state")
        assert state_resp.status_code == 200
        payload = state_resp.json()
        assert "state" in payload
        assert "history" in payload
        assert "queue" in payload


def test_text_command_and_stream_demo_pipeline() -> None:
    with TestClient(app) as client:
        client.post("/api/mode", json={"mode": "simulation"})

        resp = client.post(
            "/api/command/text",
            json={
                "text": "deploy valkyrie in the middle and then defend right",
                "is_final": True,
                "bypass_wake": True,
            },
        )
        assert resp.status_code == 200
        events = resp.json()["events"]
        assert len(events) >= 1
        assert events[0]["zone"] in ("middle", "right")

        demo = client.post(
            "/api/command/stream-demo",
            json={
                "text": "deploy hog rider left bridge and then defend right",
                "step_delay_ms": 0,
            },
        )
        assert demo.status_code == 200
        assert "events" in demo.json()


def test_diagnostics_and_threat_injection_endpoints() -> None:
    with TestClient(app) as client:
        diag = client.get("/api/diagnostics/stream")
        assert diag.status_code == 200
        assert "capture_fps" in diag.json()

        threat = client.post("/api/threat/inject", json={"lane": "left", "intensity": 0.85})
        assert threat.status_code == 200

        gmode = client.post("/api/game-mode", json={"game_mode": "double_elixir"})
        assert gmode.status_code == 200
