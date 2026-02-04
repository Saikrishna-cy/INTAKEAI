"""
Semantic matching service for question detection.
Compares agent speech against actual interview questions to determine
when specific questions have been asked.
"""

import re
from typing import List, Dict, Optional, Tuple
from difflib import SequenceMatcher
import logging

logger = logging.getLogger("semantic-matcher")


class SemanticQuestionMatcher:
    """
    Matches agent speech against predefined questions using semantic similarity.
    Uses multiple strategies for robust detection.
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
        self.question_keywords = self._extract_keywords()
        
    def _extract_keywords(self) -> List[List[str]]:
        """Extract key phrases from each question for matching."""
        keywords = []
        for q in self.question_texts:
            # Extract important words/phrases
            key_phrases = []
            
            # Question 1: "initial thoughts on the flavor"
            if "initial thoughts" in q.lower():
                key_phrases.extend(["initial thoughts", "flavor", "hamburger 123"])
            
            # Question 2: "describe the taste in one word"
            if "one word" in q.lower():
                key_phrases.extend(["one word", "describe", "taste", "hamburger 123"])
            
            # Question 3: "which flavor component"
            if "flavor component" in q.lower():
                key_phrases.extend(["patty", "toppings", "sauce", "component", "enjoy most", 
                                   "enjoyable part", "most enjoyable", "favorite part", "stood out most"])
            
            # Question 4: "flavors you would suggest adding or removing"
            if "adding or removing" in q.lower():
                key_phrases.extend(["suggest", "adding", "removing", "flavors", "changes"])
            
            # Question 5: "compare to other hamburgers"
            if "compare" in q.lower() and "other hamburgers" in q.lower():
                key_phrases.extend(["compare", "other hamburgers", "tried", "comparison"])
            
            keywords.append(key_phrases)
        
        return keywords
    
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
        ]
        
        for pattern, extractor in explicit_patterns:
            match = re.search(pattern, agent_lower)
            if match:
                q_num = extractor(match)
                if 1 <= q_num <= len(self.questions):
                    logger.info(f"Found explicit question marker: Q{q_num}")
                    return q_num
        
        # Semantic matching for each question
        best_match = None
        best_score = 0.0
        
        for idx, (question_text, keywords) in enumerate(zip(self.question_texts, self.question_keywords), 1):
            score = self._calculate_similarity(agent_speech, question_text, keywords)
            
            if score > best_score:
                best_score = score
                best_match = idx
            
            logger.debug(f"Q{idx} similarity score: {score:.2f}")
        
        if best_score >= self.similarity_threshold:
            logger.info(f"Semantic match found: Q{best_match} (score: {best_score:.2f})")
            return best_match
        
        return None
    
    def _calculate_similarity(self, agent_speech: str, question: str, keywords: List[str]) -> float:
        """
        Calculate similarity between agent speech and a specific question.
        
        Uses a combination of:
        - Direct text similarity
        - Keyword matching
        - Phrase detection
        """
        agent_lower = agent_speech.lower()
        question_lower = question.lower()
        
        # Direct similarity using SequenceMatcher
        direct_similarity = SequenceMatcher(None, agent_lower, question_lower).ratio()
        
        # Keyword matching score
        keyword_matches = sum(1 for kw in keywords if kw.lower() in agent_lower)
        keyword_score = keyword_matches / len(keywords) if keywords else 0
        
        # Special cases for specific questions
        bonus_score = 0.0
        
        # Q1: Looking for "initial" and "thoughts" together
        if "initial" in agent_lower and ("thoughts" in agent_lower or "impressions" in agent_lower):
            if "flavor" in agent_lower or "taste" in agent_lower:
                bonus_score = 0.3
        
        # Q2: Strong indicator is "one word" or "single word"
        if ("one word" in agent_lower or "single word" in agent_lower):
            if "taste" in agent_lower or "flavor" in agent_lower or "describe" in agent_lower or "sum" in agent_lower:
                bonus_score = 0.5
        
        # Q3: Looking for the choice between components
        if ("patty" in agent_lower or "toppings" in agent_lower or "sauce" in agent_lower):
            if ("which" in agent_lower or "enjoy" in agent_lower or "component" in agent_lower or 
                "most" in agent_lower or "favorite" in agent_lower or "stood out" in agent_lower):
                bonus_score = 0.35
            # Extra bonus if all three components are mentioned
            if "patty" in agent_lower and "toppings" in agent_lower and "sauce" in agent_lower:
                bonus_score = 0.45
        
        # Q4: Looking for suggestions about adding/removing
        if ("add" in agent_lower or "remove" in agent_lower or "suggest" in agent_lower):
            if "flavor" in agent_lower or "change" in agent_lower:
                bonus_score = 0.3
        
        # Q5: Looking for comparison language
        if "compare" in agent_lower or "comparison" in agent_lower:
            if "other" in agent_lower and ("hamburger" in agent_lower or "burger" in agent_lower):
                bonus_score = 0.4
        
        # Weighted combination
        final_score = (direct_similarity * 0.3 + keyword_score * 0.4 + bonus_score * 0.3)
        
        return min(final_score, 1.0)  # Cap at 1.0
    
    def is_follow_up_question(self, agent_speech: str) -> bool:
        """
        Determine if the agent's speech is a follow-up question rather than a new main question.
        
        Follow-ups typically:
        - Ask for more details ("tell me more", "could you elaborate")
        - Ask about specific aspects ("what about...", "how did...")
        - Clarify previous answers ("when you say...", "you mentioned...")
        """
        follow_up_patterns = [
            r"tell me more",
            r"could you (elaborate|explain|describe)",
            r"what (about|specifically|exactly)",
            r"how (did|was|about)",
            r"when you (say|said|mentioned)",
            r"you (mentioned|said)",
            r"specifically",
            r"particular",
            r"more about",
            r"what (made|stood out)",
            r"interesting",
            r"thanks for sharing",
            r"great to hear",
            r"no worries",
            r"take your time",
        ]
        
        agent_lower = agent_speech.lower()
        
        for pattern in follow_up_patterns:
            if re.search(pattern, agent_lower):
                logger.debug(f"Detected follow-up question pattern: {pattern}")
                return True
        
        return False