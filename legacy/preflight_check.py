"""
Pre-flight Offline Readiness Check for VIT Hackathon (PS-AI-01 & General AI Stack).
Run with Wi-Fi ON tonight to cache any missing tiny models, and run with Wi-Fi OFF
tomorrow to verify 100% offline operation.
"""

import json
import sys
import time
import urllib.request


def section(title: str) -> None:
    print(f"\n{'=' * 60}\n[CHECK] {title}\n{'=' * 60}")


def check_imports() -> bool:
    section("1. Python Core Packages")
    required = [
        "fastapi", "uvicorn", "websockets", "pydantic", "psutil",
        "faster_whisper", "vosk", "sounddevice", "numpy", "scipy",
        "pyttsx3", "ollama", "mss", "PIL", "cv2", "rapidocr_onnxruntime",
        "pyautogui", "pywinauto", "uiautomation", "pyperclip",
        "docx", "pypdf", "openpyxl",
        "sklearn", "pandas", "networkx", "cryptography", "pytest", "sqlite3",
    ]
    failed = []
    for mod in required:
        try:
            __import__(mod)
            print(f"  [OK]   {mod}")
        except Exception as exc:
            print(f"  [FAIL] {mod}: {exc}")
            failed.append(mod)
    return len(failed) == 0


def check_audio_devices() -> bool:
    section("2. Microphone & Audio Output")
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        inputs = [d for d in devices if d["max_input_channels"] > 0]
        default_in = sd.default.device[0]
        print(f"  Input devices found: {len(inputs)} (default index: {default_in})")
        for idx, d in enumerate(devices):
            if d["max_input_channels"] > 0:
                print(f"    - [{idx}] {d['name']} ({d['max_input_channels']}ch, {int(d['default_samplerate'])}Hz)")
        return len(inputs) > 0
    except Exception as exc:
        print(f"  [FAIL] Audio check failed: {exc}")
        return False


def check_screen_and_ocr() -> bool:
    section("3. Screen Capture (mss) + Offline OCR (RapidOCR)")
    try:
        import mss
        import numpy as np
        from PIL import Image, ImageDraw
        from rapidocr_onnxruntime import RapidOCR

        img = None
        try:
            t0 = time.perf_counter()
            with mss.MSS() as sct:
                shot = sct.grab(sct.monitors[1])
                img = np.array(shot)[:, :, :3]
            t_shot = (time.perf_counter() - t0) * 1000
            print(f"  [OK] Screen {shot.width}x{shot.height} captured in {t_shot:.0f}ms")
        except Exception as cap_exc:
            print(f"  [WARN] Live screen grab unavailable in headless session ({cap_exc}); testing RapidOCR on synthetic image")
            canvas = Image.new("RGB", (640, 120), color=(255, 255, 255))
            draw = ImageDraw.Draw(canvas)
            draw.text((20, 40), "Physics Lab Report - Final Table", fill=(0, 0, 0))
            img = np.array(canvas)

        t1 = time.perf_counter()
        ocr = RapidOCR()
        result, _ = ocr(img)
        t_ocr = (time.perf_counter() - t1) * 1000
        count = len(result) if result else 0
        print(f"  [OK] RapidOCR extracted {count} text boxes in {t_ocr:.0f}ms")
        return count > 0
    except Exception as exc:
        print(f"  [FAIL] Screen/OCR check failed: {exc}")
        return False


def check_uia() -> bool:
    section("4. Windows UI Automation Tree")
    try:
        import uiautomation as auto
        t0 = time.perf_counter()
        fg = auto.GetForegroundControl()
        title = fg.Name if fg else "Unknown"
        children = fg.GetChildren()[:10] if fg else []
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"  [OK] Active window: '{title}' ({len(children)} top children inspected in {elapsed:.0f}ms)")
        return True
    except Exception as exc:
        print(f"  [FAIL] UIA check failed: {exc}")
        return False


def check_whisper() -> bool:
    section("5. Faster-Whisper Offline Load (base.en, CPU int8)")
    try:
        from faster_whisper import WhisperModel
        t0 = time.perf_counter()
        model = WhisperModel("base.en", device="cpu", compute_type="int8")
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"  [OK] Whisper base.en loaded locally in {elapsed:.0f}ms")
        del model
        return True
    except Exception as exc:
        print(f"  [FAIL] Whisper check failed: {exc}")
        return False


def check_tts() -> bool:
    section("6. Offline TTS (pyttsx3 / Windows SAPI5)")
    try:
        import pyttsx3
        engine = pyttsx3.init()
        voices = engine.getProperty("voices")
        print(f"  [OK] TTS initialized with {len(voices)} local system voices")
        return True
    except Exception as exc:
        print(f"  [FAIL] TTS check failed: {exc}")
        return False


def check_ollama() -> bool:
    section("7. Local Ollama Server & Inference")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:11434/api/tags", timeout=5) as resp:
            tags = json.loads(resp.read().decode("utf-8"))
        models = [m["name"] for m in tags.get("models", [])]
        print(f"  [OK] Ollama running. Models: {models}")
        if not models:
            print("  [WARN] No Ollama models found!")
            return False

        target = "llama3.1:8b" if "llama3.1:8b" in models else models[0]
        payload = json.dumps({
            "model": target,
            "prompt": 'Return only valid JSON: {"status": "ready"}',
            "stream": False,
            "keep_alive": -1,
            "options": {"temperature": 0, "num_predict": 32},
        }).encode("utf-8")
        req = urllib.request.Request(
            "http://127.0.0.1:11434/api/generate",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        t0 = time.perf_counter()
        with opener.open(req, timeout=120) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        elapsed = (time.perf_counter() - t0) * 1000
        print(f"  [OK] {target} cold-loaded + responded in {elapsed:.0f}ms: {out.get('response', '').strip()[:120]}")
        t1 = time.perf_counter()
        with opener.open(req, timeout=60) as resp:
            out2 = json.loads(resp.read().decode("utf-8"))
        warm_ms = (time.perf_counter() - t1) * 1000
        print(f"  [OK] {target} warm inference in {warm_ms:.0f}ms: {out2.get('response', '').strip()[:120]}")
        return True
    except Exception as exc:
        print(f"  [FAIL] Ollama check failed (make sure 'ollama serve' is running): {exc}")
        return False


if __name__ == "__main__":
    results = {
        "imports": check_imports(),
        "audio": check_audio_devices(),
        "screen_ocr": check_screen_and_ocr(),
        "uia": check_uia(),
        "whisper": check_whisper(),
        "tts": check_tts(),
        "ollama": check_ollama(),
    }
    section("SUMMARY")
    all_ok = all(results.values())
    for k, v in results.items():
        print(f"  {k:12s}: {'PASS' if v else 'FAIL'}")
    sys.exit(0 if all_ok else 1)
