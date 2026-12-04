"""
Member 4: Offline Post-Match Local AI Coach powered by Ollama (llama3.1:8b).
Runs strictly out-of-band after matches so live gameplay remains <150ms.
"""

from __future__ import annotations

import json
import urllib.request

from backend.config import OLLAMA_BASE_URL, OLLAMA_MODEL
from backend.core.models import ExecutionEvent


def generate_coach_report(history: list[ExecutionEvent]) -> dict[str, object]:
    executed = [e for e in history if e.status == "executed"]
    queued = [e for e in history if e.status == "queued"]
    latencies = [e.latency.total_ms for e in executed if e.latency.total_ms > 0]
    avg_ms = round(sum(latencies) / len(latencies), 1) if latencies else 0.0

    summary_payload = {
        "total_deployments": len(executed),
        "queued_combos": len(queued),
        "avg_e2e_latency_ms": avg_ms,
        "recent_plays": [
            {
                "card": e.card_name,
                "cost": e.elixir_cost,
                "zone": e.zone,
                "latency_ms": e.latency.total_ms,
            }
            for e in executed[-12:]
        ],
    }

    if not executed:
        return {
            "avg_latency_ms": 0.0,
            "summary": "Play or simulate a few voice commands first to generate your AI Coaching breakdown.",
            "source": "local_stats",
        }

    prompt = (
        "You are a Clash Royale pro coach reviewing a hands-free voice controller match.\n"
        f"Match telemetry JSON: {json.dumps(summary_payload)}\n"
        "Give exactly 3 concise bullet points: (1) Reaction speed & combo timing assessment, "
        "(2) Elixir & lane placement advice, (3) One concrete deck/callout tip for the next match."
    )
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(
            f"{OLLAMA_BASE_URL}/api/generate",
            data=json.dumps(
                {
                    "model": OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "keep_alive": -1,
                    "options": {"temperature": 0.3, "num_predict": 220},
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=25) as resp:
            out = json.loads(resp.read().decode("utf-8"))
        return {
            "avg_latency_ms": avg_ms,
            "summary": out.get("response", "").strip(),
            "source": f"ollama:{OLLAMA_MODEL}",
        }
    except Exception as exc:
        return {
            "avg_latency_ms": avg_ms,
            "summary": (
                f"- Average E2E execution speed: {avg_ms} ms across {len(executed)} deployments.\n"
                "- Smart Elixir Queue prevented wasted taps while regenerating elixir.\n"
                f"- (Start Ollama with `llama3.1:8b` for full LLM tactical commentary: {exc})"
            ),
            "source": "heuristic_fallback",
        }
