"""
Member 4: Queue, cancel, API and latency tests.
Run anytime with: pytest -v
"""

import statistics
import time

import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend.core.models import CalibrationConfig, GameState, HandSlot, ParsedClause
from backend.main import app
from backend.services.queue_manager import ElixirQueueManager


# ---------- fakes so no emulator or phone is needed ----------

class FakeDriver:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def deploy_card(self, slot_idx, tx, ty, calibration, mode="simulation") -> float:
        self.calls.append((slot_idx, tx, ty))
        return 12.0


class FakeVision:
    def __init__(self) -> None:
        self.calibration = CalibrationConfig()
        self.mode = "simulation"
        self.cycled: list[int] = []

    def cycle_card(self, slot_idx: int) -> None:
        self.cycled.append(slot_idx)


def make_state(elixir: float) -> GameState:
    hand = [
        HandSlot(slot=0, card_name="Valkyrie", elixir_cost=4, affordable=True, confidence=1.0),
        HandSlot(slot=1, card_name="Knight", elixir_cost=3, affordable=True, confidence=1.0),
        HandSlot(slot=2, card_name="Fireball", elixir_cost=4, affordable=True, confidence=1.0),
        HandSlot(slot=3, card_name="Skeletons", elixir_cost=1, affordable=True, confidence=1.0),
    ]
    return GameState(elixir=elixir, hand=hand)


def make_clause(card: str, zone: str = "middle", parse_ms: float = 2.0) -> ParsedClause:
    return ParsedClause(
        clause_id=f"t-{card}",
        raw_text=f"deploy {card} {zone}",
        kind="deploy",
        card_name=card,
        zone=zone,
        parse_ms=parse_ms,
    )


@pytest.fixture
def mgr():
    vision = FakeVision()
    driver = FakeDriver()
    return ElixirQueueManager(vision, driver), vision, driver


@pytest.fixture
def client():
    return TestClient(app)


# ---------- elixir queue ----------

def test_deploys_immediately_when_elixir_is_enough(mgr):
    m, vision, driver = mgr
    ev = m.submit_clause(make_clause("Valkyrie"), make_state(10), vision_ms=3.0, asr_ms=90.0)
    assert ev.status == "executed"
    assert ev.slot == 0
    assert len(driver.calls) == 1
    assert vision.cycled == [0]


def test_latency_breakdown_adds_up(mgr):
    m, _, _ = mgr
    ev = m.submit_clause(make_clause("Valkyrie", parse_ms=2.0), make_state(10), vision_ms=3.0, asr_ms=90.0)
    assert ev.latency.exec_ms == pytest.approx(12.0)
    assert ev.latency.total_ms == pytest.approx(90.0 + 2.0 + 3.0 + 12.0, abs=0.05)


def test_queues_when_elixir_is_short(mgr):
    m, _, driver = mgr
    ev = m.submit_clause(make_clause("Valkyrie"), make_state(1), vision_ms=3.0)
    assert ev.status == "queued"
    assert len(m.pending) == 1
    assert driver.calls == []


def test_queued_card_fires_when_elixir_arrives(mgr):
    m, _, driver = mgr
    m.submit_clause(make_clause("Valkyrie"), make_state(1), vision_ms=3.0)
    assert m.tick_queue(make_state(2), vision_ms=3.0) == []
    fired = m.tick_queue(make_state(10), vision_ms=3.0)
    assert len(fired) == 1
    assert fired[0].status == "executed"
    assert fired[0].card_name == "Valkyrie"
    assert m.pending == []
    assert len(driver.calls) == 1


def test_queue_keeps_strict_order(mgr):
    m, _, _ = mgr
    m.submit_clause(make_clause("Valkyrie"), make_state(0), vision_ms=1.0)
    m.submit_clause(make_clause("Knight"), make_state(0), vision_ms=1.0)
    first = m.tick_queue(make_state(10), vision_ms=1.0)
    second = m.tick_queue(make_state(10), vision_ms=1.0)
    assert [e.card_name for e in first + second] == ["Valkyrie", "Knight"]


def test_new_command_waits_behind_existing_queue(mgr):
    m, _, driver = mgr
    m.submit_clause(make_clause("Valkyrie"), make_state(0), vision_ms=1.0)
    ev = m.submit_clause(make_clause("Knight"), make_state(10), vision_ms=1.0)
    assert ev.status == "queued"
    assert driver.calls == []


def test_card_not_in_hand_is_ignored(mgr):
    m, _, driver = mgr
    ev = m.submit_clause(make_clause("Golem"), make_state(10), vision_ms=1.0)
    assert ev.status == "ignored"
    assert driver.calls == []


def test_cancel_clears_the_queue(mgr):
    m, _, _ = mgr
    m.submit_clause(make_clause("Valkyrie"), make_state(0), vision_ms=1.0)
    m.submit_clause(make_clause("Knight"), make_state(0), vision_ms=1.0)
    cancel = ParsedClause(clause_id="c1", raw_text="cancel", kind="control", intent="cancel")
    ev = m.submit_clause(cancel, make_state(0), vision_ms=1.0)
    assert ev.status == "cancelled"
    assert m.pending == []


# ---------- API tests ----------

def test_state_endpoint_shape(client):
    data = client.get("/api/state").json()
    assert {"state", "history", "queue"}.issubset(data.keys())
    assert 0 <= data["state"]["elixir"] <= 10
    assert isinstance(data["state"]["hand"], list)


def test_mode_switch_and_invalid_mode(client):
    assert client.post("/api/mode", json={"mode": "simulation"}).json()["mode"] == "simulation"
    assert client.post("/api/mode", json={"mode": "banana"}).json()["mode"] == "simulation"


def test_threat_inject(client):
    data = client.post("/api/threat/inject", json={"lane": "left", "intensity": 0.7}).json()
    assert data["lane"] == "left"
    assert data["intensity"] == pytest.approx(0.7)


def test_cancel_through_api(client):
    resp = client.post("/api/command/text", json={"text": "cancel", "is_final": True})
    assert resp.status_code == 200
    statuses = [e["status"] for e in resp.json()["events"]]
    assert "cancelled" in statuses


def test_stream_demo_fires_valkyrie_first(client):
    resp = client.post(
        "/api/command/stream-demo",
        json={"text": "deploy valkyrie in the middle and then defend right", "step_delay_ms": 0},
    )
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert len(events) >= 2
    assert events[0]["card_name"] == "Valkyrie"


# ---------- latency ----------

def test_api_latency_report(client):
    cards = ["valkyrie", "knight", "fireball", "skeletons", "giant", "witch", "archers", "zap"]
    zones = ["middle", "right bridge", "left bridge"]
    wall_ms: list[float] = []
    totals: list[float] = []

    for i, card in enumerate(cards):
        main.parser.reset_utterance()
        text = f"drop {card} in the {zones[i % len(zones)]}"
        t0 = time.perf_counter()
        resp = client.post("/api/command/text", json={"text": text, "is_final": True, "asr_ms": 90.0})
        wall_ms.append((time.perf_counter() - t0) * 1000)
        assert resp.status_code == 200
        for ev in resp.json()["events"]:
            lat = ev["latency"]
            assert {"asr_ms", "parse_ms", "vision_ms", "exec_ms", "total_ms"}.issubset(lat.keys())
            totals.append(lat["total_ms"])

    assert totals, "no command produced an event"
    print(f"\nAPI round trip median {statistics.median(wall_ms):.1f} ms, max {max(wall_ms):.1f} ms")
    print(f"Reported total_ms median {statistics.median(totals):.1f} ms over {len(totals)} events")
    assert statistics.median(wall_ms) < 500