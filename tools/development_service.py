"""Optional private build server. Run one worker on an authorized source copy."""
import hmac
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from core.development.release import home
from core.tasks.orchestrator import AgentOrchestrator, ROOT
from dashboard.development import dispatch


@asynccontextmanager
async def lifespan(app):
    key = os.environ.get("DEV_SECRET", "")
    if len(key) < 32:
        raise RuntimeError("DEV_SECRET non configurato o troppo breve.")
    storage = home(ROOT) / "service"
    app.state.engine = AgentOrchestrator(storage / "tasks", storage / "reports",
                                         [ROOT / "agents"], max_parallel=1)
    try:
        yield
    finally:
        app.state.engine.shutdown()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/development")
async def development(request: Request):
    token = request.headers.get("authorization", "")
    if not hmac.compare_digest(token.encode(), ("Bearer " + os.environ["DEV_SECRET"]).encode()):
        return JSONResponse({"error": "Accesso negato."}, status_code=401)
    try:
        if len(await request.body()) > 24000:
            raise ValueError("Richiesta troppo grande.")
        data = dispatch(await request.json(), app.state.engine, service=True)
        return JSONResponse(data, headers={"Cache-Control": "no-store"})
    except (ValueError, KeyError, TypeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
