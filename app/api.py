"""Read-only API + static file server for the call monitor UI.

Run:  uvicorn app.api:app --port 8000
Then open http://localhost:8000

Endpoints:
  GET /api/calls          -> list of calls (newest first)
  GET /api/calls/{id}     -> one call + its turns (the transcript)
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import config
from app.telemetry.store import get_store

app = FastAPI(title="Voice Agent Call Monitor API")

# The React dev server runs on another port (5173); allow it during development.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)

store = get_store()


@app.get("/api/calls")
def list_calls() -> list[dict]:
    return store.list_calls()


@app.get("/api/calls/{call_id}")
def get_call(call_id: int) -> dict:
    call = store.get_call(call_id)
    if call is None:
        raise HTTPException(status_code=404, detail="call not found")
    return {"call": call, "turns": store.get_turns(call_id)}


# --- Serve the built React app (ui/dist) so one server runs everything ----------
# Build it with:  cd ui && npm run build
_ui_dist = config.ROOT / "ui" / "dist"
if (_ui_dist / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=_ui_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_ui(full_path: str) -> FileResponse:
        return FileResponse(_ui_dist / "index.html")
