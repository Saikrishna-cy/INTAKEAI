import os
import asyncio
import logging
from typing import Optional

from supabase import create_client, Client

logger = logging.getLogger("convo-supabase-worker")

# Reuse a single Supabase client for read/update operations.
# This avoids recreating the HTTP connection pool on every call.
_supabase_client: Optional[Client] = None


def _get_supabase_client() -> Client:
    """
    Return the cached Supabase client, creating it on first use.

    Raises
    ------
    RuntimeError
        If required environment variables are missing.
    """
    global _supabase_client

    if _supabase_client is None:
        url = os.getenv("SUPABASE_URL")
        service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

        if not url or not service_role_key:
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY environment variables must be set."
            )

        _supabase_client = create_client(url, service_role_key)

    return _supabase_client


async def set_participant_language_async(participant_id: str, language: str) -> None:
    """
    Persist the participant's selected interview language.

    This is used by the chat interview start flow so the frontend can send:
        {
          "participant_id": "...",
          "language": "es"
        }

    The backend should:
    1. save the participant's selected language
    2. fetch study/questions/agent with translation metadata
    3. start the session in that language

    Parameters
    ----------
    participant_id : str
        ID from studies_participant_responses.id

    language : str
        Selected participant language code, e.g. "en", "es", "ko"

    Returns
    -------
    None

    Raises
    ------
    ValueError
        If participant_id or language is empty.
    """

    if not participant_id or not str(participant_id).strip():
        raise ValueError("participant_id must be a non-empty string")

    if not language or not str(language).strip():
        raise ValueError("language must be a non-empty string")

    normalized_language = str(language).strip().lower()

    def _update_language_sync() -> None:
        """
        Synchronous update operation executed in a thread pool so the event loop
        is not blocked by the Supabase client.
        """
        supabase_client = _get_supabase_client()

        response = (
            supabase_client
            .table("studies_participant_responses")
            .update({"language": normalized_language})
            .eq("id", participant_id)
            .execute()
        )

        if not response.data:
            logger.warning(
                f"No participant language row updated for participant_id={participant_id}"
            )
        else:
            logger.info(
                f"Updated participant {participant_id} language to '{normalized_language}'"
            )

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _update_language_sync)


async def fetch_study_and_questions_async(participant_id: str):
    """
    Async version of fetch_study_and_questions to avoid blocking the event loop.

    Returns
    -------
    tuple
        (study, questions, agent, participant_language)

        Returns (None, None, None, None) on critical lookup failure.
    """

    def _fetch_sync():
        """
        Synchronous fetch operation executed in a thread pool.
        """
        supabase_client = _get_supabase_client()

        # Fetch participant row to resolve study + selected language
        response = (
            supabase_client
            .table("studies_participant_responses")
            .select("study_id,language")
            .eq("id", participant_id)
            .execute()
        )

        study_id = response.data[0]["study_id"] if response.data else None
        participant_language = response.data[0]["language"] if response.data else None

        logger.info(
            f"Fetched participant {participant_id} — language: {participant_language}, study_id: {study_id}"
        )

        if not study_id:
            logger.error(f"Study ID not found for participant id {participant_id}")
            return None, None, None, None

        # Fetch study
        study_response = (
            supabase_client
            .table("studies")
            .select("*")
            .eq("id", study_id)
            .execute()
        )
        study = study_response.data[0] if study_response.data else None

        if not study:
            logger.error(f"Study with id {study_id} not found")
            return None, None, None, None

        # Fallback to study language if participant language is not set
        if not participant_language:
            participant_language = study.get("language", "en")
            logger.info(
                f"Participant {participant_id} has no language set, "
                f"using study language: {participant_language}"
            )

        # Fetch ordered study questions
        questions_response = (
            supabase_client
            .table("studies_questions")
            .select("*")
            .eq("study_id", study_id)
            .order("order", desc=False)
            .execute()
        )
        questions = questions_response.data if questions_response.data else []

        if not questions:
            logger.warning(f"No questions found for study_id {study_id}")

        # Fetch agent configuration safely
        agents_data = (
            supabase_client
            .table("studies_agents")
            .select("*")
            .eq("study_id", study_id)
            .execute()
            .data
        )

        if not agents_data:
            logger.error(f"No agent configured for study_id {study_id}")
            return None, None, None, None

        agent = agents_data[0]

        return study, questions, agent, participant_language

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _fetch_sync)


async def fetch_study_and_questions_with_translations_async(participant_id: str):
    """
    Async version of fetch_study_and_questions that also fetches cached translations.

    This function:
    1. fetches study metadata
    2. fetches study questions
    3. fetches agent configuration
    4. fetches cached translated questions when available
    5. annotates each question with translation metadata flags

    Parameters
    ----------
    participant_id : str
        Participant response row ID.

    Returns
    -------
    tuple
        (study, enhanced_questions, agent, participant_language)

        enhanced_questions contains:
        - translated_question
        - has_cached_translation
        - needs_runtime_translation
        - target_language

        Returns (None, None, None, None) on critical failure.
    """

    def _fetch_with_translations_sync():
        """
        Synchronous fetch operation with translation metadata, executed in a thread pool.
        """
        supabase_client = _get_supabase_client()

        # Fetch participant row to resolve study + selected language
        response = (
            supabase_client
            .table("studies_participant_responses")
            .select("study_id,language")
            .eq("id", participant_id)
            .execute()
        )

        study_id = response.data[0]["study_id"] if response.data else None
        participant_language = response.data[0]["language"] if response.data else None

        logger.info(
            f"Fetched participant {participant_id} — language: {participant_language}, study_id: {study_id}"
        )

        if not study_id:
            logger.error(f"Study ID not found for participant id {participant_id}")
            return None, None, None, None

        # Fetch study
        study_response = (
            supabase_client
            .table("studies")
            .select("*")
            .eq("id", study_id)
            .execute()
        )
        study = study_response.data[0] if study_response.data else None

        if not study:
            logger.error(f"Study with id {study_id} not found")
            return None, None, None, None

        # Fallback to study language if participant language is not set
        if not participant_language:
            participant_language = study.get("language", "en")
            logger.info(
                f"Participant {participant_id} has no language set, "
                f"using study language: {participant_language}"
            )

        # Fetch ordered study questions
        questions_response = (
            supabase_client
            .table("studies_questions")
            .select("*")
            .eq("study_id", study_id)
            .order("order", desc=False)
            .execute()
        )
        questions = questions_response.data if questions_response.data else []

        # Fetch agent configuration safely
        agents_data = (
            supabase_client
            .table("studies_agents")
            .select("*")
            .eq("study_id", study_id)
            .execute()
            .data
        )

        if not agents_data:
            logger.error(f"No agent configured for study_id {study_id}")
            return None, None, None, None

        agent = agents_data[0]

        if not questions:
            logger.warning(f"No questions found for study_id {study_id}")
            return study, [], agent, participant_language

        # Gather question IDs for cached translation lookup
        question_ids = [q["id"] for q in questions]

        # Supported languages for cached translations.
        # Cantonese ("yue") is intentionally excluded and should always use runtime translation.
        supported_languages = {"en", "fr", "es", "de", "zh", "ja", "hi", "pt", "ko", "ar"}
        use_cached_translations = participant_language in supported_languages

        cached_translations = {}

        if use_cached_translations and question_ids:
            translations_response = (
                supabase_client
                .table("studies_questions_translations")
                .select("question_id,translated_question")
                .in_("question_id", question_ids)
                .eq("target_language", participant_language)
                .execute()
            )

            for translation in translations_response.data:
                translated = translation.get("translated_question")
                if translated:
                    cached_translations[translation["question_id"]] = translated

            logger.info(
                f"Found {len(cached_translations)} cached translations for "
                f"language '{participant_language}' out of {len(questions)} questions"
            )

        # Merge translation metadata into each question row
        enhanced_questions = []

        for question in questions:
            question_id = question["id"]
            enhanced_question = question.copy()

            if question_id in cached_translations:
                enhanced_question["translated_question"] = cached_translations[question_id]
                enhanced_question["has_cached_translation"] = True
                enhanced_question["needs_runtime_translation"] = False
            else:
                enhanced_question["translated_question"] = None
                enhanced_question["has_cached_translation"] = False
                enhanced_question["needs_runtime_translation"] = (
                    participant_language == "yue"
                    or (
                        participant_language != "en"
                        and not enhanced_question["has_cached_translation"]
                    )
                )

            enhanced_question["target_language"] = participant_language
            enhanced_questions.append(enhanced_question)

        return study, enhanced_questions, agent, participant_language

    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _fetch_with_translations_sync)


async def save_chat_transcript_async(
    participant_id: str,
    transcript_payload: dict,
    participant_language: str,
    status: str = "active",
    is_complete: bool = False,
) -> None:
    """
    Persist the current chat interview transcript snapshot to storage.

    This stores chat interviews in the existing studies_participant_responses row
    so downstream systems can access a transcript-like artifact without requiring
    a separate schema for chat mode.

    Updated fields
    --------------
    - transcript
    - mode = "chat"
    - language
    - status
    - is_complete

    Parameters
    ----------
    participant_id : str
        ID from studies_participant_responses.id

    transcript_payload : dict
        Normalized transcript-like payload for chat mode.

    participant_language : str
        Active participant language for the interview.

    status : str, default="active"
        Current session status, e.g. "active", "completed", "closed".

    is_complete : bool, default=False
        Whether the interview is fully completed.
    """
    if not participant_id or not str(participant_id).strip():
        raise ValueError("participant_id must be a non-empty string")

    if not isinstance(transcript_payload, dict):
        raise ValueError("transcript_payload must be a dictionary")

    normalized_language = (participant_language or "en").strip().lower()
    requested_status = (status or "active").strip().lower()

    status_map = {
        "pending": "PENDING",
        "active": "IN_PROGRESS",
        "in_progress": "IN_PROGRESS",
        "completed": "COMPLETED",
        "closed": "COMPLETED" if is_complete else "CANCELLED",
        "cancelled": "CANCELLED",
        "canceled": "CANCELLED",
    }
    normalized_status = status_map.get(requested_status, "IN_PROGRESS")

    def _save_chat_transcript_sync() -> None:
        supabase_client = _get_supabase_client()

        response = (
            supabase_client
            .table("studies_participant_responses")
            .update({
                "transcript": transcript_payload,
                "mode": "TEXT_CHAT",
                "language": normalized_language,
                "status": normalized_status,
                "is_complete": is_complete,
            })
            .eq("id", participant_id)
            .execute()
        )

        if not response.data:
            logger.warning(
                f"No participant response row updated while saving chat transcript for participant_id={participant_id}"
            )
        else:
            logger.info(
                f"Saved chat transcript snapshot for participant_id={participant_id}, "
                f"status={normalized_status}, is_complete={is_complete}"
            )

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _save_chat_transcript_sync)
