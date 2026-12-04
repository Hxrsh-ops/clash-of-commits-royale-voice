import numpy as np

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
    frame[935:965, int(0.24 * 450) : int(0.595 * 450)] = (255, 0, 220)
    elixir = vision._read_elixir_hsv(frame)
    assert 4.0 <= elixir <= 6.0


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



