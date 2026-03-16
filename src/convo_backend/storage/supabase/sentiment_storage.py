"""Persist sentiment engine results to Supabase at session end."""
from __future__ import annotations

import logging

logger = logging.getLogger("convo-sentiment-storage")


async def persist_sentiment_report(
    supabase,
    participant_response_id: str,
    study_id: str,
    report: dict,
) -> None:
    """
    Write sentiment results to interview_sentiment_results and question_sentiment_aggregates.
    Called once at session end, BEFORE engine shutdown (engines must still be alive).

    Args:
        supabase: async Supabase client (AsyncClient)
        participant_response_id: studies_participant_responses.id for this session
        study_id: studies.id for this session
        report: dict from orchestrator.get_sentiment_report()
    """
    if not report:
        return

    timeline = report.get("timeline", [])
    per_question = report.get("per_question", {})

    # 1. Insert per-utterance rows (batch)
    utterance_rows = []
    for entry in timeline:
        q_idx = entry.get("question_index")
        utterance_rows.append({
            "participant_response_id": participant_response_id,
            "study_id": study_id,
            "question_index": q_idx or 0,
            "sentiment_label": entry.get("label", "neutral"),
            "sentiment_score": float(entry.get("score", 0.0)),
            "confidence": float(entry.get("confidence", 0.0)),
            "utterance_preview": (entry.get("text_preview") or "")[:80],
        })

    if utterance_rows:
        try:
            await supabase.table("interview_sentiment_results").insert(utterance_rows).execute()
            logger.info(f"[SentimentStorage] Persisted {len(utterance_rows)} utterance rows")
        except Exception as e:
            logger.error(f"[SentimentStorage] Failed to insert utterance rows: {e}")
            raise  # Propagate so caller knows utterances were not persisted

    # 2. Upsert per-question aggregates
    agg_rows = []
    for q_idx, summary in per_question.items():
        agg_rows.append({
            "participant_response_id": participant_response_id,
            "study_id": study_id,
            "question_index": int(q_idx),
            "avg_score": float(summary.get("avg_score", 0.0)),
            "dominant_label": summary.get("dominant_label", "neutral"),
            "utterance_count": int(summary.get("count", 0)),
        })

    if agg_rows:
        try:
            await supabase.table("question_sentiment_aggregates").upsert(
                agg_rows, on_conflict="participant_response_id,question_index"
            ).execute()
            logger.info(f"[SentimentStorage] Upserted {len(agg_rows)} aggregate rows")
        except Exception as e:
            logger.error(f"[SentimentStorage] Failed to upsert aggregates: {e}")
            raise  # Propagate so caller knows sentiment aggregates were not persisted
