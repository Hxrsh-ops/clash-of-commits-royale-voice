# Lexi controller integration

Lexi runs a typed replay against a six-elixir simulated arena. The browser uses the React dashboard from feat/harsh (c7eaf6d) and subscribes to /ws/events. The simulated arena appears when the server identifies the mock executor.

## Run on Windows

The team target is Python 3.12. From the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --dashboard
```

Open http://127.0.0.1:8000 and send **Valk middle, then Fireball right bridge**. The history shows Valkyrie dispatched and confirmed, followed by Fireball rejected for insufficient elixir. The final hand has two elixir. Restart the server to replay from six. Multiple tabs share one controller. Refreshing a tab restores recent history.

The server serves the mock dashboard directly from frontend/public. To build the full React prototype, run `npm --prefix frontend install` and `npm --prefix frontend run build`, then restart the server. Both use the same mock view.

Run the same scenario in the terminal with `python main.py`. Run the active tests with `python -m pytest -q`.

## Integration

Member 1 owns voice, Member 2 owns vision, Member 3 owns controller and device integration, and Member 4 owns the dashboard and overlay. The dashboard accepts typed commands or local Vosk speech against the simulated arena. Install requirements-voice.txt and extract the English Vosk model so models/vosk/am/final.mdl exists. Select **Enable microphone** to start capture and **Stop microphone** to release it and pause. Select **Resume** to accept plays again. Live screen capture, overlay, lobby navigation and physical phone verification remain pending.

See [architecture](docs/architecture.md) for the message contracts. The prototype in legacy/ preserves earlier team work.
