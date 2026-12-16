import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app import ai
from app.db import engine, init_db
from app.routes import board, events, requests, rooms, tasks
from app.seed import seed

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with Session(engine) as session:
        seed(session)
    threading.Thread(target=ai.warm_up, daemon=True).start()  # picks the AI model in the background
    yield


app = FastAPI(
    title="Butler housekeeping API",
    description="Rooms, cleaning tasks and guest requests for the housekeeping board.",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)  # the 500-room overview shrinks from ~43 KB to a few KB
app.include_router(rooms.router)
app.include_router(tasks.router)
app.include_router(requests.router)
app.include_router(events.router)
app.include_router(board.router)


@app.get("/api/health", include_in_schema=False)
def health():
    return {"ok": True}


# Serve the built board from the same address, so there is one link and no CORS setup.
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def frontend(path: str):
        file = FRONTEND_DIST / path
        if path and file.is_file() and FRONTEND_DIST in file.resolve().parents:
            return FileResponse(file)
        return FileResponse(FRONTEND_DIST / "index.html")
