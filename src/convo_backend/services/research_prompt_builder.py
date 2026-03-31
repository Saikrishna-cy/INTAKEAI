from __future__ import annotations

"""
Prompt builder for the account-level Research Assistant.

Why this exists
---------------
Prompt construction should remain separate from:
- API route handling
- retrieval logic
- citation normalization
- storage access

This service builds the LLM message payload for multi-dataset research
synthesis using already retrieved and ranked source units.

Core responsibilities
---------------------
- instruct the model to synthesize across datasets
- preserve contradictions instead of flattening them incorrectly
- require grounding only in provided sources
- provide citation instructions tied to citation/source IDs
- keep prompt construction deterministic and testable

What this builder does NOT do
-----------------------------
- it does not retrieve sources
- it does not rank sources
- it does not generate citation objects
- it does not call the LLM provider

Expected source shape
---------------------
This builder is designed to consume RetrievedSourceUnit-like objects, but it is
implemented defensively and accepts duck-typed objects with fields such as:
- dataset_id
- study_id
- project_id
- response_id
- quote
- full_text
- source_type
- study_title
- language
- score
- metadata
"""

from typing import Any, Optional


class ResearchPromptBuilder:
    """
    Build LLM messages for grounded multi-dataset research synthesis.
    """

    def build_messages(
        self,
        *,
        question: str,
        sources: list[Any],
        scope_summary: Optional[dict[str, Any]] = None,
    ) -> list[dict[str, str]]:
        """
        Build the final chat-completions style message list.

        Parameters
        ----------
        question:
            The user's research question.
        sources:
            Retrieved source units already selected and ranked.
        scope_summary:
            Optional metadata about the resolved scope, for example:
            - selected_dataset_count
            - resolved_dataset_count
            - datasets: list[dict]
            - warnings: list[str]

        Returns
        -------
        list[dict[str, str]]
            Standard provider-friendly chat message payload.

        Structure
        ---------
        1. system prompt
        2. user message containing:
           - scope summary
           - source context block
           - citation instructions
           - actual user question
        """
        normalized_question = self._normalize_required_string("question", question)
        normalized_sources = self._normalize_sources(sources)
        normalized_scope_summary = scope_summary or {}

        system_prompt = self._build_system_prompt(
            scope_summary=normalized_scope_summary,
            source_count=len(normalized_sources),
        )
        context_block = self._build_context_block(
            sources=normalized_sources,
            scope_summary=normalized_scope_summary,
        )
        citation_instructions = self._build_citation_instruction_block(
            sources=normalized_sources,
        )

        user_content = "\n\n".join(
            part
            for part in [
                "Use only the source material below to answer the question.",
                context_block,
                citation_instructions,
                f"Question:\n{normalized_question}",
            ]
            if part.strip()
        )

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ]

    def _build_system_prompt(
        self,
        *,
        scope_summary: dict[str, Any],
        source_count: int,
    ) -> str:
        """
        Build the high-level system prompt for grounded synthesis.

        Prompt goals
        ------------
        - keep the answer evidence-based
        - preserve contradictions and uncertainty
        - prevent the model from inventing sources
        - enforce citation behavior

        Notes
        -----
        The prompt deliberately avoids hardcoding UI behavior. It focuses on
        answer quality and grounding rules.
        """
        selected_dataset_count = self._safe_int(
            scope_summary.get("selected_dataset_count")
        )
        resolved_dataset_count = self._safe_int(
            scope_summary.get("resolved_dataset_count")
        )

        scope_line_parts: list[str] = []
        if selected_dataset_count is not None:
            scope_line_parts.append(
                f"Selected datasets: {selected_dataset_count}"
            )
        if resolved_dataset_count is not None:
            scope_line_parts.append(
                f"Resolved datasets: {resolved_dataset_count}"
            )

        scope_line = ""
        if scope_line_parts:
            scope_line = " ".join(scope_line_parts)

        prompt_parts = [
            (
                "You are a research synthesis assistant. "
                "Your job is to answer using only the provided grounded sources."
            ),
            (
                "You may synthesize across multiple datasets, studies, and projects, "
                "but you must not invent facts, quotes, findings, participants, "
                "or sources that are not present in the provided material."
            ),
            (
                "If the provided sources disagree, overlap imperfectly, or point to "
                "different conclusions, explicitly acknowledge the tension instead of "
                "forcing a false single conclusion."
            ),
            (
                "Prefer precise, evidence-backed statements over broad claims. "
                "When evidence is thin, say so."
            ),
            (
                "Cite claims using only the provided citation markers in square brackets, "
                "for example [1] or [2][4]."
            ),
            (
                "Do not cite anything that is not present in the provided source context. "
                "Do not fabricate citation numbers."
            ),
            (
                "Base the answer only on the supplied source block, even if outside "
                "knowledge would be helpful."
            ),
            (
                "If the sources are insufficient to answer fully, state the limitation clearly "
                "and answer only to the extent supported by the evidence."
            ),
        ]

        if source_count > 0:
            prompt_parts.append(f"You have {source_count} grounded source units available.")
        if scope_line:
            prompt_parts.append(scope_line)

        return "\n\n".join(prompt_parts).strip()

    def _build_context_block(
        self,
        *,
        sources: list[Any],
        scope_summary: dict[str, Any],
    ) -> str:
        """
        Build the grounded source context block for the user message.

        Output shape
        ------------
        The block is structured for readability and deterministic parsing:

        Scope Summary
        - selected / resolved counts
        - datasets
        - warnings

        Sources
        [1]
        dataset_id: ...
        study_id: ...
        ...
        quote: ...
        excerpt: ...

        This keeps provenance explicit and makes it easier for the model to:
        - compare datasets
        - preserve contradictions
        - cite the right source numbers
        """
        lines: list[str] = []
        lines.append("Scope Summary")

        selected_dataset_count = self._safe_int(
            scope_summary.get("selected_dataset_count")
        )
        resolved_dataset_count = self._safe_int(
            scope_summary.get("resolved_dataset_count")
        )

        if selected_dataset_count is not None:
            lines.append(f"- selected_dataset_count: {selected_dataset_count}")
        if resolved_dataset_count is not None:
            lines.append(f"- resolved_dataset_count: {resolved_dataset_count}")

        datasets = scope_summary.get("datasets")
        if isinstance(datasets, list) and datasets:
            lines.append("- datasets:")
            for dataset in datasets:
                if not isinstance(dataset, dict):
                    continue

                dataset_id = self._safe_str(dataset.get("dataset_id")) or "unknown"
                study_id = self._safe_str(dataset.get("study_id")) or "unknown"
                title = self._safe_str(dataset.get("title"))
                accessible = dataset.get("accessible")

                detail = f"  - dataset_id={dataset_id}; study_id={study_id}"
                if title:
                    detail += f"; title={title}"
                if isinstance(accessible, bool):
                    detail += f"; accessible={str(accessible).lower()}"
                lines.append(detail)

        warnings = scope_summary.get("warnings")
        if isinstance(warnings, list) and warnings:
            lines.append("- warnings:")
            for warning in warnings:
                if isinstance(warning, str) and warning.strip():
                    lines.append(f"  - {warning.strip()}")

        lines.append("")
        lines.append("Sources")

        for index, source in enumerate(sources, start=1):
            lines.extend(self._build_single_source_block(index=index, source=source))
            lines.append("")

        return "\n".join(lines).strip()

    def _build_citation_instruction_block(
        self,
        *,
        sources: list[Any],
    ) -> str:
        """
        Build explicit citation instructions tied to the provided source order.

        The source block uses the source order as the authoritative citation order:
        - first source -> [1]
        - second source -> [2]
        - etc.

        This makes prompt behavior align with downstream citation-building logic.
        """
        if not sources:
            return (
                "Citation Instructions\n"
                "No grounded sources were provided. Do not invent citations. "
                "If you answer at all, clearly state that the source material is insufficient."
            )

        lines = [
            "Citation Instructions",
            (
                "Use square-bracket citations that refer only to the numbered source blocks above. "
                "Examples: [1], [2], [1][3]."
            ),
            (
                "Cite the specific source numbers that support each important claim. "
                "If one claim is supported by multiple sources, cite all relevant ones."
            ),
            (
                "If sources disagree, reflect that in the answer and cite the conflicting sources directly."
            ),
            (
                "Do not invent citation numbers or cite any material outside the provided source list."
            ),
        ]

        return "\n".join(lines).strip()

    def _build_single_source_block(
        self,
        *,
        index: int,
        source: Any,
    ) -> list[str]:
        """
        Build one numbered source block.

        Each block preserves provenance and the most useful grounding text while
        remaining compact enough for prompt efficiency.
        """
        dataset_id = self._read_optional_str(source, "dataset_id")
        study_id = self._read_optional_str(source, "study_id")
        project_id = self._read_optional_str(source, "project_id")
        response_id = self._read_optional_str(source, "response_id")
        source_type = self._read_optional_str(source, "source_type")
        study_title = self._read_optional_str(source, "study_title")
        language = self._read_optional_str(source, "language")
        source_url = self._read_optional_str(source, "source_url")
        score = self._read_optional_float(source, "score")
        quote = self._read_optional_str(source, "quote")
        full_text = self._read_optional_str(source, "full_text")
        video_start_time = self._read_optional_float(source, "video_start_time")
        video_end_time = self._read_optional_float(source, "video_end_time")

        lines = [f"[{index}]"]

        if dataset_id:
            lines.append(f"dataset_id: {dataset_id}")
        if study_id:
            lines.append(f"study_id: {study_id}")
        if project_id:
            lines.append(f"project_id: {project_id}")
        if study_title:
            lines.append(f"study_title: {study_title}")
        if response_id:
            lines.append(f"response_id: {response_id}")
        if source_type:
            lines.append(f"source_type: {source_type}")
        if language:
            lines.append(f"language: {language}")
        if source_url:
            lines.append(f"source_url: {source_url}")
        if score is not None:
            lines.append(f"retrieval_score: {score:.6f}")
        if video_start_time is not None or video_end_time is not None:
            lines.append(
                "video_range: "
                f"{self._format_optional_float(video_start_time)} -> "
                f"{self._format_optional_float(video_end_time)}"
            )

        if quote:
            lines.append(f"quote: {quote}")

        # Include a bounded excerpt from full_text when it adds information
        # beyond the short quote.
        excerpt = self._build_excerpt(full_text=full_text, quote=quote)
        if excerpt:
            lines.append(f"excerpt: {excerpt}")

        metadata = self._read_optional_dict(source, "metadata")
        if metadata:
            metadata_lines = self._format_metadata(metadata)
            if metadata_lines:
                lines.append("metadata:")
                lines.extend(f"  {line}" for line in metadata_lines)

        return lines

    def _build_excerpt(
        self,
        *,
        full_text: Optional[str],
        quote: Optional[str],
        max_chars: int = 500,
    ) -> Optional[str]:
        """
        Build a bounded excerpt for prompt grounding.

        Rules
        -----
        - if full_text is empty, return None
        - if full_text equals quote, do not duplicate it
        - otherwise return a trimmed excerpt
        """
        if not full_text:
            return None

        normalized_full = self._collapse_whitespace(full_text)
        normalized_quote = self._collapse_whitespace(quote or "")

        if not normalized_full:
            return None

        if normalized_quote and normalized_full == normalized_quote:
            return None

        if len(normalized_full) <= max_chars:
            return normalized_full

        return normalized_full[: max_chars - 1].rstrip() + "…"

    def _format_metadata(self, metadata: dict[str, Any]) -> list[str]:
        """
        Convert selected metadata fields into compact prompt-friendly lines.

        We intentionally avoid dumping arbitrary huge metadata objects into the
        prompt. Only compact scalar fields are included here.
        """
        lines: list[str] = []

        preferred_keys = [
            "dataset_id",
            "study_id",
            "project_id",
            "response_id",
            "citation_id",
            "source_id",
            "source_type",
            "study_title",
            "language",
            "retrieval_score",
            "transcript_shape",
            "transcript_available",
            "original_video_start",
            "original_video_end",
        ]

        for key in preferred_keys:
            if key not in metadata:
                continue

            value = metadata[key]
            if isinstance(value, (str, int, float, bool)) and str(value).strip():
                lines.append(f"{key}: {value}")

        return lines

    @staticmethod
    def _normalize_required_string(field_name: str, value: Any) -> str:
        """
        Normalize and validate a required string.
        """
        if not isinstance(value, str):
            raise TypeError(f"{field_name} must be a string")

        normalized = " ".join(value.split()).strip()
        if not normalized:
            raise ValueError(f"{field_name} must not be empty")

        return normalized

    @staticmethod
    def _normalize_sources(sources: Any) -> list[Any]:
        """
        Validate the sources container.
        """
        if not isinstance(sources, list):
            raise TypeError("sources must be a list")
        return sources

    @staticmethod
    def _collapse_whitespace(text: str) -> str:
        """
        Collapse repeated whitespace into single spaces.
        """
        return " ".join((text or "").split()).strip()

    @staticmethod
    def _safe_str(value: Any) -> Optional[str]:
        """
        Normalize a string value or return None.
        """
        if not isinstance(value, str):
            return None
        normalized = " ".join(value.split()).strip()
        return normalized or None

    @staticmethod
    def _safe_int(value: Any) -> Optional[int]:
        """
        Normalize an integer-like value or return None.
        """
        if value is None:
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed

    @staticmethod
    def _read_value(source: Any, field_name: str) -> Any:
        """
        Read a field from either an object attribute or a dictionary key.
        """
        if source is None:
            return None

        if hasattr(source, field_name):
            return getattr(source, field_name)

        if isinstance(source, dict):
            return source.get(field_name)

        return None

    def _read_optional_str(self, source: Any, field_name: str) -> Optional[str]:
        """
        Read an optional string field from a source object.
        """
        return self._safe_str(self._read_value(source, field_name))

    def _read_optional_float(self, source: Any, field_name: str) -> Optional[float]:
        """
        Read an optional float field from a source object.
        """
        value = self._read_value(source, field_name)
        if value is None:
            return None

        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None

        return parsed

    def _read_optional_dict(self, source: Any, field_name: str) -> Optional[dict[str, Any]]:
        """
        Read an optional dictionary field from a source object.
        """
        value = self._read_value(source, field_name)
        if isinstance(value, dict):
            return value
        return None

    @staticmethod
    def _format_optional_float(value: Optional[float]) -> str:
        """
        Format optional float values for prompt readability.
        """
        if value is None:
            return "unknown"
        return f"{value:.3f}"