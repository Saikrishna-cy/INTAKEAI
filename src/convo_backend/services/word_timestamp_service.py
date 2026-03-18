from __future__ import annotations

import logging
import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("convo-word-timestamp-service")


class WordTimestampService:
    """
    Resolve word-level timestamps for a selected text span from transcript payloads.

    Supported transcript shapes
    ---------------------------
    1. Gladia-style:
       transcript["body"]["payload"]["transcription"]["utterances"][...]["words"]

    2. Flat utterance list:
       transcript["utterances"][...]["words"]

    3. Fallback:
       if no word arrays exist, this service returns a failure result rather than
       guessing at utterance level. Utterance-level fallback belongs in the
       higher-level ClipCreationService.

    Return shape
    ------------
    {
        "success": bool,
        "start_time": float | None,
        "end_time": float | None,
        "confidence": float,
        "match_strategy": str,
        "error": str | None,
    }
    """

    def extract_timestamps(self, selected_text: str, transcript: dict) -> Dict[str, Any]:
        """
        Extract the best word-level timestamps for selected_text from transcript.

        Matching priority
        -----------------
        1. exact contiguous word match
        2. normalized contiguous word match
        3. fuzzy contiguous phrase match
        """
        if not selected_text or not str(selected_text).strip():
            return self._failure("selected_text is required")

        if not isinstance(transcript, dict):
            return self._failure("transcript must be a dictionary")

        utterances = self._extract_utterances(transcript)
        if not utterances:
            return self._failure("No utterances found in transcript")

        word_entries = self._flatten_words(utterances)
        if not word_entries:
            return self._failure("No word-level timestamps found in transcript")

        selected_text = str(selected_text).strip()
        selected_tokens = self._tokenize(selected_text)
        if not selected_tokens:
            return self._failure("selected_text does not contain matchable tokens")

        # 1. Exact contiguous match
        exact = self._find_exact_contiguous_match(word_entries, selected_tokens)
        if exact:
            start_idx, end_idx = exact
            return self._success(
                word_entries=word_entries,
                start_idx=start_idx,
                end_idx=end_idx,
                confidence=1.0,
                match_strategy="exact",
            )

        # 2. Normalized contiguous match
        normalized = self._find_normalized_contiguous_match(word_entries, selected_tokens)
        if normalized:
            start_idx, end_idx, confidence = normalized
            return self._success(
                word_entries=word_entries,
                start_idx=start_idx,
                end_idx=end_idx,
                confidence=confidence,
                match_strategy="normalized",
            )

        # 3. Fuzzy contiguous phrase match
        fuzzy = self._find_fuzzy_contiguous_match(word_entries, selected_tokens)
        if fuzzy:
            start_idx, end_idx, confidence = fuzzy
            return self._success(
                word_entries=word_entries,
                start_idx=start_idx,
                end_idx=end_idx,
                confidence=confidence,
                match_strategy="fuzzy",
            )

        return self._failure("No word-level match found")

    def _extract_utterances(self, transcript: dict) -> List[dict]:
        """
        Extract utterances from supported transcript shapes.
        """
        utterances = transcript.get("utterances")
        if isinstance(utterances, list):
            return [u for u in utterances if isinstance(u, dict)]

        body = transcript.get("body")
        if isinstance(body, dict):
            payload = body.get("payload")
            if isinstance(payload, dict):
                transcription = payload.get("transcription")
                if isinstance(transcription, dict):
                    utterances = transcription.get("utterances")
                    if isinstance(utterances, list):
                        return [u for u in utterances if isinstance(u, dict)]

        return []

    def _flatten_words(self, utterances: List[dict]) -> List[dict]:
        """
        Flatten utterance word arrays into one ordered list with timestamps.

        Output shape per word
        ---------------------
        {
            "word": str,
            "normalized": str,
            "start": float | None,
            "end": float | None,
            "utterance_index": int,
            "word_index": int,
        }
        """
        flattened: List[dict] = []

        for utterance_index, utterance in enumerate(utterances):
            words = utterance.get("words")
            if not isinstance(words, list):
                continue

            for word_index, word_obj in enumerate(words):
                if not isinstance(word_obj, dict):
                    continue

                raw_word = str(word_obj.get("word") or "").strip()
                if not raw_word:
                    continue

                flattened.append(
                    {
                        "word": raw_word,
                        "normalized": self._normalize_token(raw_word),
                        "start": self._safe_float(word_obj.get("start")),
                        "end": self._safe_float(word_obj.get("end")),
                        "utterance_index": utterance_index,
                        "word_index": word_index,
                    }
                )

        return flattened

    def _find_exact_contiguous_match(
        self,
        word_entries: List[dict],
        selected_tokens: List[str],
    ) -> Optional[Tuple[int, int]]:
        """
        Match exact normalized tokens contiguously.
        """
        target = [self._normalize_token(token) for token in selected_tokens]
        target = [token for token in target if token]

        if not target:
            return None

        words = [entry["normalized"] for entry in word_entries]

        window = len(target)
        for start_idx in range(0, len(words) - window + 1):
            candidate = words[start_idx : start_idx + window]
            if candidate == target:
                return start_idx, start_idx + window - 1

        return None

    def _find_normalized_contiguous_match(
        self,
        word_entries: List[dict],
        selected_tokens: List[str],
    ) -> Optional[Tuple[int, int, float]]:
        """
        Match after dropping empty tokens and allowing minor punctuation/casing normalization.
        """
        target = [self._normalize_token(token) for token in selected_tokens]
        target = [token for token in target if token]
        if not target:
            return None

        words = [entry["normalized"] for entry in word_entries]
        window = len(target)

        best: Optional[Tuple[int, int, float]] = None

        for start_idx in range(0, len(words) - window + 1):
            candidate = words[start_idx : start_idx + window]
            score = self._sequence_similarity(" ".join(target), " ".join(candidate))
            if score >= 0.94:
                end_idx = start_idx + window - 1
                if best is None or score > best[2]:
                    best = (start_idx, end_idx, score)

        return best

    def _find_fuzzy_contiguous_match(
        self,
        word_entries: List[dict],
        selected_tokens: List[str],
    ) -> Optional[Tuple[int, int, float]]:
        """
        Fuzzy phrase match over contiguous windows near the expected selection length.
        """
        target = [self._normalize_token(token) for token in selected_tokens]
        target = [token for token in target if token]
        if not target:
            return None

        words = [entry["normalized"] for entry in word_entries]
        target_text = " ".join(target)
        target_len = len(target)

        best: Optional[Tuple[int, int, float]] = None

        min_window = max(1, target_len - 2)
        max_window = min(len(words), target_len + 2)

        for window in range(min_window, max_window + 1):
            for start_idx in range(0, len(words) - window + 1):
                candidate = words[start_idx : start_idx + window]
                candidate_text = " ".join(candidate)

                score = self._sequence_similarity(target_text, candidate_text)

                overlap_bonus = self._word_overlap_score(target, candidate)
                final_score = (score * 0.75) + (overlap_bonus * 0.25)

                if final_score >= 0.82:
                    end_idx = start_idx + window - 1
                    if best is None or final_score > best[2]:
                        best = (start_idx, end_idx, final_score)

        return best

    def _tokenize(self, text: str) -> List[str]:
        """
        Tokenize selected text into rough word units.
        """
        return re.findall(r"\b[\w'-]+\b", text.lower())

    def _normalize_token(self, token: str) -> str:
        """
        Normalize token for matching.
        """
        token = token.strip().lower()
        token = re.sub(r"[^\w'-]+", "", token)
        return token

    def _sequence_similarity(self, a: str, b: str) -> float:
        if not a or not b:
            return 0.0
        return SequenceMatcher(None, a, b).ratio()

    def _word_overlap_score(self, target_tokens: List[str], candidate_tokens: List[str]) -> float:
        target_set = set(target_tokens)
        candidate_set = set(candidate_tokens)
        if not target_set or not candidate_set:
            return 0.0
        intersection = len(target_set & candidate_set)
        union = len(target_set | candidate_set)
        return intersection / union if union > 0 else 0.0

    def _success(
        self,
        word_entries: List[dict],
        start_idx: int,
        end_idx: int,
        confidence: float,
        match_strategy: str,
    ) -> Dict[str, Any]:
        start_time = word_entries[start_idx].get("start")
        end_time = word_entries[end_idx].get("end")

        # Fallback if end timestamp is missing
        if end_time is None:
            end_time = word_entries[end_idx].get("start")

        return {
            "success": True,
            "start_time": start_time,
            "end_time": end_time,
            "confidence": round(float(confidence), 4),
            "match_strategy": match_strategy,
            "error": None,
        }

    def _failure(self, error: str) -> Dict[str, Any]:
        logger.debug(f"[WordTimestampService] {error}")
        return {
            "success": False,
            "start_time": None,
            "end_time": None,
            "confidence": 0.0,
            "match_strategy": "none",
            "error": error,
        }

    def _safe_float(self, value: Any) -> Optional[float]:
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None