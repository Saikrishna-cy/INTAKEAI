from __future__ import annotations

import asyncio
import logging
import os
from collections import defaultdict
from typing import Any, Dict, List

from supabase import Client, create_client

logger = logging.getLogger("study-data-service")


class StudyDataService:
    """
    Service layer for study-data endpoints.

    Responsibilities
    ----------------
    - fetch participant sentiment detail
    - fetch study sentiment summary
    - fetch question branching rules
    - update question branching rules
    - fetch all branching rules for a study
    """

    def __init__(self) -> None:
        self._supabase: Client | None = None
        self._supabase_lock = asyncio.Lock()

    async def _get_supabase(self) -> Client:
        if self._supabase is None:
            async with self._supabase_lock:
                if self._supabase is None:
                    url = os.environ["SUPABASE_URL"]
                    key = os.environ["SUPABASE_SERVICE_ROLE_KEY"]
                    self._supabase = create_client(url, key)
        return self._supabase

    async def get_participant_sentiment(self, participant_id: str) -> Dict[str, Any]:
        supabase = await self._get_supabase()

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

        if not agg_resp.data:
            return {
                "participant_response_id": participant_id,
                "overall_score": 0.0,
                "questions": [],
                "found": False,
            }

        utterances_by_q: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        for row in utterance_resp.data or []:
            utterances_by_q[row["question_index"]].append(
                {
                    "label": row["sentiment_label"],
                    "score": row["sentiment_score"],
                    "confidence": row["confidence"],
                    "spoken_at": row["spoken_at"],
                }
            )

        overall_scores = [row["avg_score"] for row in agg_resp.data]
        overall_score = round(sum(overall_scores) / len(overall_scores), 4) if overall_scores else 0.0

        questions_out = []
        for agg in agg_resp.data:
            q_idx = agg["question_index"]
            questions_out.append(
                {
                    "question_index": q_idx,
                    "question_id": agg.get("question_id"),
                    "avg_score": agg["avg_score"],
                    "dominant_label": agg["dominant_label"],
                    "utterance_count": agg["utterance_count"],
                    "utterances": utterances_by_q.get(q_idx, []),
                }
            )

        return {
            "participant_response_id": participant_id,
            "overall_score": overall_score,
            "questions": questions_out,
            "found": True,
        }

    async def get_study_sentiment_summary(self, study_id: str) -> Dict[str, Any]:
        supabase = await self._get_supabase()

        resp = (
            supabase.table("question_sentiment_aggregates")
            .select("question_index, avg_score, dominant_label, participant_response_id")
            .eq("study_id", study_id)
            .execute()
        )

        rows = resp.data or []
        if not rows:
            return {
                "study_id": study_id,
                "participant_count": 0,
                "questions": [],
            }

        by_q: Dict[int, Dict[str, Any]] = defaultdict(
            lambda: {"scores": [], "labels": defaultdict(int), "participants": set()}
        )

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
            questions_out.append(
                {
                    "question_index": q_idx,
                    "mean_score": mean_score,
                    "participant_count": len(data["participants"]),
                    "label_distribution": dict(data["labels"]),
                }
            )

        return {
            "study_id": study_id,
            "participant_count": len(all_participants),
            "questions": questions_out,
        }

    async def get_question_branching_rules(
        self,
        study_id: str,
        question_id: str,
    ) -> Dict[str, Any] | None:
        supabase = await self._get_supabase()

        resp = (
            supabase.table("studies_questions")
            .select("id, branching_rules")
            .eq("id", question_id)
            .eq("study_id", study_id)
            .execute()
        )

        if not resp.data:
            return None

        row = resp.data[0]
        return {
            "question_id": row["id"],
            "branching_rules": row.get("branching_rules") or [],
        }

    async def set_question_branching_rules(
        self,
        study_id: str,
        question_id: str,
        rules_payload: List[Dict[str, Any]],
    ) -> Dict[str, Any] | None:
        supabase = await self._get_supabase()

        check = (
            supabase.table("studies_questions")
            .select("id")
            .eq("id", question_id)
            .eq("study_id", study_id)
            .execute()
        )

        if not check.data:
            return None

        resp = (
            supabase.table("studies_questions")
            .update({"branching_rules": rules_payload})
            .eq("id", question_id)
            .eq("study_id", study_id)
            .execute()
        )

        updated_row = resp.data[0] if resp.data else {}
        return {
            "question_id": question_id,
            "branching_rules": updated_row.get("branching_rules") or rules_payload,
        }

    async def get_study_branching_rules(self, study_id: str) -> Dict[str, Any]:
        supabase = await self._get_supabase()

        resp = (
            supabase.table("studies_questions")
            .select("id, order, question, branching_rules")
            .eq("study_id", study_id)
            .order("order")
            .execute()
        )

        questions_out = []
        for row in resp.data or []:
            questions_out.append(
                {
                    "question_id": row["id"],
                    "order": row.get("order"),
                    "question": row.get("question", ""),
                    "branching_rules": row.get("branching_rules") or [],
                }
            )

        return {
            "study_id": study_id,
            "questions": questions_out,
        }
