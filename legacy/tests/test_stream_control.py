import numpy as np
import cv2

from backend.core.models import CalibrationConfig, GameState, HandSlot, ParsedClause
from backend.modules.stream_grabber import LiveStreamGrabber, crop_to_phone_aspect
from backend.modules.vision import VisionEngine
from backend.services.adb_driver import AdbScrcpyDriver
from backend.services.queue_manager import ElixirQueueManager


def test_stream_capture_ceiling_is_bounded_and_measured_separately() -> None:
    grabber = LiveStreamGrabber(max_fps=1000)
    assert grabber.max_fps == 240
    assert grabber.diagnostics()["capture_fps"] == 0.0
    assert grabber.diagnostics()["configured_capture_ceiling_fps"] == 240


def test_browser_ack_updates_decode_and_render_metrics() -> None:
    grabber = LiveStreamGrabber(max_fps=120)
    grabber.record_client_frame(3.0, 1.5)
    assert grabber._client_window_count == 1
    assert grabber._client_decode_total == 3.0
    assert grabber._client_render_total == 1.5


def test_calibrated_scrcpy_coordinates_map_to_phone_pixels() -> None:
    cfg = CalibrationConfig(
        phone_size=(1080, 2400),
        scrcpy_rect=(100, 200, 360, 800),
        arena_rect=(118, 288, 324, 496),
    )
    assert AdbScrcpyDriver._screen_to_phone(280, 600, cfg) == (540, 1200)


def test_scrcpy_letterbox_is_cropped_using_phone_aspect_ratio() -> None:
    frame = crop_to_phone_aspect(
        np.zeros((1000, 2000, 3), dtype="uint8"),
        (1260, 2800),
    )
    assert frame.shape[:2] == (1000, 450)


def test_calibration_bounds_exclude_letterbox() -> None:
    from backend.modules.calibrator import build_proportional_calibration

    cfg = build_proportional_calibration((0, 0, 2000, 1000), phone_size=(1260, 2800))
    assert cfg.scrcpy_rect == (775, 0, 450, 1000)
    assert cfg.arena_rect[0] > 775


def test_old_calibration_can_reconstruct_scrcpy_client_bounds() -> None:
    cfg = CalibrationConfig(
        phone_size=(1080, 2400),
        arena_rect=(118, 288, 324, 496),
    )
    assert AdbScrcpyDriver._screen_to_phone(280, 600, cfg) == (540, 1200)


def test_adb_hand_taps_use_calibrated_card_centers_not_legacy_offsets() -> None:
    cfg = CalibrationConfig(
        scrcpy_rect=(37, 28, 420, 933),
        hand_slot_rects=[(129, 821, 71, 79), (209, 821, 71, 79),
                         (289, 821, 71, 79), (368, 821, 71, 79)],
    )
    points = [AdbScrcpyDriver._normalized_hand_slot(i, cfg) for i in range(4)]
    assert points[0] == (0.3036, 0.8923)
    assert points[1] == (0.494, 0.8923)
    assert points[2] == (0.6845, 0.8923)
    assert points[3] == (0.8726, 0.8923)


def test_live_deploy_dispatches_calibrated_card_tap_then_arena_tap(monkeypatch) -> None:
    driver = AdbScrcpyDriver()
    driver.connected_device = "test-device"
    cfg = CalibrationConfig(
        phone_size=(1260, 2800), scrcpy_rect=(37, 28, 420, 933),
        hand_slot_rects=[(129, 821, 71, 79), (209, 821, 71, 79),
                         (289, 821, 71, 79), (368, 821, 71, 79)],
    )
    commands = []
    monkeypatch.setattr(driver, "_shell_write", lambda command: commands.append(command) or True)
    monkeypatch.setattr("backend.services.adb_driver.time.sleep", lambda _seconds: None)
    driver.deploy_card(0, 3.5, 16.5, cfg, mode="scrcpy_adb")
    assert commands == ["input tap 382 2498", "input tap 298 1217"]


def test_failed_second_adb_tap_is_reported_as_failure(monkeypatch) -> None:
    driver = AdbScrcpyDriver()
    driver.connected_device = "test-device"
    driver.adb_path = None
    calls = iter([True, False])
    monkeypatch.setattr(driver, "_shell_write", lambda _command: next(calls))
    monkeypatch.setattr("backend.services.adb_driver.time.sleep", lambda _seconds: None)
    driver.deploy_card(0, 3.5, 16.5, CalibrationConfig(), mode="scrcpy_adb")
    assert driver.last_input_error
    assert "placement tap failed" in driver.last_input_error.lower()


def test_live_deploy_without_adb_is_an_error_and_does_not_cycle_hand() -> None:
    vision = VisionEngine()
    vision.mode = "scrcpy_adb"
    driver = AdbScrcpyDriver()
    driver.adb_path = None
    driver.connected_device = None
    queue = ElixirQueueManager(vision, driver)
    hand_before = list(vision.hand_names)
    state = GameState(
        mode="scrcpy_adb",
        screen_context="battle",
        elixir=10,
        hand=[HandSlot(slot=0, card_name="Valkyrie", elixir_cost=4, affordable=True)],
    )
    clause = ParsedClause(
        clause_id="test",
        raw_text="deploy valkyrie middle",
        kind="deploy",
        card_name="Valkyrie",
        zone="middle",
        tile_x=9,
        tile_y=20,
    )
    event = queue.submit_clause(clause, state, vision_ms=0)
    assert event.status == "error"
    assert "No authorised Android device" in event.reason
    assert vision.hand_names == hand_before


def test_live_mode_rejects_missing_authorized_device(monkeypatch) -> None:
    from fastapi.testclient import TestClient
    from backend import main

    original_mode = main.vision_engine.mode
    monkeypatch.setattr(main.adb_driver, "check_device", lambda: None)
    main.adb_driver.connected_device = None
    main.vision_engine.mode = "simulation"
    try:
        with TestClient(main.app) as client:
            response = client.post("/api/mode", json={"mode": "scrcpy_adb"})
        assert response.json()["mode"] == "simulation"
        assert "No authorised Android device" in response.json()["error"]
    finally:
        main.vision_engine.mode = original_mode


def test_fit_rect_preserves_phone_size_and_removes_maximized_letterbox() -> None:
    from backend.modules.calibrator import build_proportional_calibration, fit_rect_to_phone_aspect

    # Maximized 2560x1440 scrcpy window with Windows -3px overhang
    fitted = fit_rect_to_phone_aspect((-3, 21, 2566, 1350), phone_size=(1260, 2800))
    assert fitted[0] > 0
    assert fitted[2] == 608
    assert fitted[3] == 1350

    cfg = build_proportional_calibration((-3, 21, 2566, 1350), phone_size=(1080, 2400))
    assert cfg.phone_size == (1080, 2400)
    assert cfg.scrcpy_rect[0] > 0


def test_vision_elixir_reads_cropped_phone_frame_regardless_of_desktop_offset() -> None:
    vision = VisionEngine()
    vision.calibration = CalibrationConfig(
        scrcpy_rect=(1200, 100, 420, 933),
        elixir_bar_rect=(1300, 970, 298, 23),
    )
    frame = np.zeros((1000, 450, 3), dtype="uint8")
    # Paint half of the proportional elixir bar bright magenta (BGR: 255, 0, 220)
    frame[965:992, int(0.24 * 450) : int(0.595 * 450)] = (255, 0, 220)
    elixir = vision._read_elixir_hsv(frame)
    assert 4.0 <= elixir <= 6.0


def test_live_hand_scan_never_invents_the_configured_default_deck() -> None:
    vision = VisionEngine()
    vision.mode = "scrcpy_adb"
    frame = np.zeros((1000, 420, 3), dtype="uint8")
    state, _ = vision.step_and_read(latest_frame=frame, screen_context="battle")
    assert [slot.card_name for slot in state.hand] == ["Unknown"] * 4
    assert all(slot.confidence == 0 and not slot.affordable for slot in state.hand)


def test_live_hand_template_crop_matches_a_card_in_the_correct_slot() -> None:
    vision = VisionEngine()
    frame = np.zeros((1000, 400, 3), dtype="uint8")
    x, y, w, h = int(vision.HAND_X0 * 400), int(vision.HAND_Y0 * 1000), int(vision.HAND_WIDTH * 400), int((vision.HAND_Y1 - vision.HAND_Y0) * 1000)
    frame[y:y + h, x:x + w] = cv2.resize(vision._templates["Giant"], (w, h))
    hand = vision._match_hand_templates(frame)
    assert hand[0].card_name == "Giant"
    assert hand[0].confidence >= vision.HAND_MATCH_MIN
    assert [slot.card_name for slot in hand[1:]] == ["Unknown"] * 3


def test_explicit_slot_deploy_remains_actionable_when_card_is_unknown(monkeypatch) -> None:
    vision = VisionEngine()
    driver = AdbScrcpyDriver()
    monkeypatch.setattr(driver, "deploy_card", lambda *args, **kwargs: 0.2)
    manager = ElixirQueueManager(vision, driver)
    state = GameState(
        mode="simulation", elixir=6,
        hand=[HandSlot(slot=i, card_name="Unknown", elixir_cost=0, affordable=False) for i in range(4)],
    )
    clause = ParsedClause(
        clause_id="slot-test", raw_text="play slot two left bridge", kind="deploy_slot",
        slot=1, zone="left bridge", tile_x=3.5, tile_y=16.5,
    )
    event = manager.submit_clause(clause, state, vision_ms=0)
    assert event.status == "executed"
    assert event.slot == 1


def test_manual_hand_labels_are_used_and_cleared_after_live_play(monkeypatch) -> None:
    vision = VisionEngine()
    vision.mode = "scrcpy_adb"
    vision.manual_hand_names = ["Goblin Barrel", "Goblin Gang", "Skeleton King", None]
    driver = AdbScrcpyDriver()
    driver.connected_device = "test-device"
    monkeypatch.setattr(driver, "deploy_card", lambda *args, **kwargs: 1.0)
    queue = ElixirQueueManager(vision, driver)
    state = GameState(
        mode="scrcpy_adb", screen_context="battle", elixir=10,
        hand=[HandSlot(slot=i, card_name="Unknown") for i in range(4)],
    )
    clause = ParsedClause(
        clause_id="manual-name", raw_text="barrel right tower", kind="deploy",
        card_name="Goblin Barrel", zone="right tower", tile_x=14.5, tile_y=7.5,
    )
    event = queue.submit_clause(clause, state, vision_ms=0)
    assert event.status == "executed"
    assert event.slot == 0
    assert vision.manual_hand_names == [None, None, None, None]
    assert event.card_name == "Goblin Barrel"


def test_voice_resampler_converts_48k_to_16k_int16() -> None:
    from backend.core.voice_stream import _downsample_int16

    # 100ms at 48 kHz = 4800 samples -> 1600 int16 samples (3200 bytes) at 16 kHz
    t = np.linspace(0.0, 0.1, 4800, endpoint=False, dtype=np.float32)
    sine = (np.sin(2.0 * np.pi * 440.0 * t) * 30000.0).astype(np.int16)
    pcm = _downsample_int16(sine, src_rate=48000, dst_rate=16000)
    assert isinstance(pcm, bytes)
    assert len(pcm) == 1600 * 2
    decoded = np.frombuffer(pcm, dtype=np.int16)
    assert int(np.max(np.abs(decoded))) > 25000


def test_stream_grabber_tracks_video_clients_for_native_mode() -> None:
    from backend.modules.stream_grabber import LiveStreamGrabber

    grabber = LiveStreamGrabber()
    assert grabber._video_clients == 0
    grabber.add_video_client()
    assert grabber._video_clients == 1
    grabber.remove_video_client()
    assert grabber._video_clients == 0
    # Never goes negative
    grabber.remove_video_client()
    assert grabber._video_clients == 0


def test_bare_back_does_not_trigger_nav_back_but_go_back_does() -> None:
    from backend.core.incremental_parser import IncrementalCommandParser

    parser = IncrementalCommandParser()
    assert parser.feed_partial("back", is_final=True) == []
    parser2 = IncrementalCommandParser()
    cmds = parser2.feed_partial("go back", is_final=True)
    assert len(cmds) == 1
    assert cmds[0].intent == "nav_back"


def test_mid_sentence_streaming_fires_giant_before_sentence_finishes() -> None:
    from backend.core.incremental_parser import IncrementalCommandParser

    parser = IncrementalCommandParser()
    # Mid-sentence partial #1: user has only spoken up to "left bridge"
    first = parser.feed_partial("deploy giant in the left bridge", is_final=False)
    assert len(first) == 1
    assert first[0].card_name == "Giant"
    assert first[0].zone == "left bridge"
    assert first[0].tile_x < 6.0

    # Mid-sentence partial #2: user finishes sentence -> only the second clause fires!
    second = parser.feed_partial("deploy giant in the left bridge and then defend right tower", is_final=True)
    assert len(second) == 1
    assert second[0].kind == "tactical"
    assert second[0].intent == "defend"
    assert second[0].zone == "right"
    assert second[0].tile_y > 18.0  # player's own defense half, NOT enemy tower!


def test_direct_arena_sandbox_autonomous_ai_counters_enemy_balloon() -> None:
    from backend.modules.arena_sim import DirectArenaSandbox

    vision = VisionEngine()
    vision.elixir = 10.0
    arena = DirectArenaSandbox()
    arena.active = True
    arena.auto_play = True
    arena._last_ai_decision = 0.0
    arena.spawn_unit("enemy", "Balloon", 3.5, 16.0)
    action = arena.step(vision)
    assert action is not None
    assert action["zone"] == "defend left"
    assert any(u.owner == "player" for u in arena.units)
