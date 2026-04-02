"""
Background translation service for pre-computing question translations.
This service runs when studies are created/updated to translate questions
to common languages, reducing runtime translation delays.
"""

import asyncio
import logging
from typing import List, Dict, Optional
from datetime import datetime
import os
from supabase import create_client

from convo_backend.collect.translation.question_translator import get_translator

logger = logging.getLogger("background-translator")

# Module-level Supabase singleton — created once and reused by all service
# instances so we never open more than one connection pool per process.
_SHARED_SUPABASE = None

def _get_supabase_singleton():
    global _SHARED_SUPABASE
    if _SHARED_SUPABASE is None:
        url = os.getenv("SUPABASE_URL")
        key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        if url and key:
            _SHARED_SUPABASE = create_client(url, key)
    return _SHARED_SUPABASE

# Common languages for pre-translation (excluding Cantonese as per requirement)
COMMON_LANGUAGES = ['en', 'fr', 'es', 'de', 'zh', 'nl']  # Added Dutch

# Languages that should never be pre-translated (always runtime)
RUNTIME_ONLY_LANGUAGES = {'yue','ja', 'hi', 'pt', 'ko', 'ar'}  # Cantonese

class BackgroundTranslationService:
    """Service for pre-translating study questions to common languages."""
    
    def __init__(self):
        """Initialize the translation service."""
        self.supabase = _get_supabase_singleton()
        self.translator = None
        self._translation_queue = asyncio.Queue()
        self._is_running = False
    
    async def translate_study_questions(
        self, 
        study_id: str, 
        study_language: str,
        target_languages: Optional[List[str]] = None
    ) -> Dict[str, int]:
        """
        Pre-translate all questions for a study to common languages.
        
        Args:
            study_id: ID of the study
            study_language: Source language of the study
            target_languages: Optional list of target languages (defaults to COMMON_LANGUAGES)
            
        Returns:
            Dictionary mapping language codes to number of translations created
        """
        if not self.translator:
            self.translator = await get_translator()
        
        # Use provided languages or default to common languages
        languages = target_languages or COMMON_LANGUAGES

        # Filter out runtime-only languages but KEEP all common languages including English
        # We want to translate TO English even if the source is another language
        languages = [
            lang for lang in languages
            if lang not in RUNTIME_ONLY_LANGUAGES
        ]
        
        logger.info(f"Starting translation for study {study_id} from {study_language} to {languages}")
        
        # Fetch questions for the study
        questions_response = self.supabase.table("studies_questions")\
            .select("*")\
            .eq("study_id", study_id)\
            .execute()
        
        if not questions_response.data:
            logger.warning(f"No questions found for study {study_id}")
            return {}
        
        questions = questions_response.data
        logger.info(f"Found {len(questions)} questions to translate")
        
        translation_stats = {}
        
        for target_lang in languages:
            try:
                # Check if translations already exist
                existing = self.supabase.table("studies_questions_translations")\
                    .select("question_id")\
                    .in_("question_id", [q['id'] for q in questions])\
                    .eq("target_language", target_lang)\
                    .execute()
                
                existing_ids = {t['question_id'] for t in existing.data} if existing.data else set()
                
                # Filter questions that need translation
                questions_to_translate = [
                    q for q in questions 
                    if q['id'] not in existing_ids
                ]
                
                if not questions_to_translate:
                    logger.info(f"All questions already translated to {target_lang}")
                    translation_stats[target_lang] = 0
                    continue
                
                logger.info(f"Translating {len(questions_to_translate)} questions to {target_lang}")
                
                # Translate questions
                translated = await self.translator.translate_questions(
                    questions_to_translate, 
                    study_language, 
                    target_lang
                )
                
                # Store translations in database
                translations_to_insert = []
                for orig, trans in zip(questions_to_translate, translated):
                    translations_to_insert.append({
                        'question_id': orig['id'],
                        'target_language': target_lang,
                        'translated_question': trans['question'],
                        'original_question': orig['question'],
                        'created_at': datetime.utcnow().isoformat(),
                        'updated_at': datetime.utcnow().isoformat()
                    })
                
                if translations_to_insert:
                    # Insert in batches to avoid large requests
                    batch_size = 10
                    for i in range(0, len(translations_to_insert), batch_size):
                        batch = translations_to_insert[i:i + batch_size]
                        self.supabase.table("studies_questions_translations")\
                            .upsert(batch)\
                            .execute()
                    
                    logger.info(f"Stored {len(translations_to_insert)} translations for {target_lang}")
                    translation_stats[target_lang] = len(translations_to_insert)
                
                # Small delay to avoid rate limiting
                await asyncio.sleep(0.5)
                
            except Exception as e:
                logger.error(f"Failed to translate to {target_lang}: {e}")
                translation_stats[target_lang] = -1  # Mark as error
        
        return translation_stats
    
    async def start_worker(self):
        """Start the background translation worker."""
        self._is_running = True
        logger.info("Background translation worker started")
        
        while self._is_running:
            try:
                # Get translation job from queue (wait up to 1 second)
                job = await asyncio.wait_for(
                    self._translation_queue.get(), 
                    timeout=1.0
                )
                
                study_id = job['study_id']
                study_language = job['study_language']
                
                logger.info(f"Processing translation job for study {study_id}")
                
                # Perform translation
                stats = await self.translate_study_questions(study_id, study_language)
                
                logger.info(f"Translation job completed: {stats}")
                
            except asyncio.TimeoutError:
                # No jobs in queue, continue
                continue
            except Exception as e:
                logger.error(f"Error in translation worker: {e}")
                await asyncio.sleep(5)  # Wait before retrying
    
    async def queue_translation(self, study_id: str, study_language: str):
        """
        Queue a study for background translation.
        
        Args:
            study_id: ID of the study to translate
            study_language: Source language of the study
        """
        await self._translation_queue.put({
            'study_id': study_id,
            'study_language': study_language
        })
        logger.info(f"Queued translation for study {study_id}")
    
    def stop_worker(self):
        """Stop the background translation worker."""
        self._is_running = False
        logger.info("Background translation worker stopped")

# Singleton instance and worker task reference.
# Keeping the task reference prevents the GC from silently cancelling it.
_service_instance = None
_service_lock = asyncio.Lock()
_worker_task = None

async def get_translation_service() -> BackgroundTranslationService:
    """Get or create singleton translation service instance."""
    global _service_instance
    
    if _service_instance is None:
        async with _service_lock:
            if _service_instance is None:
                _service_instance = BackgroundTranslationService()
    
    return _service_instance

async def translate_study_on_creation(study_id: str, study_language: str):
    """
    Helper function to trigger translation when a study is created.
    This should be called from the study creation endpoint.
    
    Args:
        study_id: ID of the newly created study
        study_language: Language of the study
    """
    try:
        service = await get_translation_service()
        
        # Queue the translation job
        await service.queue_translation(study_id, study_language)
        
        # Start worker if not running. Store the task reference so the GC
        # doesn't silently cancel the background loop.
        if not service._is_running:
            global _worker_task
            _worker_task = asyncio.create_task(service.start_worker())
            _worker_task.add_done_callback(lambda t: (
                logger.warning(f"[Translation] Worker task ended unexpectedly: {t.exception()}")
                if not t.cancelled() and t.exception() else None
            ))
        
        logger.info(f"Translation queued for new study {study_id}")
        
    except Exception as e:
        logger.error(f"Failed to queue translation for study {study_id}: {e}")
        # Don't fail study creation if translation fails
        pass
