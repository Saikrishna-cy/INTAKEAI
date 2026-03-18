from __future__ import annotations

import logging
import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from convo_backend.api.routes.chat_interviews import router as chat_interviews_router
from convo_backend.api.routes.clips import router as clips_router
from convo_backend.api.routes.health import router as health_router
from convo_backend.api.routes.highlight_reels import router as highlight_reels_router
from convo_backend.api.routes.study_data import router as study_data_router

load_dotenv(dotenv_path=".env.local")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("convo-api-app")


def _build_allowed_origins() -> list[str]:
    default_allowed_origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://getconvo.ai",
        "https://www.getconvo.ai",
    ]
    configured_allowed_origins = [
        origin.strip()
        for origin in os.getenv("ALLOWED_ORIGINS", "").split(",")
        if origin.strip()
    ]
    return list(dict.fromkeys(default_allowed_origins + configured_allowed_origins))


def create_app() -> FastAPI:
    app = FastAPI(
        title="Convo Backend API",
        version="1.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_build_allowed_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(chat_interviews_router)
    app.include_router(study_data_router)
    app.include_router(clips_router)
    app.include_router(highlight_reels_router)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "convo_backend.api.app:app",
        host="0.0.0.0",
        port=8001,
        log_level="info",
        reload=False,
    )