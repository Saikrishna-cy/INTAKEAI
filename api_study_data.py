"""
FastAPI service for sentiment retrieval and branching rule CRUD.

Endpoints:
  GET  /api/participants/{participant_id}/sentiment
  GET  /api/studies/{study_id}/sentiment/summary
  GET  /api/studies/{study_id}/questions/{question_id}/branching-rules
  PUT  /api/studies/{study_id}/questions/{question_id}/branching-rules
  GET  /api/studies/{study_id}/branching-rules

Port: 8002
"""

from __future__ import annotations

import os
import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator, model_validator
from supabase import create_client, Client

load_dotenv(dotenv_path=".env.local")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("study-data-api")

app = FastAPI(title="Study Data API", version="1.0.0")

# ---------------------------------------------------------------------------
# Supabase helper (sync client, same as the rest of the codebase)
# ---------------------------------------------------------------------------

def _get_supabase() -> Client:
    url = os.environ["SUPABASE_URL"]
    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    return create_client(url, key)


def score_to_label(score: float) -> str:
    """Map a numeric sentiment score to the frontend display label."""
    if score <= -0.6:
        return "Very Negative"
    if score <= -0.2:
        return "Negative"
    if score < 0.2:
        return "Neutral"
    if score < 0.6:
        return "Positive"
    return "Very Positive"


# ---------------------------------------------------------------------------
# Branching rule validation models
# ---------------------------------------------------------------------------

VALID_CONDITION_TYPES = {
    "sentiment_below",
    "sentiment_above",
    "keyword_present",
    "keyword_absent",
    "answer_length_short",
    "answer_length_long",
    "custom",
}

THRESHOLD_REQUIRED = {"sentiment_below", "sentiment_above", "answer_length_short", "answer_length_long"}
KEYWORDS_REQUIRED = {"keyword_present", "keyword_absent"}


class BranchCondition(BaseModel):
    type: str
    threshold: Optional[float] = None
    keywords: Optional[List[str]] = None

    @field_validator("type")
    @classmethod
    def validate_type(cls, v: str) -> str:
        if v not in VALID_CONDITION_TYPES:
            raise ValueError(
                f"Invalid condition type '{v}'. Must be one of: {sorted(VALID_CONDITION_TYPES)}"
            )
        return v

    @model_validator(mode="after")
    def validate_condition_fields(self) -> "BranchCondition":
        if self.type in THRESHOLD_REQUIRED and self.threshold is None:
            raise ValueError(f"Condition type '{self.type}' requires a 'threshold' value.")
        if self.type in KEYWORDS_REQUIRED:
            if not self.keywords:
                raise ValueError(f"Condition type '{self.type}' requires a non-empty 'keywords' list.")
        return self


class AddQuestion(BaseModel):
    """A follow-up question to dynamically insert into the interview flow."""
    question: str

    @field_validator("question")
    @classmethod
    def question_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("'question' must be a non-empty string.")
        return v.strip()


class BranchRule(BaseModel):
    rule_id: str
    conditions: List[BranchCondition]
    condition_logic: Optional[str] = "AND"
    skip_questions: Optional[List[int]] = None
    add_questions: Optional[List[AddQuestion]] = None
    goto_question: Optional[int] = None
    priority: Optional[int] = 0

    @field_validator("conditions")
    @classmethod
    def conditions_not_empty(cls, v: List) -> List:
        if not v:
            raise ValueError("'conditions' must be a non-empty list.")
        return v

    @model_validator(mode="after")
    def validate_has_action(self) -> "BranchRule":
        has_skip = bool(self.skip_questions)
        has_add = bool(self.add_questions)
        has_goto = self.goto_question is not None
        if not (has_skip or has_add or has_goto):
            raise ValueError(
                "Each rule must define at least one action: 'skip_questions', 'add_questions', or 'goto_question'."
            )
        return self


class BranchingRulesRequest(BaseModel):
    branching_rules: List[BranchRule]


# ---------------------------------------------------------------------------
# Sentiment endpoints
# ---------------------------------------------------------------------------

@app.get("/api/participants/{participant_id}/sentiment")
async def get_participant_sentiment(participant_id: str):
    """
    Return the full sentiment report for one participant session.
    Combines per-utterance rows with per-question aggregates.
    """
    supabase = _get_supabase()
    try:
        agg_resp = (
            supabase.table("question_sentiment_aggregates")
            .select("*")
            .eq("participant_response_id", participant_id)
            .order("question_index")
            .execute()
        )
        utterance_resp = (
            supabase.table("interview_sentiment_results")
            .select("question_index, sentiment_label, sentiment_score, confidence, spoken_at")
            .eq("participant_response_id", participant_id)
            .order("spoken_at")
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error fetching sentiment for {participant_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    if not agg_resp.data:
        raise HTTPException(status_code=404, detail="No sentiment data found for this participant.")

    # Group utterances by question_index
    utterances_by_q: Dict[int, List] = defaultdict(list)
    for row in (utterance_resp.data or []):
        utterances_by_q[row["question_index"]].append({
            "label": row["sentiment_label"],
            "score": row["sentiment_score"],
            "confidence": row["confidence"],
            "spoken_at": row["spoken_at"],
        })

    overall_scores = [r["avg_score"] for r in agg_resp.data]
    overall_score = round(sum(overall_scores) / len(overall_scores), 4) if overall_scores else 0.0

    questions_out = []
    for agg in agg_resp.data:
        q_idx = agg["question_index"]
        questions_out.append({
            "question_index": q_idx,
            "question_id": agg.get("question_id"),
            "avg_score": agg["avg_score"],
            "dominant_label": agg["dominant_label"],
            "utterance_count": agg["utterance_count"],
            "utterances": utterances_by_q.get(q_idx, []),
        })

    return {
        "participant_response_id": participant_id,
        "overall_score": overall_score,
        "overall_label": score_to_label(overall_score),
        "questions": questions_out,
    }


@app.get("/api/studies/{study_id}/sentiment/summary")
async def get_study_sentiment_summary(study_id: str):
    """
    Return aggregated sentiment across all participants for a study.
    Grouped by question_index with mean score and label distribution.
    """
    supabase = _get_supabase()
    try:
        eligible_resp = (
            supabase.table("studies_participant_responses")
            .select("id, content")
            .eq("study_id", study_id)
            .eq("include_in_analysis", True)
            .eq("is_complete", True)
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error fetching eligible responses for study {study_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    eligible_rows = eligible_resp.data or []
    eligible_response_ids = [
        row["id"]
        for row in eligible_rows
        if not (
            isinstance(row.get("content"), dict)
            and row["content"].get("preview_mode") is True
        )
    ]

    if not eligible_response_ids:
        return {
            "study_id": study_id,
            "participant_count": 0,
            "overall_score": 0.0,
            "overall_label": score_to_label(0.0),
            "questions": [],
        }

    try:
        resp = (
            supabase.table("question_sentiment_aggregates")
            .select("question_index, avg_score, dominant_label, participant_response_id")
            .eq("study_id", study_id)
            .in_("participant_response_id", eligible_response_ids)
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error fetching study sentiment summary for {study_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    rows = resp.data or []
    if not rows:
        return {
            "study_id": study_id,
            "participant_count": 0,
            "overall_score": 0.0,
            "overall_label": score_to_label(0.0),
            "questions": [],
        }

    # Aggregate per question
    by_q: Dict[int, Dict[str, Any]] = defaultdict(lambda: {"scores": [], "labels": defaultdict(int), "participants": set()})
    for row in rows:
        q_idx = row["question_index"]
        by_q[q_idx]["scores"].append(row["avg_score"])
        by_q[q_idx]["labels"][row["dominant_label"]] += 1
        by_q[q_idx]["participants"].add(row["participant_response_id"])

    all_participants = {row["participant_response_id"] for row in rows}

    questions_out = []
    for q_idx in sorted(by_q.keys()):
        data = by_q[q_idx]
        scores = data["scores"]
        mean_score = round(sum(scores) / len(scores), 4) if scores else 0.0
        questions_out.append({
            "question_index": q_idx,
            "mean_score": mean_score,
            "mean_label": score_to_label(mean_score),
            "participant_count": len(data["participants"]),
            "label_distribution": dict(data["labels"]),
        })

    # Weight by actual participant-question data points, not question count
    all_individual_scores = [score for data in by_q.values() for score in data["scores"]]
    study_overall_score = round(sum(all_individual_scores) / len(all_individual_scores), 4) if all_individual_scores else 0.0

    return {
        "study_id": study_id,
        "participant_count": len(all_participants),
        "overall_score": study_overall_score,
        "overall_label": score_to_label(study_overall_score),
        "questions": questions_out,
    }


# ---------------------------------------------------------------------------
# Branching rule endpoints
# ---------------------------------------------------------------------------

@app.get("/api/studies/{study_id}/questions/{question_id}/branching-rules")
async def get_question_branching_rules(study_id: str, question_id: str):
    """Return the branching_rules JSONB array for one question."""
    supabase = _get_supabase()
    try:
        resp = (
            supabase.table("studies_questions")
            .select("id, branching_rules")
            .eq("id", question_id)
            .eq("study_id", study_id)
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error fetching branching rules for question {question_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    if not resp.data:
        raise HTTPException(status_code=404, detail="Question not found.")

    row = resp.data[0]
    return {
        "question_id": row["id"],
        "branching_rules": row.get("branching_rules") or [],
    }


@app.put("/api/studies/{study_id}/questions/{question_id}/branching-rules")
async def set_question_branching_rules(
    study_id: str,
    question_id: str,
    body: BranchingRulesRequest,
):
    """
    Replace the full branching_rules array for a question.
    Validates each rule before writing to the DB.
    """
    supabase = _get_supabase()

    # Confirm the question exists and belongs to this study
    try:
        check = (
            supabase.table("studies_questions")
            .select("id")
            .eq("id", question_id)
            .eq("study_id", study_id)
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error checking question {question_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    if not check.data:
        raise HTTPException(status_code=404, detail="Question not found.")

    # Serialize rules back to plain dicts for JSONB storage
    rules_payload = [rule.model_dump(exclude_none=False) for rule in body.branching_rules]

    try:
        resp = (
            supabase.table("studies_questions")
            .update({"branching_rules": rules_payload})
            .eq("id", question_id)
            .eq("study_id", study_id)
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error updating branching rules for question {question_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    updated_row = resp.data[0] if resp.data else {}
    return {
        "question_id": question_id,
        "branching_rules": updated_row.get("branching_rules") or rules_payload,
    }


@app.get("/api/studies/{study_id}/branching-rules")
async def get_study_branching_rules(study_id: str):
    """
    Return branching rules for ALL questions in a study (for the study editor overview).
    Ordered by question order.
    """
    supabase = _get_supabase()
    try:
        resp = (
            supabase.table("studies_questions")
            .select("id, order, question, branching_rules")
            .eq("study_id", study_id)
            .order("order")
            .execute()
        )
    except Exception as e:
        logger.error(f"DB error fetching study branching rules for {study_id}: {e}")
        raise HTTPException(status_code=500, detail="Database error")

    questions_out = []
    for row in (resp.data or []):
        questions_out.append({
            "question_id": row["id"],
            "order": row.get("order"),
            "question": row.get("question", ""),
            "branching_rules": row.get("branching_rules") or [],
        })

    return {
        "study_id": study_id,
        "questions": questions_out,
    }


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health")
async def health_check():
    return {"status": "healthy", "service": "study-data-api"}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002, log_level="info")
