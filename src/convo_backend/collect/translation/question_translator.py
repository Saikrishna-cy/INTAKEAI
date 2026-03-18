"""
Question translation module for cross-language matching.

Purpose
-------
Translate study questions into the participant language while keeping:
- provider choice configurable
- model choice centralized
- translation behavior cached
- degraded operation safe

Why this file changed
---------------------
This module previously instantiated AsyncOpenAI directly and hardcoded the
translation model inside the feature module.

That tightly coupled translation to OpenAI and made future provider swaps
harder.

This version:
- uses the shared provider registry
- resolves model settings from centralized config
- supports cached-only mode
- safely falls back to original questions on failure
"""

from __future__ import annotations

import asyncio
import logging
from typing import Dict, List

from convo_backend.llm.model_config import (
    get_translation_model,
    get_translation_temperature,
    is_translation_cached_only_mode,
)
from convo_backend.llm.provider_registry import get_translation_text_provider

logger = logging.getLogger("question-translator")


class QuestionTranslator:
    """
    Translate interview questions from one language to another.

    Notes
    -----
    - Uses shared provider registry instead of constructing a vendor SDK client here.
    - Keeps an in-memory cache to avoid repeated requests for the same question set.
    - Supports cached-only mode for strict no-provider operation.
    """

    def __init__(self):
        self._provider = None
        self._cache: Dict[str, List[Dict]] = {}
        self._model = get_translation_model()
        self._temperature = get_translation_temperature()
        self._cached_only = is_translation_cached_only_mode()

        if self._cached_only:
            logger.info("[QuestionTranslator] Cached-only mode enabled")
            return

        try:
            self._provider = get_translation_text_provider()
            logger.info(
                f"[QuestionTranslator] Initialized with provider="
                f"{getattr(self._provider, 'provider_name', 'unknown')}, "
                f"model={self._model}"
            )
        except Exception as exc:
            logger.warning(
                f"[QuestionTranslator] Provider initialization failed; "
                f"translations will fall back to originals: {exc}"
            )
            self._provider = None

    async def translate_questions(
        self,
        questions: List[Dict],
        from_lang: str,
        to_lang: str,
    ) -> List[Dict]:
        """
        Translate questions from one language to another.

        Parameters
        ----------
        questions : list[dict]
            Question records. Each item is expected to contain a 'question' field.
        from_lang : str
            Source language code, e.g. 'en', 'fr'.
        to_lang : str
            Target language code.

        Returns
        -------
        list[dict]
            Translated question records.

        Behavior
        --------
        - If source and target languages are equal, returns original questions.
        - If cached translation exists, returns cached result.
        - If cached-only mode is enabled, returns original questions when cache misses.
        - If provider translation fails, returns original questions.
        """
        from_lang = self._normalize_language_code(from_lang)
        to_lang = self._normalize_language_code(to_lang)

        if from_lang == to_lang:
            logger.info(f"[QuestionTranslator] No translation needed: {from_lang} == {to_lang}")
            return questions

        cache_key = self._build_cache_key(questions, from_lang, to_lang)

        if cache_key in self._cache:
            logger.info(f"[QuestionTranslator] Using cached translation for {from_lang} -> {to_lang}")
            return self._cache[cache_key]

        if self._cached_only:
            logger.info(
                f"[QuestionTranslator] Cached-only mode active and cache miss for "
                f"{from_lang} -> {to_lang}; returning originals"
            )
            return questions

        if self._provider is None:
            logger.warning(
                f"[QuestionTranslator] No translation provider available for "
                f"{from_lang} -> {to_lang}; returning originals"
            )
            return questions

        logger.info(
            f"[QuestionTranslator] Translating {len(questions)} questions "
            f"from {from_lang} to {to_lang}"
        )

        question_texts = [str(q.get("question", "") or "").strip() for q in questions]
        prompt = self._create_translation_prompt(question_texts, from_lang, to_lang)

        try:
            import time
            start_time = time.time()

            translated_text = await self._provider.generate_text(
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a professional translator for qualitative research studies. "
                            "Translate each interview question accurately while preserving intent, tone, "
                            "and specificity. Return ONLY the translated questions, one per line, in the "
                            "same order as the input. Do not number them. Do not add commentary."
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt,
                    },
                ],
                model=self._model,
                max_tokens=1000,
                temperature=self._temperature,
            )

            translation_time = time.time() - start_time
            logger.info(
                f"[QuestionTranslator] Translation completed in {translation_time:.2f}s"
            )

            translated_questions = self._merge_translations(
                questions=questions,
                translated_text=translated_text,
                from_lang=from_lang,
                to_lang=to_lang,
            )

            self._cache[cache_key] = translated_questions
            logger.info(
                f"[QuestionTranslator] Successfully translated "
                f"{len(translated_questions)} questions"
            )
            return translated_questions

        except Exception as exc:
            logger.error(f"[QuestionTranslator] Translation failed: {exc}")
            return questions

    def _merge_translations(
        self,
        questions: List[Dict],
        translated_text: str,
        from_lang: str,
        to_lang: str,
    ) -> List[Dict]:
        """
        Merge translated lines back into question records.

        Fallback behavior
        -----------------
        If fewer translations than expected are returned, the remaining questions
        keep their original text.
        """
        translated_lines = [
            line.strip()
            for line in (translated_text or "").splitlines()
            if line.strip()
        ]

        translated_questions: List[Dict] = []

        for index, question in enumerate(questions):
            translated_question = question.copy()
            original_text = str(question.get("question", "") or "").strip()

            if index < len(translated_lines):
                translated_value = translated_lines[index]
                logger.info(
                    f"[QuestionTranslator] Q{index + 1}: "
                    f"'{original_text}' -> '{translated_value}'"
                )
                translated_question["question"] = translated_value
                translated_question["original_question"] = original_text
                translated_question["translated_from"] = from_lang
                translated_question["translated_to"] = to_lang
            else:
                logger.warning(
                    f"[QuestionTranslator] Missing translation for question {index + 1}; "
                    f"using original text"
                )

            translated_questions.append(translated_question)

        return translated_questions

    def _build_cache_key(
        self,
        questions: List[Dict],
        from_lang: str,
        to_lang: str,
    ) -> str:
        """
        Build a stable cache key for a translation request.
        """
        question_key = "_".join(
            str(question.get("id", index))
            for index, question in enumerate(questions)
        )
        return f"{from_lang}_{to_lang}_{question_key}"

    def _normalize_language_code(self, language_code: str) -> str:
        """
        Normalize language codes while preserving Cantonese variants.
        """
        normalized = (language_code or "en").strip().lower()

        if normalized in {"yue", "zh-hk"}:
            return normalized

        return normalized[:2]

    def _create_translation_prompt(
        self,
        questions: List[str],
        from_lang: str,
        to_lang: str,
    ) -> str:
        """
        Create a translation prompt for the provider.

        The prompt is intentionally plain and deterministic because the system
        message already constrains output format.
        """
        lang_names = {
            "en": "English",
            "fr": "French",
            "de": "German",
            "es": "Spanish",
            "it": "Italian",
            "pt": "Portuguese",
            "nl": "Dutch",
            "pl": "Polish",
            "ru": "Russian",
            "ja": "Japanese",
            "ko": "Korean",
            "zh": "Chinese",
            "ar": "Arabic",
            "hi": "Hindi",
            "sv": "Swedish",
            "no": "Norwegian",
            "da": "Danish",
            "fi": "Finnish",
            "yue": "Cantonese",
            "zh-hk": "Cantonese",
        }

        from_name = lang_names.get(from_lang, from_lang.upper())
        to_name = lang_names.get(to_lang, to_lang.upper())

        lines = [
            f"Translate these interview questions from {from_name} to {to_name}.",
            "Maintain the professional tone and exact meaning.",
            "Output ONLY the translated questions, one per line, no numbering or bullets.",
            "",
            "Questions to translate:",
        ]
        lines.extend(questions)

        return "\n".join(lines)


# Singleton instance
_translator: QuestionTranslator | None = None
_translator_lock = asyncio.Lock()


async def get_translator() -> QuestionTranslator:
    """
    Get or create the singleton translator instance.
    """
    global _translator

    if _translator is None:
        async with _translator_lock:
            if _translator is None:
                _translator = QuestionTranslator()

    return _translator