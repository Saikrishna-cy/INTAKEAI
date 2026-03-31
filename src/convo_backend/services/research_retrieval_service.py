from __future__ import annotations

"""
Research Assistant retrieval service (MVP fan-out approach).

Why this exists
---------------
The backend currently does not show a dedicated RAG / retrieval pipeline for
the account-level Research Assistant. This service provides the first retrieval
core for that domain using a conservative, testable MVP strategy:

1. iterate selected datasets
2. fetch candidate response/transcript records per dataset
3. normalize each candidate into a common source-unit shape
4. score candidates against the user question
5. merge all candidates across datasets
6. globally rerank them
7. trim to a bounded source/context budget

What this service does
----------------------
- fan-out retrieval across selected datasets
- source normalization
- lightweight lexical scoring
- merged ranking across studies
- context-budget trimming

What this service does NOT do
-----------------------------
- permission checks (handled by DatasetScopeService)
- HTTP behavior
- LLM answer generation
- final citation rendering
- clip creation / playback logic

Important note
--------------
Because there is no visible global vector index in the current backend, this
service intentionally implements:
- multi-query fan-out
- not unified cross-account indexing

This is meant to be safe, understandable, and easy to replace later with a
stronger retrieval substrate once a unified index exists.
"""

from dataclasses import dataclass, field
import math
import re
from typing import Any, Optional


@dataclass(slots=True, frozen=True)
class RetrievedSourceUnit:
    """
    One normalized retrieved source candidate.

    Fields
    ------
    source_id:
        Stable internal source identifier for retrieval/citation mapping.
    dataset_id:
        Dataset selected by the user. For MVP this may equal study_id.
    study_id:
        Study identifier backing the source.
    project_id:
        Optional project identifier.
    account_id:
        Owning account identifier.
    response_id:
        Source response/session row identifier if available.
    source_type:
        Source type, typically "transcript" for MVP.
    quote:
        Primary text snippet used as assistant grounding.
    full_text:
        Larger normalized text body used for scoring and context building.
    source_url:
        Optional source/media URL if available.
    video_start_time / video_end_time:
        Optional playback metadata if already known.
    language:
        Optional source language.
    study_title:
        Optional human-readable study/dataset title.
    score:
        Retrieval relevance score assigned after normalization/scoring.
    metadata:
        Flexible source facts that downstream services can preserve.
    raw:
        Original storage row for debugging or future extensions.
    """

    source_id: str
    dataset_id: str
    study_id: str
    account_id: Optional[str]
    response_id: Optional[str]
    source_type: str
    quote: str
    full_text: str
    project_id: Optional[str] = None
    source_url: Optional[str] = None
    video_start_time: Optional[float] = None
    video_end_time: Optional[float] = None
    language: Optional[str] = None
    study_title: Optional[str] = None
    score: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class RetrievedContextBundle:
    """
    Final retrieval output passed to downstream answer-generation logic.

    Fields
    ------
    question:
        Original user query.
    selected_dataset_count:
        Number of datasets originally selected after scope normalization.
    resolved_dataset_count:
        Number of datasets actually queried.
    per_dataset_counts:
        Number of normalized candidates produced per dataset before trimming.
    sources:
        Final globally ranked source units after trimming.
    warnings:
        Non-fatal retrieval warnings.
    """

    question: str
    selected_dataset_count: int
    resolved_dataset_count: int
    per_dataset_counts: dict[str, int] = field(default_factory=dict)
    sources: list[RetrievedSourceUnit] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class ResearchRetrievalService:
    """
    Perform retrieval across multiple selected datasets using MVP fan-out.

    Expected collaborators
    ----------------------
    - storage:
        Should expose:
            async get_candidate_responses_for_studies(
                study_ids: list[str],
                limit_per_study: int
            ) -> list[dict]
        This service optimizes by first calling storage in batches, then
        filtering results per dataset locally.
    """

    def __init__(self, storage: Optional[Any] = None) -> None:
        self.storage = storage

    async def retrieve(
        self,
        *,
        question: str,
        scope_items: list[Any],
        top_k_per_dataset: int = 5,
        max_total_sources: int = 12,
    ) -> RetrievedContextBundle:
        """
        Retrieve and rank candidate sources across multiple datasets.

        Parameters
        ----------
        question:
            User question.
        scope_items:
            Resolved dataset scope items. Each item is expected to expose:
            - dataset_id
            - study_id
            - account_id
            - optionally project_id / title
        top_k_per_dataset:
            Per-dataset candidate budget after ranking within each dataset.
        max_total_sources:
            Final global cap across all merged sources.

        Returns
        -------
        RetrievedContextBundle
            Ranked and trimmed retrieval result.

        Raises
        ------
        ValueError
            If inputs are invalid.
        RuntimeError
            If storage is missing or malformed.
        """
        normalized_question = self._normalize_question(question)

        if not isinstance(scope_items, list) or not scope_items:
            raise ValueError("scope_items must contain at least one dataset")

        if not isinstance(top_k_per_dataset, int) or top_k_per_dataset <= 0:
            raise ValueError("top_k_per_dataset must be a positive integer")

        if not isinstance(max_total_sources, int) or max_total_sources <= 0:
            raise ValueError("max_total_sources must be a positive integer")

        if self.storage is None:
            raise RuntimeError("retrieval storage is required")

        # Batch-fetch candidate responses across all studies once for efficiency.
        # We over-fetch per study because later lexical ranking and trimming are
        # applied at the service layer.
        study_ids = [
            self._safe_attr(scope_item, "study_id")
            for scope_item in scope_items
            if self._safe_attr(scope_item, "study_id")
        ]
        if not study_ids:
            raise ValueError("scope_items do not contain valid study IDs")

        fetch_limit_per_study = max(top_k_per_dataset * 4, top_k_per_dataset)

        candidate_rows = await self.storage.get_candidate_responses_for_studies(
            study_ids=study_ids,
            limit_per_study=fetch_limit_per_study,
        )
        if not isinstance(candidate_rows, list):
            raise RuntimeError(
                "retrieval storage must return a list from get_candidate_responses_for_studies(...)"
            )

        per_dataset_counts: dict[str, int] = {}
        warnings: list[str] = []
        all_sources: list[RetrievedSourceUnit] = []

        for scope_item in scope_items:
            dataset_sources = await self._retrieve_for_dataset(
                question=normalized_question,
                scope_item=scope_item,
                candidate_rows=candidate_rows,
                top_k=top_k_per_dataset,
            )

            dataset_id = self._safe_attr(scope_item, "dataset_id") or self._safe_attr(scope_item, "study_id") or "unknown"
            per_dataset_counts[dataset_id] = len(dataset_sources)

            if not dataset_sources:
                warnings.append(
                    f"No usable retrieval candidates found for dataset_id={dataset_id}"
                )

            all_sources.extend(dataset_sources)

        merged_sources = self._merge_and_rank_sources(
            question=normalized_question,
            sources=all_sources,
        )

        final_sources = self._trim_to_context_budget(
            question=normalized_question,
            sources=merged_sources,
            max_total_sources=max_total_sources,
        )

        return RetrievedContextBundle(
            question=normalized_question,
            selected_dataset_count=len(scope_items),
            resolved_dataset_count=len(scope_items),
            per_dataset_counts=per_dataset_counts,
            sources=final_sources,
            warnings=warnings,
        )

    async def _retrieve_for_dataset(
        self,
        *,
        question: str,
        scope_item: Any,
        candidate_rows: list[dict[str, Any]],
        top_k: int,
    ) -> list[RetrievedSourceUnit]:
        """
        Retrieve and rank candidates for a single dataset from a shared row pool.

        Parameters
        ----------
        question:
            Normalized user question.
        scope_item:
            Resolved dataset scope item.
        candidate_rows:
            Flat candidate row list returned by storage.
        top_k:
            Number of sources to keep for this dataset.

        Returns
        -------
        list[RetrievedSourceUnit]
            Top dataset-local sources after scoring.

        Notes
        -----
        This method does not perform any storage I/O. It filters the already
        fetched cross-study row pool to the current dataset/study, normalizes
        source units, scores them, and retains the best ones.
        """
        study_id = self._safe_attr(scope_item, "study_id")
        dataset_id = self._safe_attr(scope_item, "dataset_id") or study_id
        account_id = self._safe_attr(scope_item, "account_id")
        project_id = self._safe_attr(scope_item, "project_id")
        study_title = self._safe_attr(scope_item, "title")

        if not study_id or not dataset_id:
            return []

        dataset_candidates: list[RetrievedSourceUnit] = []

        for row in candidate_rows:
            if not isinstance(row, dict):
                continue

            row_study_id = self._safe_str(row.get("study_id"))
            if row_study_id != study_id:
                continue

            normalized = self._normalize_source_unit(
                question=question,
                row=row,
                dataset_id=dataset_id,
                study_id=study_id,
                account_id=account_id,
                project_id=project_id,
                study_title=study_title,
            )
            if normalized is None:
                continue

            dataset_candidates.append(normalized)

        dataset_candidates.sort(
            key=lambda item: (item.score, self._secondary_sort_key(item)),
            reverse=True,
        )

        return dataset_candidates[:top_k]

    def _normalize_source_unit(
        self,
        *,
        question: str,
        row: dict[str, Any],
        dataset_id: str,
        study_id: str,
        account_id: Optional[str],
        project_id: Optional[str],
        study_title: Optional[str],
    ) -> Optional[RetrievedSourceUnit]:
        """
        Convert one storage row into a normalized source unit with a relevance score.

        Normalization strategy
        ----------------------
        - prefer transcript-derived text
        - extract a reasonably bounded quote/snippet
        - compute a lightweight lexical relevance score
        - preserve source provenance for downstream citation logic

        Returns
        -------
        RetrievedSourceUnit | None
            None when the row does not provide usable grounded text.
        """
        response_id = self._safe_str(row.get("response_id") or row.get("id"))
        source_type = self._safe_str(row.get("source_type")) or "transcript"
        language = self._safe_str(row.get("language"))
        source_url = self._safe_str(row.get("source_url"))
        video_start_time = self._safe_float(row.get("video_start_time"))
        video_end_time = self._safe_float(row.get("video_end_time"))

        transcript_payload = row.get("transcript")
        full_text = self._extract_searchable_text(row=row, transcript_payload=transcript_payload)
        if not full_text:
            return None

        quote = self._extract_quote(full_text)
        score = self._score_candidate(question=question, text=full_text)

        if response_id:
            source_id = f"{dataset_id}:{response_id}"
        else:
            # Stable-enough fallback for rows missing response IDs. We avoid
            # using Python's hash() because it is process-randomized.
            source_id = f"{dataset_id}:{self._stable_text_fingerprint(full_text)}"

        metadata: dict[str, Any] = {
            "dataset_id": dataset_id,
            "study_id": study_id,
            "project_id": project_id,
            "study_title": study_title,
            "language": language,
            "source_type": source_type,
            "response_id": response_id,
            "retrieval_score": score,
            "transcript_available": isinstance(transcript_payload, dict),
        }

        if isinstance(transcript_payload, dict):
            metadata["transcript_shape"] = self._detect_transcript_shape(transcript_payload)

        return RetrievedSourceUnit(
            source_id=source_id,
            dataset_id=dataset_id,
            study_id=study_id,
            project_id=project_id,
            account_id=account_id,
            response_id=response_id,
            source_type=source_type,
            quote=quote,
            full_text=full_text,
            source_url=source_url,
            video_start_time=video_start_time,
            video_end_time=video_end_time,
            language=language,
            study_title=study_title,
            score=score,
            metadata=metadata,
            raw=dict(row),
        )

    def _merge_and_rank_sources(
        self,
        *,
        question: str,
        sources: list[RetrievedSourceUnit],
    ) -> list[RetrievedSourceUnit]:
        """
        Merge per-dataset sources into one globally ranked result set.

        MVP ranking policy
        ------------------
        - sort by relevance score descending
        - apply a light diversity preference so duplicate/near-duplicate text
          does not dominate the final context
        - preserve stable provenance

        This is intentionally simple and deterministic.
        """
        if not sources:
            return []

        # Start with score ordering.
        ranked = sorted(
            sources,
            key=lambda item: (item.score, self._secondary_sort_key(item)),
            reverse=True,
        )

        # Light deduplication/diversity pass.
        merged: list[RetrievedSourceUnit] = []
        seen_text_keys: set[str] = set()

        for item in ranked:
            text_key = self._dedupe_key(item.full_text)
            if text_key in seen_text_keys:
                continue
            seen_text_keys.add(text_key)
            merged.append(item)

        return merged

    def _trim_to_context_budget(
        self,
        *,
        question: str,
        sources: list[RetrievedSourceUnit],
        max_total_sources: int,
    ) -> list[RetrievedSourceUnit]:
        """
        Trim globally ranked sources to a bounded context budget.

        Current policy
        --------------
        - keep at most `max_total_sources`
        - also apply a rough text-size budget to avoid accidentally building an
          overlarge prompt context from long transcripts

        This is a heuristic and deliberately simple for MVP.
        """
        if not sources:
            return []

        trimmed: list[RetrievedSourceUnit] = []
        total_chars = 0

        # Rough heuristic: ~4 chars/token is a common approximation. This limit
        # is intentionally conservative for MVP prompt construction.
        approx_max_chars = max(4000, max_total_sources * 1200)

        for item in sources:
            if len(trimmed) >= max_total_sources:
                break

            projected = total_chars + len(item.quote)
            if trimmed and projected > approx_max_chars:
                break

            trimmed.append(item)
            total_chars = projected

        return trimmed

    def _score_candidate(self, *, question: str, text: str) -> float:
        """
        Compute a lightweight lexical relevance score.

        Scoring components
        ------------------
        - token overlap ratio
        - rare-token bonus via inverse question token frequency
        - phrase containment bonus for exact normalized question substring
        - modest length normalization

        This is intentionally not semantic-vector retrieval. It is a safe MVP
        fallback until a stronger retrieval substrate exists.
        """
        q_tokens = self._tokenize(question)
        t_tokens = self._tokenize(text)

        if not q_tokens or not t_tokens:
            return 0.0

        q_set = set(q_tokens)
        t_set = set(t_tokens)

        overlap = q_set & t_set
        overlap_ratio = len(overlap) / max(1, len(q_set))

        # Bonus slightly more for longer matched terms.
        weighted_overlap = sum(len(token) for token in overlap) / max(
            1, sum(len(token) for token in q_set)
        )

        normalized_question = self._normalize_text(question)
        normalized_text = self._normalize_text(text)

        phrase_bonus = 0.0
        if normalized_question and normalized_question in normalized_text:
            phrase_bonus = 0.35

        # Encourage medium-length candidates. Very short snippets tend to be too
        # weak; very long transcript blobs are less focused.
        token_count = len(t_tokens)
        length_penalty = 0.0
        if token_count < 8:
            length_penalty = 0.10
        elif token_count > 600:
            length_penalty = min(0.25, math.log(token_count / 600.0 + 1.0) * 0.10)

        score = (overlap_ratio * 0.55) + (weighted_overlap * 0.30) + phrase_bonus
        score -= length_penalty

        return round(max(0.0, score), 6)

    def _extract_searchable_text(
        self,
        *,
        row: dict[str, Any],
        transcript_payload: Any,
    ) -> str:
        """
        Build searchable grounded text from a response row.

        Priority
        --------
        1. transcript payload
        2. row text/snippet-like fields if present

        Supported transcript shapes
        ---------------------------
        - transcript["utterances"][...]["text"]
        - transcript["body"]["payload"]["transcription"]["utterances"][...]["text"]
        - transcript["messages"][...]["content"]

        Returns
        -------
        str
            Normalized full text or empty string if no grounded text is available.
        """
        # 1) Transcript-backed extraction.
        if isinstance(transcript_payload, dict):
            utterances = transcript_payload.get("utterances")
            if isinstance(utterances, list):
                text = " ".join(
                    self._safe_str(item.get("text")) or ""
                    for item in utterances
                    if isinstance(item, dict)
                )
                normalized = self._collapse_whitespace(text)
                if normalized:
                    return normalized

            body = transcript_payload.get("body")
            if isinstance(body, dict):
                payload = body.get("payload")
                if isinstance(payload, dict):
                    transcription = payload.get("transcription")
                    if isinstance(transcription, dict):
                        nested_utterances = transcription.get("utterances")
                        if isinstance(nested_utterances, list):
                            text = " ".join(
                                self._safe_str(item.get("text")) or ""
                                for item in nested_utterances
                                if isinstance(item, dict)
                            )
                            normalized = self._collapse_whitespace(text)
                            if normalized:
                                return normalized

            messages = transcript_payload.get("messages")
            if isinstance(messages, list):
                text = " ".join(
                    self._safe_str(item.get("content")) or self._safe_str(item.get("text")) or ""
                    for item in messages
                    if isinstance(item, dict)
                )
                normalized = self._collapse_whitespace(text)
                if normalized:
                    return normalized

        # 2) Conservative row-level fallback fields.
        for key in ("text", "snippet", "quote", "content", "summary"):
            value = row.get(key)
            if isinstance(value, str):
                normalized = self._collapse_whitespace(value)
                if normalized:
                    return normalized

        return ""

    def _extract_quote(self, full_text: str, max_chars: int = 320) -> str:
        """
        Build a bounded quote/snippet from larger text.

        For MVP, we simply clip the normalized text to a readable size.
        Downstream systems may later replace this with smarter snippet
        extraction aligned to match spans.
        """
        text = self._collapse_whitespace(full_text)
        if len(text) <= max_chars:
            return text
        return text[: max_chars - 1].rstrip() + "…"

    def _detect_transcript_shape(self, transcript_payload: dict[str, Any]) -> str:
        """
        Detect a known transcript shape for metadata/debugging.
        """
        if isinstance(transcript_payload.get("utterances"), list):
            return "utterances"

        body = transcript_payload.get("body")
        if isinstance(body, dict):
            payload = body.get("payload")
            if isinstance(payload, dict):
                transcription = payload.get("transcription")
                if isinstance(transcription, dict) and isinstance(
                    transcription.get("utterances"), list
                ):
                    return "gladia-body-payload-transcription"

        if isinstance(transcript_payload.get("messages"), list):
            return "chat-messages"

        return "unknown"

    def _secondary_sort_key(self, item: RetrievedSourceUnit) -> tuple[int, int]:
        """
        Stable tie-breaker for ranking.

        Prefer:
        - longer but still bounded quote coverage
        - presence of response_id
        """
        return (
            1 if item.response_id else 0,
            min(len(item.quote), 400),
        )

    def _dedupe_key(self, text: str, max_tokens: int = 32) -> str:
        """
        Build a lightweight dedupe key from normalized leading tokens.
        """
        tokens = self._tokenize(text)
        return " ".join(tokens[:max_tokens])

    def _normalize_question(self, question: str) -> str:
        """
        Normalize and validate the user question.
        """
        if not isinstance(question, str):
            raise TypeError("question must be a string")

        normalized = self._collapse_whitespace(question)
        if not normalized:
            raise ValueError("question must not be empty")

        return normalized

    @staticmethod
    def _safe_attr(obj: Any, attr_name: str) -> Optional[str]:
        """
        Safely read an attribute from an arbitrary scope item and normalize it.
        """
        if obj is None:
            return None
        value = getattr(obj, attr_name, None)
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return None

    @staticmethod
    def _safe_str(value: Any) -> Optional[str]:
        """
        Normalize a string-like field or return None.
        """
        if not isinstance(value, str):
            return None
        trimmed = value.strip()
        return trimmed or None

    @staticmethod
    def _safe_float(value: Any) -> Optional[float]:
        """
        Best-effort float normalization for optional timing fields.
        """
        if value is None:
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        if parsed < 0:
            return None
        return parsed

    @staticmethod
    def _collapse_whitespace(text: str) -> str:
        """
        Collapse repeated whitespace into single spaces.
        """
        return re.sub(r"\s+", " ", text or "").strip()

    @staticmethod
    def _normalize_text(text: str) -> str:
        """
        Lowercase and remove most punctuation for lexical comparison.
        """
        lowered = text.lower()
        lowered = re.sub(r"[^\w\s]", " ", lowered)
        return re.sub(r"\s+", " ", lowered).strip()

    def _tokenize(self, text: str) -> list[str]:
        """
        Tokenize normalized text into simple lexical tokens.
        """
        normalized = self._normalize_text(text)
        if not normalized:
            return []
        return [token for token in normalized.split(" ") if token]

    @staticmethod
    def _stable_text_fingerprint(text: str, max_chars: int = 120) -> str:
        """
        Generate a deterministic lightweight fingerprint from text without using
        Python's randomized hash().

        This is not cryptographic; it is only meant to produce a stable internal
        fallback identifier for source units lacking response IDs.
        """
        normalized = re.sub(r"\s+", " ", text.strip().lower())
        normalized = normalized[:max_chars]
        total = 0
        for index, char in enumerate(normalized, start=1):
            total += index * ord(char)
        return f"text_{total}"