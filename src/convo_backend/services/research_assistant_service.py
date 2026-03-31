from __future__ import annotations

"""
End-to-end orchestration service for the account-level Research Assistant.

Why this exists
---------------
The backend currently has no visible orchestration layer for Research Assistant
queries. This service owns the complete request lifecycle:

1. validate request
2. validate authenticated account scope
3. resolve safe dataset scope
4. retrieve grounded context across datasets
5. build the LLM prompt
6. call the shared LLM provider layer
7. build stable citations
8. return the API response

Design goals
------------
- keep route handlers thin
- centralize Research Assistant flow
- preserve single-dataset compatibility
- preserve citation/playback compatibility
- keep dependencies injectable and testable

Security note
-------------
This service now enforces authenticated account scope defensively even if the
route already checked it. That prevents accidental misuse from other internal
call sites that might bypass the route layer.
"""

import logging
from typing import Any, Optional

from convo_backend.api.schemas.research_assistant import (
    ResearchAssistantDatasetSummary,
    ResearchAssistantQueryRequest,
    ResearchAssistantQueryResponse,
)
from convo_backend.llm.provider_registry import get_text_provider
from convo_backend.storage.supabase.research_assistant_storage import (
    ResearchAssistantStorage,
)
from convo_backend.services.dataset_scope_service import (
    DatasetScopeResolutionResult,
    DatasetScopeService,
)
from convo_backend.services.research_citation_service import ResearchCitationService
from convo_backend.services.research_prompt_builder import ResearchPromptBuilder
from convo_backend.services.research_retrieval_service import (
    RetrievedContextBundle,
    ResearchRetrievalService,
)

logger = logging.getLogger("convo-research-assistant-service")


class ResearchAssistantService:
    """
    Own the complete Research Assistant query orchestration.
    """

    def __init__(
        self,
        *,
        storage: Optional[ResearchAssistantStorage] = None,
        dataset_scope_service: Optional[DatasetScopeService] = None,
        retrieval_service: Optional[ResearchRetrievalService] = None,
        citation_service: Optional[ResearchCitationService] = None,
        prompt_builder: Optional[ResearchPromptBuilder] = None,
        llm_provider: Optional[Any] = None,
        llm_model: Optional[str] = None,
    ) -> None:
        self.storage = storage or ResearchAssistantStorage()
        self.dataset_scope_service = dataset_scope_service or DatasetScopeService(
            storage=self.storage
        )
        self.retrieval_service = retrieval_service or ResearchRetrievalService(
            storage=self.storage
        )
        self.citation_service = citation_service or ResearchCitationService()
        self.prompt_builder = prompt_builder or ResearchPromptBuilder()

        self._llm_provider = llm_provider
        self._llm_model = llm_model

    async def query(
        self,
        request: ResearchAssistantQueryRequest,
        *,
        actor_user_id: Optional[str] = None,
        actor_account_id: Optional[str] = None,
    ) -> ResearchAssistantQueryResponse:
        """
        Execute a full Research Assistant query.

        Parameters
        ----------
        request:
            Validated API request schema.
        actor_user_id:
            Authenticated user identifier used for permission-aware scope flow.
        actor_account_id:
            Authenticated account identifier used to prevent caller-supplied
            account scope spoofing.

        Returns
        -------
        ResearchAssistantQueryResponse
            Final answer, citations, dataset summaries, and warnings.

        Raises
        ------
        PermissionError
            If authenticated actor context is missing or account scope mismatches.
        ValueError
            For domain validation failures.
        RuntimeError
            For infrastructure/provider failures.
        """
        if not isinstance(request, ResearchAssistantQueryRequest):
            raise TypeError("request must be a ResearchAssistantQueryRequest")

        normalized_actor_user_id = (actor_user_id or "").strip() or None
        normalized_actor_account_id = (actor_account_id or "").strip() or None

        if not normalized_actor_user_id:
            raise PermissionError("Authenticated actor_user_id is required.")

        if not normalized_actor_account_id:
            raise PermissionError("Authenticated actor_account_id is required.")

        if normalized_actor_account_id != request.account_id:
            raise PermissionError(
                "Authenticated account scope does not match requested account_id."
            )

        logger.info(
            "[ResearchAssistant] Query start account_id=%s actor_user_id=%s dataset_count=%s conversation_id=%s",
            request.account_id,
            normalized_actor_user_id,
            len(request.dataset_ids),
            request.conversation_id,
        )

        scope_result = await self._resolve_scope(
            request=request,
            actor_user_id=normalized_actor_user_id,
        )

        context_bundle = await self._retrieve_context(
            request=request,
            scope_result=scope_result,
        )

        answer = await self._generate_answer(
            request=request,
            scope_result=scope_result,
            context_bundle=context_bundle,
        )

        response = self._build_response(
            request=request,
            scope_result=scope_result,
            context_bundle=context_bundle,
            answer=answer,
        )

        logger.info(
            "[ResearchAssistant] Query success account_id=%s actor_user_id=%s selected=%s resolved=%s citations=%s",
            request.account_id,
            normalized_actor_user_id,
            response.selected_dataset_count,
            response.resolved_dataset_count,
            len(response.citations),
        )

        return response

    async def _resolve_scope(
        self,
        *,
        request: ResearchAssistantQueryRequest,
        actor_user_id: Optional[str],
    ) -> DatasetScopeResolutionResult:
        """
        Resolve raw dataset selection into a safe, normalized scope.

        Current MVP security behavior
        -----------------------------
        The actor_user_id is passed through for future permission-aware storage
        filtering, but today the effective enforced boundary is:
        - authenticated account scope must match request.account_id
        - dataset selection must resolve inside that account scope
        """
        scope_result = await self.dataset_scope_service.resolve_scope(
            account_id=request.account_id,
            dataset_ids=request.dataset_ids,
            actor_user_id=actor_user_id,
        )

        if not scope_result.datasets:
            raise PermissionError("No accessible datasets available for the selected scope")

        return scope_result

    async def _retrieve_context(
        self,
        *,
        request: ResearchAssistantQueryRequest,
        scope_result: DatasetScopeResolutionResult,
    ) -> RetrievedContextBundle:
        """
        Retrieve grounded context across the resolved datasets.
        """
        context_bundle = await self.retrieval_service.retrieve(
            question=request.message,
            scope_items=scope_result.datasets,
            top_k_per_dataset=request.top_k_per_dataset,
            max_total_sources=request.max_total_sources,
        )

        return context_bundle

    async def _generate_answer(
        self,
        *,
        request: ResearchAssistantQueryRequest,
        scope_result: DatasetScopeResolutionResult,
        context_bundle: RetrievedContextBundle,
    ) -> str:
        """
        Generate the final grounded answer from retrieved context.
        """
        if not context_bundle.sources:
            return (
                "I could not find enough grounded source material in the selected datasets "
                "to answer that reliably."
            )

        scope_summary = {
            "selected_dataset_count": scope_result.selected_dataset_count,
            "resolved_dataset_count": scope_result.resolved_dataset_count,
            "warnings": self._merge_warnings(
                scope_result.warnings,
                context_bundle.warnings,
            ),
            "datasets": [
                {
                    "dataset_id": item.dataset_id,
                    "study_id": item.study_id,
                    "title": item.title,
                    "accessible": item.accessible,
                }
                for item in scope_result.datasets
            ],
        }

        messages = self.prompt_builder.build_messages(
            question=request.message,
            sources=context_bundle.sources,
            scope_summary=scope_summary,
        )

        provider = self._get_llm_provider()

        try:
            answer = await provider.generate_text(
                messages=messages,
                model=self._llm_model,
            )
        except Exception as exc:
            logger.exception(
                "[ResearchAssistant] LLM generation failed account_id=%s",
                request.account_id,
            )
            raise RuntimeError("Failed to generate Research Assistant answer") from exc

        if not isinstance(answer, str) or not answer.strip():
            logger.warning(
                "[ResearchAssistant] Empty answer from provider account_id=%s",
                request.account_id,
            )
            return (
                "I found grounded source material, but I could not produce a reliable final answer."
            )

        return answer.strip()

    def _build_response(
        self,
        *,
        request: ResearchAssistantQueryRequest,
        scope_result: DatasetScopeResolutionResult,
        context_bundle: RetrievedContextBundle,
        answer: str,
    ) -> ResearchAssistantQueryResponse:
        """
        Build the final API response.
        """
        citations = self.citation_service.build_citations(context_bundle.sources)

        datasets = [
            ResearchAssistantDatasetSummary(
                dataset_id=item.dataset_id,
                study_id=item.study_id,
                title=item.title,
                accessible=item.accessible,
            )
            for item in scope_result.datasets
        ]

        warnings = self._merge_warnings(
            scope_result.warnings,
            context_bundle.warnings,
        )

        return ResearchAssistantQueryResponse(
            answer=answer,
            citations=citations,
            selected_dataset_count=scope_result.selected_dataset_count,
            resolved_dataset_count=scope_result.resolved_dataset_count,
            warnings=warnings,
            datasets=datasets,
        )

    def _get_llm_provider(self) -> Any:
        """
        Resolve the shared text-generation provider.
        """
        if self._llm_provider is not None:
            return self._llm_provider

        provider = get_text_provider()
        self._llm_provider = provider
        return provider

    @staticmethod
    def _merge_warnings(*warning_lists: list[str]) -> list[str]:
        """
        Merge warning lists while preserving order and removing duplicates.
        """
        merged: list[str] = []
        seen: set[str] = set()

        for warning_list in warning_lists:
            if not isinstance(warning_list, list):
                continue

            for warning in warning_list:
                if not isinstance(warning, str):
                    continue

                normalized = warning.strip()
                if not normalized:
                    continue

                if normalized not in seen:
                    merged.append(normalized)
                    seen.add(normalized)

        return merged
