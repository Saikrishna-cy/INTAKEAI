"""
Transitional translation API wrapper.

Purpose
-------
This file is kept temporarily so existing deployment and trigger paths do not
break while the backend is consolidated under:

    src/convo_backend/api/

Important change
----------------
This file is no longer the host for chat interview routes.
Chat interviews, clips, highlight reels, study data, and health should live in
the unified API app/route tree instead.

Scope of this file now
----------------------
- translation queue endpoint
- translation status endpoint
- optional local health endpoint for this translation wrapper

Planned future state
--------------------
Delete this file once all callers are migrated to the unified API app.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from convo_backend.collect.translation.background_translator import (
    get_translation_service,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("translation-api")

app = FastAPI(
    title="Translation API (Transitional Wrapper)",
    version="1.1.0",
)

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

allowed_origins = list(dict.fromkeys(default_allowed_origins + configured_allowed_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TranslateStudyRequest(BaseModel):
    """Request model for study translation."""
    study_id: str
    study_language: str
    study_name: Optional[str] = None
    created_at: Optional[datetime] = None
    manual_trigger: bool = False


@app.post("/api/translate-study")
async def translate_study(
    request: TranslateStudyRequest,
    background_tasks: BackgroundTasks,
):
    """
    Queue a study for background translation.

    This endpoint is primarily used by database-triggered or operational flows.
    It intentionally returns HTTP 200 even on queueing failure so study creation
    is not blocked by translation subsystem issues.
    """
    try:
        logger.info(
            "Received translation request for study_id=%s language=%s manual_trigger=%s",
            request.study_id,
            request.study_language,
            request.manual_trigger,
        )

        service = await get_translation_service()

        await service.queue_translation(
            study_id=request.study_id,
            study_language=request.study_language,
        )

        if not service._is_running:
            background_tasks.add_task(service.start_worker)
            logger.info("Started background translation worker")

        return JSONResponse(
            status_code=200,
            content={
                "status": "success",
                "message": f"Translation queued for study {request.study_id}",
                "study_id": request.study_id,
                "study_language": request.study_language,
                "manual_trigger": request.manual_trigger,
            },
        )

    except Exception as exc:
        logger.error(
            "Failed to queue translation for study_id=%s: %s",
            request.study_id,
            exc,
        )

        # Preserve old non-blocking behavior for upstream callers.
        return JSONResponse(
            status_code=200,
            content={
                "status": "error",
                "message": str(exc),
                "study_id": request.study_id,
            },
        )


@app.get("/api/translation-status/{study_id}")
async def get_translation_status(study_id: str):
    """
    Return translation status for a study.

    This remains a placeholder until status retrieval is moved into the unified
    study-data or translation route family.
    """
    try:
        return JSONResponse(
            status_code=200,
            content={
                "study_id": study_id,
                "status": "pending",
                "message": "Translation status endpoint not fully implemented",
            },
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/health")
async def health_check():
    """
    Transitional wrapper health endpoint.

    Note:
    The canonical backend health endpoint should move to:
        src/convo_backend/api/routes/health.py
    """
    return {
        "status": "healthy",
        "service": "translation-api-wrapper",
        "mode": "transitional",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8001,
        log_level="info",
    )