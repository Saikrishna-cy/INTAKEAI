"""
Question translation module for cross-language matching.
Translates questions to participant's language for better semantic matching.
"""

import os
import logging
from typing import List, Dict, Optional
from openai import AsyncOpenAI
import asyncio
import json

logger = logging.getLogger("question-translator")

class QuestionTranslator:
    """Translates questions to match participant language using GPT-4."""
    
    def __init__(self):
        self.client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self._cache = {}  # Cache translations to avoid repeated API calls
        
    async def translate_questions(
        self, 
        questions: List[Dict], 
        from_lang: str, 
        to_lang: str
    ) -> List[Dict]:
        """
        Translate questions from one language to another.
        
        Args:
            questions: List of question dictionaries
            from_lang: Source language code (e.g., 'fr', 'en')
            to_lang: Target language code
            
        Returns:
            List of questions with translated text
        """
        # Normalize language codes
        from_lang = (from_lang or 'en').lower()[:2]
        to_lang = (to_lang or 'en').lower()[:2]
        
        # If languages are the same, return original
        if from_lang == to_lang:
            logger.info(f"No translation needed: {from_lang} == {to_lang}")
            return questions
            
        # Create cache key
        cache_key = f"{from_lang}_{to_lang}_" + "_".join([q.get('id', str(i)) for i, q in enumerate(questions)])
        
        # Check cache
        if cache_key in self._cache:
            logger.info(f"Using cached translation for {from_lang} -> {to_lang}")
            return self._cache[cache_key]
        
        logger.info(f"Translating {len(questions)} questions from {from_lang} to {to_lang}")
        
        # Prepare questions for translation
        question_texts = [q.get('question', '') for q in questions]
        
        # Create translation prompt
        prompt = self._create_translation_prompt(question_texts, from_lang, to_lang)
        
        try:
            # Call GPT-4 for translation
            import time
            start_time = time.time()
            
            response = await self.client.chat.completions.create(
                model="gpt-4o-mini",  # Fast and cheap for translation
                messages=[
                    {"role": "system", "content": "You are a professional translator. Translate the questions accurately while preserving their intent and tone. Output ONLY the translations, one per line."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3,  # Lower temperature for consistent translations
                max_tokens=1000
            )
            
            translation_time = time.time() - start_time
            logger.info(f"Translation completed in {translation_time:.2f}s")
            
            # Parse translated questions
            translated_text = response.choices[0].message.content
            translated_lines = [line.strip() for line in translated_text.split('\n') if line.strip()]
            
            # Create translated question objects
            translated_questions = []
            for i, question in enumerate(questions):
                translated_q = question.copy()
                if i < len(translated_lines):
                    # Log the translation for debugging
                    logger.info(f"Q{i+1}: '{question['question']}' -> '{translated_lines[i]}'")
                    
                    translated_q['question'] = translated_lines[i]
                    translated_q['original_question'] = question['question']
                    translated_q['translated_from'] = from_lang
                    translated_q['translated_to'] = to_lang
                else:
                    logger.warning(f"No translation for question {i+1}, using original")
                translated_questions.append(translated_q)
            
            # Cache the result
            self._cache[cache_key] = translated_questions
            
            logger.info(f"Successfully translated {len(translated_questions)} questions")
            return translated_questions
            
        except Exception as e:
            logger.error(f"Translation failed: {e}")
            # Fall back to original questions
            return questions
    
    def _create_translation_prompt(self, questions: List[str], from_lang: str, to_lang: str) -> str:
        """Create a translation prompt for GPT-4."""
        lang_names = {
            'en': 'English',
            'fr': 'French',
            'de': 'German',
            'es': 'Spanish',
            'it': 'Italian',
            'pt': 'Portuguese',
            'nl': 'Dutch',
            'pl': 'Polish',
            'ru': 'Russian',
            'ja': 'Japanese',
            'ko': 'Korean',
            'zh': 'Chinese',
            'ar': 'Arabic',
            'hi': 'Hindi',
            'sv': 'Swedish',
            'no': 'Norwegian',
            'da': 'Danish',
            'fi': 'Finnish',
            'yue': 'Cantonese',
            'zh-hk': 'Cantonese'
        }
        
        from_name = lang_names.get(from_lang, from_lang.upper())
        to_name = lang_names.get(to_lang, to_lang.upper())
        
        prompt = f"""Translate these interview questions from {from_name} to {to_name}.
Maintain the professional tone and exact meaning.
Output ONLY the translated questions, one per line, no numbering or bullets.

Questions to translate:
"""
        for q in questions:
            prompt += f"{q}\n"
        
        return prompt

# Singleton instance
_translator = None
_translator_lock = asyncio.Lock()

async def get_translator() -> QuestionTranslator:
    """Get or create singleton translator instance."""
    global _translator
    
    if _translator is None:
        async with _translator_lock:
            if _translator is None:
                _translator = QuestionTranslator()
    
    return _translator