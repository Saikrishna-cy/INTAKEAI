import os
import asyncio
from supabase import create_client, Client
import logging
from typing import Optional

logger = logging.getLogger("convo-supabase-worker")

# Fix #20: Singleton client — avoids re-creating the HTTP connection pool on every call.
# The Supabase sync client is thread-safe for read operations used here.
_supabase_client: Optional[Client] = None


def _get_supabase_client() -> Client:
    """Return the cached Supabase client, creating it on first use."""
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


async def fetch_study_and_questions_async(participant_id):
    """Async version of fetch_study_and_questions to prevent blocking the event loop."""

    def _fetch_sync():
        supabase_client = _get_supabase_client()

        # Fix #3: removed print(response) — was leaking raw DB rows to stdout
        response = supabase_client.table("studies_participant_responses").select(
            "study_id,language"
        ).eq("id", participant_id).execute()

        study_id = response.data[0]['study_id'] if response.data else None
        participant_language = response.data[0]['language'] if response.data else None
        logger.info(
            f"Fetched participant {participant_id} — language: {participant_language}, study_id: {study_id}"
        )

        if not study_id:
            logger.error(f"Study ID not found for participant id {participant_id}")
            return None, None, None, None

        study_response = supabase_client.table("studies").select("*").eq("id", study_id).execute()
        study = study_response.data[0] if study_response.data else None

        if not study:
            logger.error(f"Study with id {study_id} not found")
            return None, None, None, None

        if not participant_language:
            participant_language = study.get('language', 'en')
            logger.info(
                f"Participant {participant_id} has no language set, "
                f"using study language: {participant_language}"
            )

        questions_response = supabase_client.table("studies_questions").select("*").eq(
            "study_id", study_id
        ).order("order", desc=False).execute()
        questions = questions_response.data if questions_response.data else []

        if not questions:
            logger.warning(f"No questions found for study_id {study_id}")

        # Fix #2: guard against missing agent — .data[0] raised IndexError when unconfigured
        agents_data = supabase_client.table('studies_agents').select('*').eq(
            'study_id', study_id
        ).execute().data
        if not agents_data:
            logger.error(f"No agent configured for study_id {study_id}")
            return None, None, None, None
        agent = agents_data[0]

        return study, questions, agent, participant_language

    # Fix #9: use get_running_loop() — get_event_loop() is deprecated in Python 3.10+
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _fetch_sync)


async def fetch_study_and_questions_with_translations_async(participant_id):
    """
    Async version of fetch_study_and_questions that also fetches cached translations.

    Returns:
        tuple: (study, enhanced_questions, agent, participant_language)
               where enhanced_questions includes cached translations and translation flags.
               Returns (None, None, None, None) on critical failure.
    """

    def _fetch_with_translations_sync():
        supabase_client = _get_supabase_client()

        # Fix #3: removed print(response)
        response = supabase_client.table("studies_participant_responses").select(
            "study_id,language"
        ).eq("id", participant_id).execute()

        study_id = response.data[0]['study_id'] if response.data else None
        participant_language = response.data[0]['language'] if response.data else None
        logger.info(
            f"Fetched participant {participant_id} — language: {participant_language}, study_id: {study_id}"
        )

        if not study_id:
            logger.error(f"Study ID not found for participant id {participant_id}")
            return None, None, None, None

        study_response = supabase_client.table("studies").select("*").eq("id", study_id).execute()
        study = study_response.data[0] if study_response.data else None

        if not study:
            logger.error(f"Study with id {study_id} not found")
            return None, None, None, None

        if not participant_language:
            participant_language = study.get('language', 'en')
            logger.info(
                f"Participant {participant_id} has no language set, "
                f"using study language: {participant_language}"
            )

        questions_response = supabase_client.table("studies_questions").select("*").eq(
            "study_id", study_id
        ).order("order", desc=False).execute()
        questions = questions_response.data if questions_response.data else []

        # Fix #2 + #18: guard agent lookup before using .data[0]
        agents_data = supabase_client.table('studies_agents').select('*').eq(
            'study_id', study_id
        ).execute().data
        if not agents_data:
            logger.error(f"No agent configured for study_id {study_id}")
            return None, None, None, None
        agent = agents_data[0]

        if not questions:
            logger.warning(f"No questions found for study_id {study_id}")
            # Return valid agent instead of None so callers don't crash on agent.get(...)
            return study, [], agent, participant_language

        question_ids = [q['id'] for q in questions]

        # Supported languages for cached translations (Cantonese excluded — always runtime)
        supported_languages = {'en', 'fr', 'es', 'de', 'zh', 'ja', 'hi', 'pt', 'ko', 'ar'}
        use_cached_translations = participant_language in supported_languages

        cached_translations = {}
        if use_cached_translations and question_ids:
            translations_response = supabase_client.table(
                "studies_questions_translations"
            ).select("question_id,translated_question").in_(
                "question_id", question_ids
            ).eq("target_language", participant_language).execute()

            for translation in translations_response.data:
                cached_translations[translation['question_id']] = translation['translated_question']

            logger.info(
                f"Found {len(cached_translations)} cached translations for "
                f"language '{participant_language}' out of {len(questions)} questions"
            )

        enhanced_questions = []
        for question in questions:
            question_id = question['id']
            enhanced_question = question.copy()

            if question_id in cached_translations:
                enhanced_question['translated_question'] = cached_translations[question_id]
                enhanced_question['has_cached_translation'] = True
                enhanced_question['needs_runtime_translation'] = False
            else:
                enhanced_question['translated_question'] = None
                enhanced_question['has_cached_translation'] = False
                enhanced_question['needs_runtime_translation'] = (
                    participant_language == 'yue'
                    or (participant_language != 'en' and not enhanced_question['has_cached_translation'])
                )

            enhanced_question['target_language'] = participant_language
            enhanced_questions.append(enhanced_question)

        return study, enhanced_questions, agent, participant_language

    # Fix #9: use get_running_loop()
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _fetch_with_translations_sync)
