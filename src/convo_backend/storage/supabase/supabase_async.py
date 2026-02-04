import os
import asyncio
from dotenv import load_dotenv
from supabase import create_client
import logging

logger = logging.getLogger("convo-supabase-worker")

async def fetch_study_and_questions_async(participant_id):
    """Async version of fetch_study_and_questions to prevent blocking the event loop."""
    
    def _fetch_sync():
        """Synchronous fetch operation to run in thread executor."""
        # Initialize Supabase client with service role key
        url = os.getenv("SUPABASE_URL")
        service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        supabase_client = create_client(url, service_role_key)

        # Fetch study_id from studies_participant_responses table
        response = supabase_client.table("studies_participant_responses").select("study_id,language").eq("id", participant_id).execute()
        print(response)
        study_id = response.data[0]['study_id'] if response.data else None
        participant_language = response.data[0]['language'] if response.data else None
        logger.info(f"Fetched participant {participant_id} - language: {participant_language}, study_id: {study_id}")

        if not study_id:
            logger.error(f"Study ID not found for participant id {participant_id}")
            return None, None, None, None

        # Fetch study by id
        study_response = supabase_client.table("studies").select("*").eq("id", study_id).execute()
        study = study_response.data[0] if study_response.data else None

        if not study:
            logger.error(f"Study with id {study_id} not found")
            return None, None, None, None

        # Use study's language as fallback if participant language is not set
        if not participant_language:
            participant_language = study.get('language', 'en')
            logger.info(f"Participant {participant_id} has no language set, using study language: {participant_language}")

        # Fetch study questions by study_id
        questions_response = supabase_client.table("studies_questions").select("*").eq("study_id", study_id).order("order", desc=False).execute()
        questions = questions_response.data if questions_response.data else []

        if not questions:
            logger.warning(f"No questions found for study_id {study_id}")
            
        agent = supabase_client.table('studies_agents').select('*').eq('study_id', study_id).execute().data[0]

        return study, questions, agent, participant_language
    
    # Run the synchronous function in a thread executor to avoid blocking
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _fetch_sync)


async def fetch_study_and_questions_with_translations_async(participant_id):
    """
    Async version of fetch_study_and_questions that also fetches cached translations.
    
    This function:
    1. Fetches study data and questions as before
    2. Also fetches any pre-computed translations from the translations table
    3. Merges the translations into the questions data
    4. Returns the enhanced data structure with translation flags
    
    Args:
        participant_id (str): The participant ID to fetch data for
        
    Returns:
        tuple: (study, enhanced_questions, agent, participant_language)
               where enhanced_questions includes cached translations and translation flags
    """
    
    def _fetch_with_translations_sync():
        """Synchronous fetch operation with translations to run in thread executor."""
        # Initialize Supabase client with service role key
        url = os.getenv("SUPABASE_URL")
        service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        supabase_client = create_client(url, service_role_key)

        # Fetch study_id from studies_participant_responses table
        response = supabase_client.table("studies_participant_responses").select("study_id,language").eq("id", participant_id).execute()
        print(response)
        study_id = response.data[0]['study_id'] if response.data else None
        participant_language = response.data[0]['language'] if response.data else None
        logger.info(f"Fetched participant {participant_id} - language: {participant_language}, study_id: {study_id}")

        if not study_id:
            logger.error(f"Study ID not found for participant id {participant_id}")
            return None, None, None, None

        # Fetch study by id
        study_response = supabase_client.table("studies").select("*").eq("id", study_id).execute()
        study = study_response.data[0] if study_response.data else None

        if not study:
            logger.error(f"Study with id {study_id} not found")
            return None, None, None, None

        # Use study's language as fallback if participant language is not set
        if not participant_language:
            participant_language = study.get('language', 'en')
            logger.info(f"Participant {participant_id} has no language set, using study language: {participant_language}")

        # Fetch study questions by study_id
        questions_response = supabase_client.table("studies_questions").select("*").eq("study_id", study_id).order("order", desc=False).execute()
        questions = questions_response.data if questions_response.data else []

        if not questions:
            logger.warning(f"No questions found for study_id {study_id}")
            return study, [], None, participant_language
            
        # Get question IDs for translation lookup
        question_ids = [q['id'] for q in questions]
        
        # Supported languages for cached translations (excluding Cantonese as requested)
        supported_languages = {'en', 'fr', 'es', 'de', 'zh', 'ja', 'hi', 'pt', 'ko', 'ar'}
        
        # Determine if we should look for cached translations
        use_cached_translations = participant_language in supported_languages
        
        cached_translations = {}
        if use_cached_translations and question_ids:
            # Fetch cached translations for the target language
            translations_response = supabase_client.table("studies_questions_translations").select(
                "question_id,translated_question"
            ).in_("question_id", question_ids).eq("target_language", participant_language).execute()
            
            # Create a mapping of question_id to translation
            for translation in translations_response.data:
                cached_translations[translation['question_id']] = translation['translated_question']
                
            logger.info(f"Found {len(cached_translations)} cached translations for language '{participant_language}' out of {len(questions)} questions")
        
        # Enhance questions with translation data
        enhanced_questions = []
        for question in questions:
            question_id = question['id']
            enhanced_question = question.copy()
            
            # Check if we have a cached translation for this question
            if question_id in cached_translations:
                enhanced_question['translated_question'] = cached_translations[question_id]
                enhanced_question['has_cached_translation'] = True
                enhanced_question['needs_runtime_translation'] = False
            else:
                # No cached translation available
                enhanced_question['translated_question'] = None
                enhanced_question['has_cached_translation'] = False
                # Cantonese (yue) always needs runtime translation
                # Other languages need runtime translation if no cached version exists
                enhanced_question['needs_runtime_translation'] = (
                    participant_language == 'yue' or  # Cantonese always needs runtime
                    (participant_language != 'en' and not enhanced_question['has_cached_translation'])  # Non-English without cache
                )
            
            # Add target language for reference
            enhanced_question['target_language'] = participant_language
            
            enhanced_questions.append(enhanced_question)
            
        agent = supabase_client.table('studies_agents').select('*').eq('study_id', study_id).execute().data[0]

        return study, enhanced_questions, agent, participant_language
    
    # Run the synchronous function in a thread executor to avoid blocking
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _fetch_with_translations_sync)