"""
Transitional study-data API wrapper.

Purpose
-------
This file is kept temporarily so existing deployment or direct callers do not
break while the real study-data logic is moved into:

    - src/convo_backend/api/routes/study_data.py
    - src/convo_backend/services/study_data_service.py
    - src/convo_backend/api/schemas/study_data.py

Planned future state
--------------------
Delete this file once all callers use the unified packaged API app.
"""

from __future__ import annotations

import logging

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from convo_backend.api.routes.study_data import router as study_data_router

load_dotenv(dotenv_path=".env.local")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("study-data-api")

app = FastAPI(
    title="Study Data API (Transitional Wrapper)",
    version="1.1.0",
)

app.include_router(study_data_router)


@app.get("/health")
async def health_check():
    return JSONResponse(
        status_code=200,
        content={
            "status": "healthy",
            "service": "study-data-api-wrapper",
            "mode": "transitional",
        },
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8002,
        log_level="info",
    )
