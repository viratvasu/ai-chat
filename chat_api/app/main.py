"""Chat API entrypoint. Routes wired up incrementally."""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from llm_observer import metrics_app

from .config import settings

logging.basicConfig(level=settings.log_level)

app = FastAPI(title="ai-chat • Chat API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # tighten in production
    allow_methods=["*"],
    allow_headers=["*"],
)

# Prometheus scrape endpoint
app.mount("/metrics", metrics_app)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


from .routes import chat, conversations, models  # noqa: E402

app.include_router(conversations.router)
app.include_router(chat.router)
app.include_router(models.router)
