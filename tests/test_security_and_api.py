"""Security headers, CORS allowlist, input validation, and upload limit tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import MAX_AUDIO_UPLOAD_BYTES
from backend.main import app


def test_security_headers_present_on_api_responses() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert resp.headers.get("X-Frame-Options") == "DENY"
        assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
        assert "microphone=(self)" in resp.headers.get("Permissions-Policy", "")
        assert "default-src 'self'" in resp.headers.get("Content-Security-Policy", "")


def test_cors_enforces_explicit_allowlist() -> None:
    with TestClient(app) as client:
        allowed = client.options(
            "/api/health",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert allowed.headers.get("access-control-allow-origin") == "http://localhost:3000"

        blocked = client.options(
            "/api/health",
            headers={
                "Origin": "https://evil-untrusted-site.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert blocked.headers.get("access-control-allow-origin") is None


def test_input_validation_rejects_oversized_or_empty_payloads() -> None:
    with TestClient(app) as client:
        too_long = client.post(
            "/api/command/text",
            json={"text": "a" * 600, "is_final": True, "bypass_wake": True},
        )
        assert too_long.status_code == 422

        empty_prompt = client.post("/api/ai/ask", json={"prompt": ""})
        assert empty_prompt.status_code == 422


def test_audio_upload_enforces_size_limit() -> None:
    with TestClient(app) as client:
        oversized = b"\x00" * (MAX_AUDIO_UPLOAD_BYTES + 1)
        resp = client.post(
            "/api/voice/transcribe",
            content=oversized,
            headers={"Content-Type": "audio/wav"},
        )
        assert resp.status_code == 413
