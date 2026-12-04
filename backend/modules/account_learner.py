"""
Member 2 (Harsh): LEXI Account & Deck Learner + Live Annotated Phone CV Renderer.
Connects directly to the live Android phone via ADB, reads account profile via RapidOCR,
matches 8-card Battle Deck against 120 official OpenCV templates, and saves learned_profile.json.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from backend.core.knowledge_base import knowledge
from backend.modules.calibrator import detect_scrcpy_window

PROFILE_FILE = Path(__file__).resolve().parent.parent.parent / "knowledge" / "learned_profile.json"


def grab_phone_frame_adb(adb_path: str, device_id: str) -> np.ndarray | None:
    try:
        cap = subprocess.run(
            [adb_path, "-s", device_id, "exec-out", "screencap", "-p"],
            capture_output=True,
            timeout=6,
        )
        if cap.returncode != 0 or not cap.stdout:
            return None
        arr = np.frombuffer(cap.stdout, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
    except Exception:
        return None


def grab_scrcpy_or_adb_frame(adb_path: str | None, device_id: str | None) -> tuple[np.ndarray | None, str]:
    win = detect_scrcpy_window("scrcpy")
    if win is not None:
        try:
            import mss
            wx, wy, ww, wh = win
            with mss.MSS() as sct:
                shot = sct.grab({"left": wx, "top": wy, "width": ww, "height": wh})
                return np.array(shot)[:, :, :3].copy(), "scrcpy_mss"
        except Exception:
            pass
    if adb_path and device_id:
        frame = grab_phone_frame_adb(adb_path, device_id)
        if frame is not None:
            return frame, "adb_screencap"
    return None, "none"


def scan_account_from_frame(
    frame_bgr: np.ndarray,
    templates: dict[str, np.ndarray],
) -> dict[str, Any]:
    """
    Scans Clash Royale Home or Deck screen:
    - Extracts player name / trophies / gold / gems / screen type via RapidOCR.
    - Scans candidate 4x2 Deck card slots if on the Deck screen.
    """
    from rapidocr_onnxruntime import RapidOCR

    h, w = frame_bgr.shape[:2]
    scaled = cv2.resize(frame_bgr, (630, int(630 * h / max(1, w))))
    ocr = RapidOCR()
    res, _ = ocr(scaled)
    texts = [r[1].strip() for r in (res or []) if r and len(r) > 1]

    joined = " | ".join(texts)
    screen_type = "home"
    if any(k in joined.lower() for k in ("decks", "collection", "battle deck", "average elixir", "tower troop")):
        screen_type = "deck"
    elif any(k in joined.lower() for k in ("double elixir", "triple elixir", "sudden death")) or (
        len(texts) <= 4 and "battle" not in joined.lower()
    ):
        screen_type = "unknown_or_battle"

    # Parse player stats heuristically from top-half OCR tokens
    player_name = "Player"
    trophies = None
    gold = None
    gems = None
    for idx, t in enumerate(texts[:12]):
        clean = t.replace(",", "").replace("+", "").strip()
        if re.fullmatch(r"\d{4,6}", clean):
            val = int(clean)
            if gold is None and val >= 1000:
                gold = val
            elif gems is None and 10 <= val <= 50000:
                gems = val
        if any(ch.isalpha() for ch in t) and len(t) >= 3 and t.lower() not in (
            "pass royale", "no clan", "battle", "survey", "catch up", "daily bonus",
        ):
            if player_name == "Player" and idx <= 7:
                player_name = t

    # Look for trophy count near clan/name line
    for t in texts[5:12]:
        m = re.fullmatch(r"\d{3,5}", t.strip())
        if m:
            trophies = int(m.group(0))
            break

    # If on Deck screen, match 4x2 grid of Battle Deck cards against 120 templates
    detected_deck: list[dict[str, Any]] = []
    if screen_type == "deck" and templates:
        # Standard 4x2 deck grid in current Clash Royale UI sits around y: 0.23..0.52, x: 0.06..0.94
        for row in range(2):
            for col in range(4):
                x1 = int((0.065 + col * 0.222) * w)
                y1 = int((0.235 + row * 0.145) * h)
                cw = int(0.195 * w)
                ch = int(0.125 * h)
                crop = frame_bgr[y1 : y1 + ch, x1 : x1 + cw]
                if crop.size == 0:
                    continue
                resized = cv2.resize(crop, (64, 80))
                best_name, best_score = "Unknown", -1.0
                for name, tmpl in templates.items():
                    score = float(cv2.matchTemplate(resized, tmpl, cv2.TM_CCOEFF_NORMED)[0][0])
                    if score > best_score:
                        best_score = score
                        best_name = name
                card_info = knowledge.get_card(best_name) or {}
                detected_deck.append(
                    {
                        "slot": row * 4 + col + 1,
                        "name": best_name,
                        "confidence": round(best_score, 2),
                        "elixir": card_info.get("elixir", 3),
                        "type": card_info.get("type", "Troop"),
                    }
                )

    profile = {
        "player_name": player_name,
        "trophies": trophies,
        "gold": gold,
        "gems": gems,
        "screen_type": screen_type,
        "ocr_tokens": texts[:18],
        "detected_deck": detected_deck,
    }
    PROFILE_FILE.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_FILE.write_text(json.dumps(profile, indent=2), encoding="utf-8")
    return profile


def load_learned_profile() -> dict[str, Any] | None:
    if PROFILE_FILE.exists():
        try:
            return json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def annotate_live_frame_b64(
    frame_bgr: np.ndarray,
    elixir: float,
    hand_slots: list[dict[str, Any]],
    threat_lane: str,
    source: str,
) -> dict[str, Any]:
    """Draws LEXI's live CV HUD boxes directly onto the phone frame and returns base64 JPEG."""
    h, w = frame_bgr.shape[:2]
    # Resize to crisp 360px wide for ultra-low-bandwidth live laptop streaming
    target_w = 340
    target_h = int(target_w * h / max(1, w))
    vis = cv2.resize(frame_bgr, (target_w, target_h))

    # Proportional Clash Royale battle layout overlays on phone aspect
    ax1, ay1 = int(0.05 * target_w), int(0.11 * target_h)
    ax2, ay2 = int(0.95 * target_w), int(0.73 * target_h)
    cv2.rectangle(vis, (ax1, ay1), (ax2, ay2), (16, 185, 129), 2)
    cv2.putText(vis, f"LEXI CV [{source}]", (ax1 + 4, ay1 + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (16, 185, 129), 1)

    if threat_lane in ("left", "right"):
        tx1 = ax1 if threat_lane == "left" else (ax1 + ax2) // 2
        tx2 = (ax1 + ax2) // 2 if threat_lane == "left" else ax2
        cv2.rectangle(vis, (tx1, ay1), (tx2, (ay1 + ay2) // 2), (68, 68, 239), 2)
        cv2.putText(vis, f"THREAT {threat_lane.upper()}", (tx1 + 6, ay1 + 32), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (68, 68, 239), 2)

    # 4 Hand slots
    slot_y1, slot_y2 = int(0.77 * target_h), int(0.90 * target_h)
    for idx in range(4):
        sx1 = int((0.22 + idx * 0.19) * target_w)
        sx2 = int((0.22 + idx * 0.19 + 0.17) * target_w)
        slot = hand_slots[idx] if idx < len(hand_slots) else {}
        ok = slot.get("affordable", False)
        color = (52, 211, 153) if ok else (148, 163, 184)
        cv2.rectangle(vis, (sx1, slot_y1), (sx2, slot_y2), color, 1)
        label = str(slot.get("card_name", f"S{idx+1}"))[:7]
        cv2.putText(vis, label, (sx1 + 2, slot_y2 + 11), cv2.FONT_HERSHEY_SIMPLEX, 0.32, color, 1)

    # Elixir bar
    ex1, ey1 = int(0.24 * target_w), int(0.935 * target_h)
    ex2, ey2 = int(0.95 * target_w), int(0.96 * target_h)
    cv2.rectangle(vis, (ex1, ey1), (ex2, ey2), (232, 121, 249), 1)
    cv2.putText(vis, f"ELIXIR {elixir:.1f}", (ex1, ey1 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (232, 121, 249), 1)

    ok, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 75])
    if not ok:
        return {"ok": False}
    return {"ok": True, "source": source, "image_b64": base64.b64encode(buf.tobytes()).decode("ascii")}


def annotate_live_frame_bytes(
    frame_bgr: np.ndarray,
    elixir: float,
    hand_slots: list[dict[str, Any]],
    threat_lane: str,
    source: str,
) -> bytes | None:
    """Fast JPEG bytes encoder for MJPEG live broadcast stream."""
    h, w = frame_bgr.shape[:2]
    target_w = 420
    target_h = int(target_w * h / max(1, w))
    vis = cv2.resize(frame_bgr, (target_w, target_h))

    ax1, ay1 = int(0.05 * target_w), int(0.11 * target_h)
    ax2, ay2 = int(0.95 * target_w), int(0.73 * target_h)
    cv2.rectangle(vis, (ax1, ay1), (ax2, ay2), (245, 183, 49), 2)
    cv2.putText(vis, f"LEXI LIVE [{source}]", (ax1 + 6, ay1 + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (245, 183, 49), 1)

    if threat_lane in ("left", "right"):
        tx1 = ax1 if threat_lane == "left" else (ax1 + ax2) // 2
        tx2 = (ax1 + ax2) // 2 if threat_lane == "left" else ax2
        cv2.rectangle(vis, (tx1, ay1), (tx2, (ay1 + ay2) // 2), (68, 68, 239), 2)
        cv2.putText(vis, f"THREAT {threat_lane.upper()}", (tx1 + 8, ay1 + 36), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (68, 68, 239), 2)

    ok, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
    return buf.tobytes() if ok else None
