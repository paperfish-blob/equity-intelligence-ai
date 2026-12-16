"""AI Leader Analyst API."""
import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

load_dotenv()

from app import db  # noqa: E402
from app.config import settings  # noqa: E402
from app.routers import briefs, metrics, prices, runs  # noqa: E402
from app.pipeline.run import has_credentials  # noqa: E402

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    # A run interrupted by a restart can't resume; mark it failed so "Run now" isn't blocked.
    with db.connect() as c:
        c.execute("UPDATE runs SET status = 'failed', error = 'interrupted by restart' WHERE status = 'running'")
    yield


app = FastAPI(title="AI Leader Analyst API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "http://localhost:5180").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(runs.router)
app.include_router(briefs.router)
app.include_router(metrics.router)
app.include_router(prices.router)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "llm": has_credentials(), "provider": settings().provider}
