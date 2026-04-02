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
import os
from collections import defaultdict
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from supabase import Client, create_client

from convo_backend.api.routes.study_data import router as study_data_router

load_dotenv(dotenv_path=".env.local")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("study-data-api")
_supabase_client: Client | None = None

app = FastAPI(
    title="Study Data API (Transitional Wrapper)",
    version="1.1.0",
)


def _get_supabase() -> Client:
    global _supabase_client
    if _supabase_client is None:
        _supabase_client = create_client(
            os.environ["SUPABASE_URL"],
            os.environ["SUPABASE_SERVICE_ROLE_KEY"],
        )
    return _supabase_client


def score_to_label(score: float) -> str:
    if score <= -0.25:
        return "Negative"
    if score >= 0.25:
        return "Positive"
    return "Neutral"


@app.get("/api/studies/{study_id}/sentiment/summary")
async def get_study_sentiment_summary(study_id: str):
    """
    Backward-compatible sentiment summary shape kept for transitional callers.
    """
    try:
        supabase = _get_supabase()
        resp = (
            supabase.table("question_sentiment_aggregates")
            .select("question_index, avg_score, dominant_label, participant_response_id")
            .eq("study_id", study_id)
            .execute()
        )
        rows = resp.data or []
    except Exception as exc:
        logger.error("DB error fetching study sentiment summary for %s: %s", study_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error",
        ) from exc

    if not rows:
        overall_score = 0.0
        return {
            "study_id": study_id,
            "participant_count": 0,
            "overall_score": overall_score,
            "overall_label": score_to_label(overall_score),
            "questions": [],
        }

    by_q: dict[int, dict[str, Any]] = defaultdict(
        lambda: {"scores": [], "labels": defaultdict(int), "participants": set()}
    )
    all_scores: list[float] = []
    all_participants: set[str] = set()

    for row in rows:
        q_idx = row["question_index"]
        score = float(row["avg_score"])
        label = row["dominant_label"]
        participant_id = row["participant_response_id"]

        by_q[q_idx]["scores"].append(score)
        by_q[q_idx]["labels"][label] += 1
        by_q[q_idx]["participants"].add(participant_id)
        all_scores.append(score)
        all_participants.add(participant_id)

    questions_out = []
    for q_idx in sorted(by_q.keys()):
        data = by_q[q_idx]
        scores = data["scores"]
        mean_score = round(sum(scores) / len(scores), 4) if scores else 0.0
        questions_out.append(
            {
                "question_index": q_idx,
                "mean_score": mean_score,
                "participant_count": len(data["participants"]),
                "label_distribution": dict(data["labels"]),
            }
        )

    overall_score = round(sum(all_scores) / len(all_scores), 4) if all_scores else 0.0
    return {
        "study_id": study_id,
        "participant_count": len(all_participants),
        "overall_score": overall_score,
        "overall_label": score_to_label(overall_score),
        "questions": questions_out,
    }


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
