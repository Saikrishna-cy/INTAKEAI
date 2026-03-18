from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, status

from convo_backend.api.schemas.study_data import BranchingRulesRequest
from convo_backend.services.study_data_service import StudyDataService

logger = logging.getLogger("study-data-routes")

router = APIRouter(tags=["study-data"])
study_data_service = StudyDataService()


@router.get("/api/participants/{participant_id}/sentiment")
async def get_participant_sentiment(participant_id: str):
    """
    Return the full sentiment report for one participant session.
    Combines per-utterance rows with per-question aggregates.
    """
    try:
        result = await study_data_service.get_participant_sentiment(participant_id)

        if not result.get("found"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No sentiment data found for this participant.",
            )

        result.pop("found", None)
        return result

    except HTTPException:
        raise
    except Exception as exc:
        logger.error("DB error fetching sentiment for %s: %s", participant_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error",
        ) from exc


@router.get("/api/studies/{study_id}/sentiment/summary")
async def get_study_sentiment_summary(study_id: str):
    """
    Return aggregated sentiment across all participants for a study.
    Grouped by question_index with mean score and label distribution.
    """
    try:
        return await study_data_service.get_study_sentiment_summary(study_id)

    except Exception as exc:
        logger.error("DB error fetching study sentiment summary for %s: %s", study_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error",
        ) from exc


@router.get("/api/studies/{study_id}/questions/{question_id}/branching-rules")
async def get_question_branching_rules(study_id: str, question_id: str):
    """
    Return the branching_rules JSONB array for one question.
    """
    try:
        result = await study_data_service.get_question_branching_rules(study_id, question_id)

        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Question not found.",
            )

        return result

    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "DB error fetching branching rules for question %s: %s",
            question_id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error",
        ) from exc


@router.put("/api/studies/{study_id}/questions/{question_id}/branching-rules")
async def set_question_branching_rules(
    study_id: str,
    question_id: str,
    body: BranchingRulesRequest,
):
    """
    Replace the full branching_rules array for a question.
    Validates each rule before writing to the DB.
    """
    try:
        rules_payload = [rule.model_dump(exclude_none=False) for rule in body.branching_rules]

        result = await study_data_service.set_question_branching_rules(
            study_id=study_id,
            question_id=question_id,
            rules_payload=rules_payload,
        )

        if result is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Question not found.",
            )

        return result

    except HTTPException:
        raise
    except Exception as exc:
        logger.error(
            "DB error updating branching rules for question %s: %s",
            question_id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error",
        ) from exc


@router.get("/api/studies/{study_id}/branching-rules")
async def get_study_branching_rules(study_id: str):
    """
    Return branching rules for all questions in a study.
    Ordered by question order.
    """
    try:
        return await study_data_service.get_study_branching_rules(study_id)

    except Exception as exc:
        logger.error("DB error fetching study branching rules for %s: %s", study_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database error",
        ) from exc