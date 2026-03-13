"""
API endpoint for handling study translation requests from database triggers.
This endpoint receives requests when new studies are created and queues them
for background translation.
"""

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import logging
import asyncio
import os

from convo_backend.api.routes.chat_interviews import router as chat_interviews_router
from convo_backend.collect.translation.background_translator import get_translation_service

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("translation-api")

# Create FastAPI app
app = FastAPI(title="Translation API", version="1.0.0")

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

# Mount chat interview endpoints for the text-based interview runtime.
app.include_router(chat_interviews_router)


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
    background_tasks: BackgroundTasks
):
    """
    Endpoint to queue a study for background translation.
    Called by database trigger when a new study is created.

    Args:
        request: Translation request with study details
        background_tasks: FastAPI background tasks handler

    Returns:
        JSON response with status
    """
    try:
        logger.info(f"Received translation request for study {request.study_id}")

        # Get the translation service
        service = await get_translation_service()

        # Queue the translation job
        await service.queue_translation(
            study_id=request.study_id,
            study_language=request.study_language
        )

        # Start the worker if not already running
        if not service._is_running:
            background_tasks.add_task(service.start_worker)
            logger.info("Started background translation worker")

        return JSONResponse(
            status_code=200,
            content={
                "status": "success",
                "message": f"Translation queued for study {request.study_id}",
                "study_language": request.study_language,
                "manual_trigger": request.manual_trigger
            }
        )

    except Exception as e:
        logger.error(f"Failed to queue translation for study {request.study_id}: {e}")
        # Return success anyway so we don't block study creation
        return JSONResponse(
            status_code=200,
            content={
                "status": "error",
                "message": str(e),
                "study_id": request.study_id
            }
        )


@app.get("/api/translation-status/{study_id}")
async def get_translation_status(study_id: str):
    """
    Get the translation status for a specific study.

    Args:
        study_id: UUID of the study

    Returns:
        JSON response with translation status
    """
    try:
        # This would check the database for translation progress
        # For now, return a placeholder
        return JSONResponse(
            status_code=200,
            content={
                "study_id": study_id,
                "status": "pending",
                "message": "Translation status endpoint not fully implemented"
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "translation-api"}


if __name__ == "__main__":
    import uvicorn
    # Run the API server
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8001,  # Different port from main agent
        log_level="info"
    )
