r"""
Member 4: Automated Smoke & Streaming Clause Tests.
Run anytime with: .\.venv\Scripts\pytest.exe -q
"""

import time
from fastapi.testclient import TestClient

from backend.core.incremental_parser import IncrementalCommandParser
from backend.main import app


def test_health_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ready"
    assert data["adb_binary"] is True or data["mode"] == "simulation"


def test_incremental_mid_sentence_execution() -> None:
    """
    Verify 'deploy valkyrie in the middle' fires IMMEDIATELY before
    'and then defend right' is even spoken!
    """
    p = IncrementalCommandParser(dedupe_window_sec=1.2)

    # Partial 1: card only, no zone yet -> wait
    assert p.feed_partial("deploy valkyrie in the", is_final=False) == []

    # Partial 2: zone arrives -> MUST fire Valkyrie immediately!
    c1 = p.feed_partial("deploy valkyrie in the middle", is_final=False)
    assert len(c1) == 1
    assert c1[0].kind == "deploy"
    assert c1[0].card_name == "Valkyrie"
    assert c1[0].zone == "middle"

    # Partial 3: user keeps speaking second half of same sentence -> no duplicate Valkyrie!
    assert p.feed_partial("deploy valkyrie in the middle and then", is_final=False) == []

    # Partial 4: "defend right" arrives -> fires tactical defend right!
    c2 = p.feed_partial("deploy valkyrie in the middle and then defend right", is_final=True)
    assert len(c2) == 1
    assert c2[0].kind == "tactical"
    assert c2[0].intent == "defend"
    assert c2[0].zone == "right"


def test_ambient_chatter_ignored() -> None:
    """Always-on mic must ignore casual side-talk with zero false triggers."""
    p = IncrementalCommandParser()
    assert p.feed_partial("bro pass me the charger quickly", is_final=True) == []
    assert p.feed_partial("what is our score right now", is_final=False) == []


def test_pro_placements_ability_and_calibrator() -> None:
    from backend.modules.calibrator import build_proportional_calibration

    p = IncrementalCommandParser()
    c_pro = p.feed_partial("cannon 4-3 and then use ability", is_final=True)
    assert len(c_pro) == 2
    assert c_pro[0].card_name == "Cannon"
    assert c_pro[0].tile_x == 9.0
    assert c_pro[0].tile_y == 20.5
    assert c_pro[1].kind == "ability"

    cfg = build_proportional_calibration((100, 50, 400, 800))
    assert cfg.arena_rect[2] == 360
    assert len(cfg.hand_slot_rects) == 4
    assert cfg.champion_ability_rect[2] >= 32

