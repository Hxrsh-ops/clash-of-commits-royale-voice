"""
Central FastAPI + WebSocket hub for Clash of Commits.
Keep route registrations modular:
  - Member 1 -> backend/core/
  - Member 2 -> backend/modules/
  - Member 3 -> backend/services/
"""

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from backend.config import OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_VISION_MODEL

app = FastAPI(title="Clash of Commits — Clan Hub API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ready",
        "ollama_url": OLLAMA_BASE_URL,
        "model": OLLAMA_MODEL,
        "vision_model": OLLAMA_VISION_MODEL,
    }


@app.websocket("/ws/events")
async def events_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    await websocket.send_json({"type": "connected", "message": "HUD WebSocket connected"})
    try:
        while True:
            data = await websocket.receive_json()
            await websocket.send_json({"type": "echo", "payload": data})
    except WebSocketDisconnect:
        pass
