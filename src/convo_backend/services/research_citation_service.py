from __future__ import annotations

"""
Research Assistant citation normalization service.

Why this exists
---------------
The backend already supports clip creation and playback-oriented metadata, but
it does not yet define a canonical citation builder for Research Assistant
answers. This service fills that gap by turning retrieved source units into
stable citation objects that preserve:

- frontend display fields
- click-to-video / click-to-source behavior
- `/clips` request compatibility
- cross-dataset provenance
- stable source identity

Design principles
-----------------
- additive metadata only
- preserve source provenance
- avoid lossy transformations
- keep citation IDs deterministic within one response build
- remain compatible with the existing clip flow

What this service does NOT do
-----------------------------
- it does not retrieve sources
- it does not generate LLM answers
- it does not perform permission checks
- it does not derive timestamps from transcripts
- it does not persist anything

Expected source input
---------------------
This service is designed to consume source units similar to
`RetrievedSourceUnit` from `research_retrieval_service.py`, but it is written
defensively and will work with any object exposing the expected attributes.

Required or strongly preferred source attributes:
- dataset_id
- study_id
- response_id (preferred)
- source_type
- quote
- source_url
- video_start_time
- video_end_time
- metadata
"""

from typing import Any, Optional

from convo_backend.api.schemas.research_assistant import ResearchAssistantCitation


class ResearchCitationService:
    """
    Build Research Assistant citation payloads from retrieved sources.
    """

    def build_citations(
        self,
        sources: list[Any],
    ) -> list[ResearchAssistantCitation]:
        """
        Build a full ordered citation list from retrieved sources.

        Parameters
        ----------
        sources:
            Retrieved source objects. Expected to already be ranked in the order
            the caller wants preserved in the final citation list.

        Returns
        -------
        list[ResearchAssistantCitation]
            Citation payloads ready for API responses.

        Notes
        -----
        Citation IDs are assigned deterministically based on source order within
        this call. The first source receives citation_id=1, the next citation_id=2,
        and so on.
        """
        if not isinstance(sources, list):
            raise TypeError("sources must be a list")

        citation_ids = self._assign_citation_ids(sources)
        citations: list[ResearchAssistantCitation] = []

        for source in sources:
            citation_id = citation_ids[id(source)]
            citations.append(
                self.build_single_citation(
                    source=source,
                    citation_id=citation_id,
                )
            )

        return citations

    def build_single_citation(
        self,
        *,
        source: Any,
        citation_id: int,
    ) -> ResearchAssistantCitation:
        """
        Build one citation object from one retrieved source.

        Parameters
        ----------
        source:
            A retrieved source object or similar duck-typed structure.
        citation_id:
            Stable citation number assigned by the caller.

        Returns
        -------
        ResearchAssistantCitation
            Normalized citation payload.

        Raises
        ------
        ValueError
            If the source lacks required citation fields.
        """
        dataset_id = self._read_str(source, "dataset_id")
        study_id = self._read_str(source, "study_id")
        project_id = self._read_optional_str(source, "project_id")
        response_id = self._read_optional_str(source, "response_id")
        quote = self._read_str(source, "quote")
        source_type = self._read_str(source, "source_type")

        source_url = self._read_optional_str(source, "source_url")
        video_start_time = self._read_optional_float(source, "video_start_time")
        video_end_time = self._read_optional_float(source, "video_end_time")

        if video_start_time is not None and video_end_time is not None:
            if video_end_time < video_start_time:
                raise ValueError(
                    "video_end_time must be greater than or equal to video_start_time"
                )

        source_metadata = self._build_clip_compatible_metadata(
            source=source,
            citation_id=citation_id,
        )

        return ResearchAssistantCitation(
            citation_id=citation_id,
            dataset_id=dataset_id,
            study_id=study_id,
            project_id=project_id,
            response_id=response_id,
            quote=quote,
            source_type=source_type,
            source_url=source_url,
            video_start_time=video_start_time,
            video_end_time=video_end_time,
            source_metadata=source_metadata,
        )

    def _build_clip_compatible_metadata(
        self,
        *,
        source: Any,
        citation_id: int,
    ) -> dict[str, Any]:
        """
        Build metadata that remains compatible with the existing clip/playback flow.

        This metadata is designed to preserve source facts needed for:
        - frontend citation rendering
        - `/clips` request construction
        - response/source traceability
        - future playback improvements

        The structure is intentionally additive. Existing downstream consumers
        should be able to ignore unknown keys safely.

        Guaranteed fields included
        --------------------------
        - citation_id
        - dataset_id
        - study_id
        - project_id
        - response_id
        - source_type
        - source_url
        - original_video_start
        - original_video_end
        - study_title
        - language
        - retrieval_score
        - source_id

        Also preserved when present
        ---------------------------
        - any existing `metadata` dict from the source
        """
        base_metadata = self._read_optional_dict(source, "metadata") or {}
        metadata: dict[str, Any] = dict(base_metadata)

        metadata["citation_id"] = citation_id
        metadata["dataset_id"] = self._read_str(source, "dataset_id")
        metadata["study_id"] = self._read_str(source, "study_id")
        metadata["project_id"] = self._read_optional_str(source, "project_id")
        metadata["response_id"] = self._read_optional_str(source, "response_id")
        metadata["source_type"] = self._read_str(source, "source_type")
        metadata["source_url"] = self._read_optional_str(source, "source_url")
        metadata["source_id"] = self._read_optional_str(source, "source_id")

        video_start_time = self._read_optional_float(source, "video_start_time")
        video_end_time = self._read_optional_float(source, "video_end_time")

        # These names align better with clip metadata conventions already used
        # elsewhere in the backend.
        metadata["original_video_start"] = video_start_time
        metadata["original_video_end"] = video_end_time

        # Helpful provenance fields for UI/debugging/citation traceability.
        metadata["study_title"] = self._read_optional_str(source, "study_title")
        metadata["language"] = self._read_optional_str(source, "language")
        metadata["retrieval_score"] = self._read_optional_float(source, "score")

        quote = self._read_optional_str(source, "quote")
        if quote:
            metadata["quote"] = quote

        full_text = self._read_optional_str(source, "full_text")
        if full_text:
            metadata["full_text"] = full_text

        return metadata

    def _assign_citation_ids(
        self,
        sources: list[Any],
    ) -> dict[int, int]:
        """
        Assign deterministic citation IDs for one ordered source list.

        Parameters
        ----------
        sources:
            Sources in final citation order.

        Returns
        -------
        dict[int, int]
            Mapping of Python object identity (`id(source)`) to citation_id.

        Notes
        -----
        We map by object identity rather than by response/source fields because
        multiple citations may legitimately refer to different normalized source
        units from the same response. Order is the authoritative source of
        citation numbering for one answer build.
        """
        assignments: dict[int, int] = {}

        for index, source in enumerate(sources, start=1):
            assignments[id(source)] = index

        return assignments

    @staticmethod
    def _read_str(source: Any, field_name: str) -> str:
        """
        Read and validate a required string field from a source object.
        """
        value = ResearchCitationService._read_value(source, field_name)
        if not isinstance(value, str):
            raise ValueError(f"source is missing required string field '{field_name}'")

        normalized = value.strip()
        if not normalized:
            raise ValueError(f"source field '{field_name}' must not be empty")

        return normalized

    @staticmethod
    def _read_optional_str(source: Any, field_name: str) -> Optional[str]:
        """
        Read and normalize an optional string field from a source object.
        """
        value = ResearchCitationService._read_value(source, field_name)
        if value is None:
            return None
        if not isinstance(value, str):
            return None

        normalized = value.strip()
        return normalized or None

    @staticmethod
    def _read_optional_float(source: Any, field_name: str) -> Optional[float]:
        """
        Read and normalize an optional float field from a source object.
        """
        value = ResearchCitationService._read_value(source, field_name)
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
    def _read_optional_dict(source: Any, field_name: str) -> Optional[dict[str, Any]]:
        """
        Read an optional dictionary field from a source object.
        """
        value = ResearchCitationService._read_value(source, field_name)
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        return None

    @staticmethod
    def _read_value(source: Any, field_name: str) -> Any:
        """
        Read a field from either:
        - an object attribute
        - a dictionary key

        Attribute lookup is preferred first because the retrieval service uses
        dataclass-based source units, but dict support keeps this service easy
        to reuse in tests or future pipelines.
        """
        if source is None:
            return None

        if hasattr(source, field_name):
            return getattr(source, field_name)

        if isinstance(source, dict):
            return source.get(field_name)

        return None