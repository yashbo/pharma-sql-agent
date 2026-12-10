import json
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import llm, ratelimit
from .agent import ask
from .schema import SCHEMA_DOC

log = logging.getLogger("pharma_sql_agent")
STATIC = Path(__file__).resolve().parent.parent / "static"

EXAMPLES = [
    "Which 10 drugs cost Medicare Part D the most in 2024?",
    "When does the last patent on Ozempic expire?",
    "Which brands with over $1B Part D spend in 2024 have no approved generic yet?",
    "Which companies hold the most approved generic (ANDA) products?",
    "How did Eliquis Part D spend change from 2019 to 2024?",
    "Which drugs had the most Paragraph IV patent challenges?",
]

app = FastAPI(title="Pharma SQL Agent")


class Previous(BaseModel):
    question: str = Field(max_length=500)
    sql: str = Field(max_length=4000)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    previous: Previous | None = None


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/examples")
def examples() -> list[str]:
    return EXAMPLES


@app.get("/api/schema")
def schema() -> dict:
    return {"schema": SCHEMA_DOC}


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


@app.post("/api/ask")
async def ask_endpoint(req: AskRequest, request: Request):
    ok, why = ratelimit.allow(_client_ip(request))
    if not ok:
        return JSONResponse({"detail": why}, status_code=429)

    async def events():
        if not llm.has_key():
            yield json.dumps({"type": "error", "message": "The demo isn't configured with an API key yet."}) + "\n"
            return
        try:
            async for event in ask(req.question, req.previous.model_dump() if req.previous else None):
                yield json.dumps(event, default=str) + "\n"
        except llm.BadKey:
            log.exception("authentication failed")
            yield json.dumps({"type": "error", "message": "The demo's API key was rejected."}) + "\n"
        except llm.RateLimited:
            yield json.dumps({"type": "error", "message": "The free model quota is used up for now. Please retry in a minute (or tomorrow)."}) + "\n"
        except Exception:
            log.exception("ask failed")
            yield json.dumps({"type": "error", "message": "Something went wrong reaching the model. Please retry."}) + "\n"

    return StreamingResponse(events(), media_type="application/x-ndjson")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
