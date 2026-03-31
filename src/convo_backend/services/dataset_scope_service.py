from __future__ import annotations

"""
Dataset scope resolution for the account-level Research Assistant.

This service converts a raw client selection such as:

    account_id = "account_001"
    dataset_ids = ["study_a", "study_b", "study_b", "   ", "study_c"]

into a safe, normalized, permission-filtered scope that downstream retrieval
can use without re-implementing selection cleanup and access filtering.

Why this exists
---------------
The backend currently lacks a centralized dataset access/scope layer for the
Research Assistant. This service establishes that boundary so the rest of the
assistant pipeline can assume:

- dataset IDs are normalized and deduplicated
- the account scope is explicit
- only accessible datasets are included in the resolved scope
- any dropped/inaccessible/missing datasets are reported as warnings

Important MVP selector note
---------------------------
In the current backend slice, requested `dataset_ids` are still study-backed
selectors. That means the storage adapter resolves them against `studies.id`
until a true dataset entity or mapping layer is introduced.

This service keeps the `dataset_id` field explicit so the higher-level API and
citation contracts remain stable when a separate dataset abstraction is added
later.

What this service does NOT do
-----------------------------
- It does not perform retrieval.
- It does not generate answers.
- It does not enforce HTTP behavior directly.
- It does not assume any specific frontend representation.
"""

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True, frozen=True)
class DatasetScopeItem:
    """
    One normalized dataset in the resolved assistant scope.

    Fields
    ------
    dataset_id:
        Stable frontend-facing selected dataset identifier.

        Current MVP behavior:
        this is still study-backed and normally equals study_id.

        Future behavior:
        this may diverge from study_id once a true dataset entity or mapping
        layer exists.
    study_id:
        Authoritative study identifier used for storage/retrieval joins.
    project_id:
        Optional project identifier when the source dataset belongs to a project.
    account_id:
        Owning account identifier.
    title:
        Human-readable dataset/study title for diagnostics/UI summaries.
    accessible:
        Whether this dataset is accessible to the current actor. The resolved
        scope returned by the service only includes accessible=True items, but
        the flag is preserved for clarity/debugging.
    raw:
        Original storage payload for debugging or downstream extensions.
    """

    dataset_id: str
    study_id: str
    account_id: str
    project_id: Optional[str] = None
    title: Optional[str] = None
    accessible: bool = True
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True, frozen=True)
class DatasetScopeResolutionResult:
    """
    Result of scope normalization and permission filtering.

    Fields
    ------
    requested_dataset_ids:
        Dataset IDs after normalization + deduplication, before access filtering.
    datasets:
        Final resolved scope items safe for downstream retrieval.
    dropped_dataset_ids:
        Requested dataset IDs that did not survive scope resolution. These may
        be missing, inaccessible, malformed, or account-mismatched.
    warnings:
        Human-readable warning strings suitable for returning to API consumers.
    """

    requested_dataset_ids: list[str]
    datasets: list[DatasetScopeItem]
    dropped_dataset_ids: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def selected_dataset_count(self) -> int:
        """Count of normalized requested datasets before filtering."""
        return len(self.requested_dataset_ids)

    @property
    def resolved_dataset_count(self) -> int:
        """Count of datasets retained in the final safe scope."""
        return len(self.datasets)

    @property
    def has_accessible_scope(self) -> bool:
        """Whether any datasets remain after filtering."""
        return bool(self.datasets)


class DatasetScopeService:
    """
    Resolve selected datasets into a normalized, permission-filtered scope.

    Typical usage
    -------------
    >>> service = DatasetScopeService(storage=some_storage)
    >>> result = await service.resolve_scope(
    ...     account_id="account_001",
    ...     dataset_ids=["study_1", "study_2"],
    ...     actor_user_id="user_123",
    ... )

    Downstream callers can then use:
    - result.datasets
    - result.warnings
    - result.resolved_dataset_count
    """

    def __init__(self, storage: Optional[Any] = None) -> None:
        """
        Initialize the scope service.

        Parameters
        ----------
        storage:
            Optional storage adapter. This is intentionally duck-typed to keep
            the service easy to test and decoupled from one concrete storage
            implementation.
        """
        self.storage = storage

    async def resolve_scope(
        self,
        account_id: str,
        dataset_ids: list[str],
        actor_user_id: Optional[str] = None,
    ) -> DatasetScopeResolutionResult:
        """
        Normalize dataset selection and resolve a safe accessible scope.

        Parameters
        ----------
        account_id:
            Explicit account scope for the query.
        dataset_ids:
            Raw dataset IDs from the caller. These may contain duplicates,
            blanks, or invalid entries.

            Current MVP note:
            these selectors are expected to be study-backed.
        actor_user_id:
            Optional authenticated user identifier for permission-aware storage
            filtering.

        Returns
        -------
        DatasetScopeResolutionResult
            Final normalized scope plus warnings.

        Raises
        ------
        ValueError
            If account_id is invalid, dataset_ids are malformed, or the final
            normalized request contains no dataset IDs.
        RuntimeError
            If storage is not configured or does not expose the expected
            contract.
        PermissionError
            If no accessible datasets remain after filtering.
        """
        normalized_account_id = self._normalize_required_string(
            "account_id",
            account_id,
        )
        normalized_dataset_ids = self._dedupe_dataset_ids(dataset_ids)

        storage_rows = await self._fetch_dataset_rows(
            account_id=normalized_account_id,
            dataset_ids=normalized_dataset_ids,
            actor_user_id=actor_user_id,
        )

        normalized_items: list[DatasetScopeItem] = []
        dropped_dataset_ids: list[str] = []

        resolved_requested_ids: set[str] = set()

        for row in storage_rows:
            item = self._validate_dataset_payload(
                row=row,
                requested_account_id=normalized_account_id,
                requested_dataset_ids=normalized_dataset_ids,
            )

            if not item.accessible:
                dropped_dataset_ids.append(item.dataset_id)
                continue

            normalized_items.append(item)
            resolved_requested_ids.add(item.dataset_id)

        for dataset_id in normalized_dataset_ids:
            if dataset_id not in resolved_requested_ids and dataset_id not in dropped_dataset_ids:
                dropped_dataset_ids.append(dataset_id)

        warnings = self._build_warning_messages(
            requested_dataset_ids=normalized_dataset_ids,
            resolved_items=normalized_items,
            dropped_dataset_ids=dropped_dataset_ids,
        )

        result = DatasetScopeResolutionResult(
            requested_dataset_ids=normalized_dataset_ids,
            datasets=normalized_items,
            dropped_dataset_ids=dropped_dataset_ids,
            warnings=warnings,
        )

        if not result.has_accessible_scope:
            raise PermissionError("No accessible datasets available for the selected scope")

        return result

    def _dedupe_dataset_ids(self, dataset_ids: list[str]) -> list[str]:
        """
        Normalize, clean, and deduplicate raw dataset IDs.

        Rules
        -----
        - input must be a list
        - None values are ignored
        - blank strings are ignored
        - all non-empty IDs are trimmed
        - duplicates are removed while preserving original order

        Raises
        ------
        TypeError
            If dataset_ids is not a list or contains non-string values.
        ValueError
            If no usable dataset IDs remain after normalization.
        """
        if not isinstance(dataset_ids, list):
            raise TypeError("dataset_ids must be a list of strings")

        normalized: list[str] = []
        seen: set[str] = set()

        for item in dataset_ids:
            if item is None:
                continue
            if not isinstance(item, str):
                raise TypeError("dataset_ids must contain only strings")

            dataset_id = item.strip()
            if not dataset_id:
                continue

            if dataset_id not in seen:
                normalized.append(dataset_id)
                seen.add(dataset_id)

        if not normalized:
            raise ValueError("at least one non-empty dataset_id is required")

        return normalized

    def _build_warning_messages(
        self,
        requested_dataset_ids: list[str],
        resolved_items: list[DatasetScopeItem],
        dropped_dataset_ids: list[str],
    ) -> list[str]:
        """
        Build human-readable warning messages for partially resolved scopes.

        Warnings are intentionally concise so they can be returned directly in
        API responses or logs.
        """
        warnings: list[str] = []

        if not requested_dataset_ids:
            return warnings

        if dropped_dataset_ids:
            warnings.append(
                "Some selected datasets were removed from scope because they were "
                "missing, inaccessible, or invalid."
            )
            warnings.append(
                f"Dropped dataset_ids: {', '.join(sorted(set(dropped_dataset_ids)))}"
            )

        if resolved_items and len(resolved_items) < len(requested_dataset_ids):
            warnings.append(
                f"Resolved {len(resolved_items)} of {len(requested_dataset_ids)} selected datasets."
            )

        return warnings

    def _validate_dataset_payload(
        self,
        row: dict[str, Any],
        requested_account_id: str,
        requested_dataset_ids: list[str],
    ) -> DatasetScopeItem:
        """
        Validate and normalize one storage row into a DatasetScopeItem.

        Accepted row keys
        -----------------
        The storage row may contain one or more of:
        - dataset_id
        - id                    (fallback alias for dataset_id)
        - study_id
        - project_id
        - account_id
        - title
        - name                  (fallback alias for title)
        - accessible            (optional; defaults to True)

        Raises
        ------
        TypeError
            If row is not a dictionary.
        ValueError
            If required identifiers are missing/invalid.
        """
        if not isinstance(row, dict):
            raise TypeError("dataset storage rows must be dictionaries")

        dataset_id = self._coalesce_string(row, "dataset_id", "id")
        study_id = self._coalesce_string(row, "study_id")
        account_id = self._coalesce_string(row, "account_id")
        project_id = self._coalesce_optional_string(row, "project_id")
        title = self._coalesce_optional_string(row, "title", "name")

        if not dataset_id:
            raise ValueError("dataset row is missing dataset_id")
        if not study_id:
            raise ValueError(f"dataset row for dataset_id='{dataset_id}' is missing study_id")
        if not account_id:
            raise ValueError(f"dataset row for dataset_id='{dataset_id}' is missing account_id")

        if account_id != requested_account_id:
            raise ValueError(
                f"dataset_id='{dataset_id}' belongs to a different account than requested"
            )

        if dataset_id not in requested_dataset_ids:
            raise ValueError(
                f"storage returned unexpected dataset_id='{dataset_id}' outside requested scope"
            )

        accessible = row.get("accessible", True)
        if not isinstance(accessible, bool):
            accessible = bool(accessible)

        return DatasetScopeItem(
            dataset_id=dataset_id,
            study_id=study_id,
            project_id=project_id,
            account_id=account_id,
            title=title,
            accessible=accessible,
            raw=dict(row),
        )

    async def _fetch_dataset_rows(
        self,
        account_id: str,
        dataset_ids: list[str],
        actor_user_id: Optional[str],
    ) -> list[dict[str, Any]]:
        """
        Fetch candidate dataset rows from storage.

        Preferred storage methods
        -------------------------
        1. list_accessible_datasets(...)
        2. get_datasets_by_ids(...)

        Raises
        ------
        RuntimeError
            If storage is missing or does not implement the expected contract.
        TypeError
            If the storage method returns a non-list payload.
        """
        storage = self.storage
        if storage is None:
            raise RuntimeError("dataset scope storage is required")

        if hasattr(storage, "list_accessible_datasets"):
            rows = await storage.list_accessible_datasets(
                account_id=account_id,
                dataset_ids=dataset_ids,
                actor_user_id=actor_user_id,
            )
        elif hasattr(storage, "get_datasets_by_ids"):
            rows = await storage.get_datasets_by_ids(
                account_id=account_id,
                dataset_ids=dataset_ids,
                actor_user_id=actor_user_id,
            )
        else:
            raise RuntimeError(
                "dataset scope storage must implement either "
                "list_accessible_datasets(...) or get_datasets_by_ids(...)"
            )

        if not isinstance(rows, list):
            raise TypeError("dataset scope storage must return a list of dictionaries")

        return rows

    @staticmethod
    def _normalize_required_string(field_name: str, value: Any) -> str:
        """
        Normalize a required string field.

        Raises
        ------
        TypeError
            If the value is not a string.
        ValueError
            If the trimmed string is empty.
        """
        if not isinstance(value, str):
            raise TypeError(f"{field_name} must be a string")

        normalized = value.strip()
        if not normalized:
            raise ValueError(f"{field_name} must not be empty")

        return normalized

    @staticmethod
    def _coalesce_string(row: dict[str, Any], *keys: str) -> Optional[str]:
        """
        Return the first non-empty trimmed string found in row[key] among keys.
        """
        for key in keys:
            value = row.get(key)
            if isinstance(value, str):
                trimmed = value.strip()
                if trimmed:
                    return trimmed
        return None

    @staticmethod
    def _coalesce_optional_string(row: dict[str, Any], *keys: str) -> Optional[str]:
        """
        Return the first non-empty trimmed string found in row[key] among keys,
        otherwise None.
        """
        return DatasetScopeService._coalesce_string(row, *keys)
