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


async def persist_to_analysis_tables(
    supabase,
    participant_response_id: str,
    report: dict,
    question_id_map: dict,
) -> None:
    """
    Write overall and per-question sentiment to Analysis_Participant and Analysis_questions.
    Called immediately after persist_sentiment_report(), at session end.

    Args:
        supabase: async Supabase client
        participant_response_id: studies_participant_responses.id for this session
        report: dict from orchestrator.get_sentiment_report()
        question_id_map: {question_index (int): question_uuid (str)}
    """
    if not report:
        return

    overall_score = report.get("overall_score", 0.0)
    per_question = report.get("per_question", {})

    # 1. Write overall participant sentiment
    try:
        await supabase.table("Analysis_Participant").upsert(
            {"Participant_id": participant_response_id, "sentiment": float(overall_score)},
            on_conflict="Participant_id",
        ).execute()
        logger.info(f"[SentimentStorage] Wrote Analysis_Participant for {participant_response_id}")
    except Exception as e:
        logger.error(f"[SentimentStorage] Failed to write Analysis_Participant: {e}")
        raise

    # 2. Write per-question sentiment rows (one row per question answered)
    q_rows = []
    for q_idx, summary in per_question.items():
        question_id = question_id_map.get(int(q_idx))
        if not question_id:
            continue  # Skip dynamic/branching questions with no studies_questions UUID
        q_rows.append({
            "Participant_id": participant_response_id,  # participant/session identifier
            "question_id": question_id,                 # question UUID
            "Sentiment": float(summary.get("avg_score", 0.0)),
        })

    if q_rows:
        try:
            await supabase.table("Analysis_questions").upsert(
                q_rows,
                on_conflict="Participant_id,question_id",
            ).execute()
            logger.info(f"[SentimentStorage] Wrote {len(q_rows)} Analysis_questions rows")
        except Exception as e:
            logger.error(
                f"[SentimentStorage] Failed to write Analysis_questions: {e} "
                f"(likely FK constraint mismatch on Participant_id — DB schema needs migration)"
            )
            # Don't raise — FK schema bug should not block upstream sentiment persistence
