"""
Generic semantic matching service for question detection.
Works with any set of interview questions by extracting keywords dynamically.
"""

import re
from typing import List, Dict, Optional, Set
from difflib import SequenceMatcher
import logging

logger = logging.getLogger("semantic-matcher")


class GenericSemanticQuestionMatcher:
    """
    Matches agent speech against predefined questions using semantic similarity.
    Dynamically extracts keywords from questions without hardcoding.
    """
    
    def __init__(self, questions: List[Dict], similarity_threshold: float = 0.45):
        """
        Initialize the matcher with questions from database.
        
        Args:
            questions: List of question dicts from database
            similarity_threshold: Minimum similarity score to consider a match
        """
        self.questions = questions
        self.similarity_threshold = similarity_threshold
        self.question_texts = [q.get('question', '') for q in questions]
        self.question_keywords = self._extract_keywords_dynamically()
        self.question_patterns = self._extract_patterns()
        
    def _extract_keywords_dynamically(self) -> List[Set[str]]:
        """Dynamically extract key words from each question."""
        keywords = []
        
        # Common stop words to ignore
        stop_words = {
            'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for',
            'of', 'with', 'by', 'from', 'up', 'about', 'into', 'through', 'during',
            'is', 'are', 'was', 'were', 'be', 'been', 'being', 'have', 'has', 'had',
            'do', 'does', 'did', 'will', 'would', 'could', 'should', 'may', 'might',
            'must', 'can', 'your', 'you', 'what', 'how', 'which', 'when', 'where', 'who'
        }
        
        for question in self.question_texts:
            question_lower = question.lower()
            
            # Extract meaningful words (3+ chars, not stop words)
            words = re.findall(r'\b[a-z]+\b', question_lower)
            meaningful_words = {
                word for word in words 
                if len(word) >= 3 and word not in stop_words
            }
            
            # Also extract important n-grams (2-3 word phrases)
            bigrams = []
            trigrams = []
            word_list = question_lower.split()
            
            for i in range(len(word_list) - 1):
                bigram = f"{word_list[i]} {word_list[i+1]}"
                # Keep bigrams with at least one meaningful word
                if any(w in meaningful_words for w in bigram.split()):
                    bigrams.append(bigram)
            
            for i in range(len(word_list) - 2):
                trigram = f"{word_list[i]} {word_list[i+1]} {word_list[i+2]}"
                # Keep trigrams with at least two meaningful words
                if sum(1 for w in trigram.split() if w in meaningful_words) >= 2:
                    trigrams.append(trigram)
            
            # Combine all keywords
            all_keywords = meaningful_words | set(bigrams) | set(trigrams)
            keywords.append(all_keywords)
            
        return keywords
    
    def _extract_patterns(self) -> List[Dict[str, any]]:
        """Extract structural patterns from questions for better matching."""
        patterns = []
        
        for question in self.question_texts:
            question_lower = question.lower()
            pattern_info = {
                'has_one_word': 'one word' in question_lower or 'single word' in question_lower,
                'has_comparison': 'compare' in question_lower or 'comparison' in question_lower or 'versus' in question_lower,
                'has_choice': bool(re.search(r'\b(or|which|choose|prefer)\b', question_lower)),
                'has_suggestion': bool(re.search(r'\b(suggest|recommend|improve|add|remove|change)\b', question_lower)),
                'has_initial': bool(re.search(r'\b(initial|first|immediate|begin)\b', question_lower)),
                'has_specific': bool(re.search(r'\b(specific|particular|certain|exact)\b', question_lower)),
                'has_describe': bool(re.search(r'\b(describe|explain|tell|share)\b', question_lower)),
                'has_most': bool(re.search(r'\b(most|best|favorite|prefer|enjoy)\b', question_lower)),
                'question_length': len(question_lower.split()),
            }
            patterns.append(pattern_info)
        
        return patterns
    
    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """
        Determine which question (if any) the agent is asking.
        
        Args:
            agent_speech: The agent's spoken text
            
        Returns:
            Question number (1-indexed) if found, None otherwise
        """
        agent_lower = agent_speech.lower()
        
        # Check for explicit question markers first
        explicit_patterns = [
            (r"question (?:number )?(\d+)", lambda m: int(m.group(1))),
            (r"(\d+)(?:st|nd|rd|th) question", lambda m: int(m.group(1))),
            (r"next question", lambda: -1),  # Special marker for sequential
        ]
        
        for pattern, extractor in explicit_patterns:
            match = re.search(pattern, agent_lower)
            if match:
                if callable(extractor):
                    q_num = extractor() if pattern == r"next question" else extractor(match)
                    if q_num == -1:
                        # Handle "next question" - would need state tracking
                        continue
                    if 1 <= q_num <= len(self.questions):
                        logger.info(f"Found explicit question marker: Q{q_num}")
                        return q_num
        
        # Semantic matching for each question
        best_match = None
        best_score = 0.0
        
        for idx, (question_text, keywords, pattern) in enumerate(
            zip(self.question_texts, self.question_keywords, self.question_patterns), 1
        ):
            score = self._calculate_similarity(agent_speech, question_text, keywords, pattern)
            
            if score > best_score:
                best_score = score
                best_match = idx
            
            logger.debug(f"Q{idx} similarity score: {score:.2f}")
        
        if best_score >= self.similarity_threshold:
            logger.info(f"Semantic match found: Q{best_match} (score: {best_score:.2f})")
            return best_match
        
        return None
    
    def _calculate_similarity(self, agent_speech: str, question: str, 
                            keywords: Set[str], pattern: Dict) -> float:
        """
        Calculate similarity between agent speech and a specific question.
        
        Uses a combination of:
        - Direct text similarity
        - Keyword matching
        - Pattern matching
        """
        agent_lower = agent_speech.lower()
        question_lower = question.lower()
        
        # Direct similarity using SequenceMatcher
        direct_similarity = SequenceMatcher(None, agent_lower, question_lower).ratio()
        
        # Keyword matching score - check both exact and fuzzy matches
        keyword_score = 0.0
        if keywords:
            exact_matches = sum(1 for kw in keywords if kw in agent_lower)
            # Fuzzy matches - words that are very similar
            fuzzy_matches = 0
            agent_words = set(agent_lower.split())
            for kw in keywords:
                if ' ' not in kw:  # Single word keyword
                    for agent_word in agent_words:
                        if SequenceMatcher(None, kw, agent_word).ratio() > 0.85:
                            fuzzy_matches += 0.7  # Partial credit for fuzzy match
                            break
            
            total_matches = exact_matches + fuzzy_matches
            keyword_score = min(total_matches / max(len(keywords), 3), 1.0)  # Normalize
        
        # Pattern matching bonus
        pattern_bonus = 0.0
        pattern_matches = 0
        pattern_checks = 0
        
        # Check structural patterns
        if pattern['has_one_word']:
            pattern_checks += 1
            if 'one word' in agent_lower or 'single word' in agent_lower:
                pattern_matches += 1
                pattern_bonus += 0.3
        
        if pattern['has_comparison']:
            pattern_checks += 1
            if re.search(r'\b(compare|comparison|versus|vs|differ|similar)\b', agent_lower):
                pattern_matches += 1
                pattern_bonus += 0.2
        
        if pattern['has_choice']:
            pattern_checks += 1
            # Check if agent is presenting options
            if re.search(r'\b(or|which|choose|prefer)\b', agent_lower):
                pattern_matches += 1
                pattern_bonus += 0.15
        
        if pattern['has_suggestion']:
            pattern_checks += 1
            if re.search(r'\b(suggest|recommend|improve|add|remove|change|modify)\b', agent_lower):
                pattern_matches += 1
                pattern_bonus += 0.2
        
        if pattern['has_initial']:
            pattern_checks += 1
            if re.search(r'\b(initial|first|immediate|begin|start)\b', agent_lower):
                pattern_matches += 1
                pattern_bonus += 0.15
        
        if pattern['has_most']:
            pattern_checks += 1
            if re.search(r'\b(most|best|favorite|prefer|enjoy|like)\b', agent_lower):
                pattern_matches += 1
                pattern_bonus += 0.15
        
        # Normalize pattern bonus
        if pattern_checks > 0:
            pattern_bonus = pattern_bonus * (pattern_matches / pattern_checks)
        
        # Length similarity bonus (questions of similar length)
        agent_length = len(agent_lower.split())
        question_length = pattern['question_length']
        length_ratio = min(agent_length, question_length) / max(agent_length, question_length)
        length_bonus = length_ratio * 0.1 if length_ratio > 0.7 else 0
        
        # Weighted combination
        final_score = (
            direct_similarity * 0.25 +  # Direct text match
            keyword_score * 0.45 +       # Keyword presence
            pattern_bonus * 0.25 +       # Pattern matching
            length_bonus * 0.05          # Length similarity
        )
        
        return min(final_score, 1.0)  # Cap at 1.0
    
    def is_follow_up_question(self, agent_speech: str) -> bool:
        """
        Determine if the agent's speech is a follow-up question rather than a new main question.
        
        Follow-ups typically:
        - Ask for more details
        - Reference previous answers
        - Clarify or elaborate
        """
        follow_up_patterns = [
            # Elaboration requests
            r"tell me more",
            r"could you (elaborate|explain|describe|expand)",
            r"can you (elaborate|explain|describe|expand)",
            r"more (details|about|on that)",
            
            # Specificity requests
            r"what (about|specifically|exactly)",
            r"(specifically|particular|certain)",
            r"for example",
            r"such as",
            
            # Clarification
            r"what do you mean",
            r"when you (say|said|mentioned)",
            r"you (mentioned|said|stated)",
            r"(clarify|clear up)",
            
            # Follow-up indicators
            r"(interesting|fascinating|cool)",
            r"(oh|ah|hmm|okay|alright|right)",
            r"i see",
            r"that's (great|good|nice|interesting)",
            
            # Acknowledgments
            r"thanks for (sharing|that|explaining)",
            r"thank you for",
            r"(great|good) to (hear|know)",
            r"appreciate (that|you)",
            
            # Continuation
            r"(anything|something) else",
            r"what else",
            r"(and|but) what about",
            r"how about",
            
            # Comfort phrases
            r"no (worries|problem|rush)",
            r"take your time",
            r"whenever you're ready",
        ]
        
        agent_lower = agent_speech.lower()
        
        # Quick check for very short responses (likely follow-ups)
        if len(agent_lower.split()) <= 5:
            short_follow_ups = ['i see', 'oh', 'okay', 'alright', 'interesting', 'cool', 'great']
            if any(phrase in agent_lower for phrase in short_follow_ups):
                logger.debug(f"Detected short follow-up response")
                return True
        
        for pattern in follow_up_patterns:
            if re.search(pattern, agent_lower):
                logger.debug(f"Detected follow-up question pattern: {pattern}")
                return True
        
        # Check if it's too short to be a main question
        if len(agent_lower.split()) < 8 and '?' in agent_lower:
            # Short questions are often follow-ups
            if not any(kw in agent_lower for kw in ['initial', 'first', 'one word', 'compare', 'suggest']):
                logger.debug("Detected short follow-up question")
                return True
        
        return False