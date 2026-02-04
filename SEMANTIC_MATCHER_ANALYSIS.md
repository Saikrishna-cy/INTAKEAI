# Semantic Matcher Analysis & Recommendations

## Summary
The current semantic matcher implementation has **critical issues** with generalizability. It is hardcoded specifically for hamburger study questions and will NOT work for other types of studies.

## Critical Findings

### 1. **Current Implementation is Hardcoded** ⚠️
The file `src/semantic_matcher.py` contains hardcoded keywords and patterns specific to hamburgers:
- Lines 41-61: Explicitly checks for "hamburger 123", "patty", "toppings", "sauce"
- Lines 133-161: Bonus scoring based on hamburger-specific terms
- Will completely fail for any non-food studies (app testing, product feedback, etc.)

### 2. **Generic Implementation Performance**
Created `src/generic_semantic_matcher.py` that dynamically extracts keywords:
- **Overall accuracy: 63.9%** across different study types
- Hamburger Study: 58.3% (worse than hardcoded version)
- Coffee Study: 66.7%
- App Usability Study: 66.7%

### 3. **Key Issues Identified**

#### A. Paraphrased Questions
The matcher struggles when agents paraphrase questions:
- Original: "What are your initial thoughts on the flavor?"
- Paraphrase: "What's your first impression of how it tastes?"
- Result: Not detected as same question

#### B. Threshold Sensitivity
- Current threshold: 0.45
- Too high: Misses valid questions
- Too low: False positives on follow-ups

#### C. Keyword Extraction Limitations
Dynamic keyword extraction misses domain-specific important terms that would be obvious to humans.

## Recommendations

### Immediate Fix (Required)
Replace the hardcoded `semantic_matcher.py` with the generic version to support different studies:

```python
# In agent.py, change:
from src.semantic_matcher import SemanticQuestionMatcher
# To:
from src.generic_semantic_matcher import GenericSemanticQuestionMatcher as SemanticQuestionMatcher
```

### Short-term Improvements
1. **Lower threshold to 0.40** for better detection
2. **Add study-specific configuration** for special keywords
3. **Implement caching** of successful matches to learn patterns

### Long-term Solution
Consider using a proper NLP model:
1. **Sentence embeddings** (e.g., Sentence-BERT) for better semantic similarity
2. **Few-shot learning** with examples from each study type
3. **Train a small classifier** on question detection

## Impact Assessment

### Current Risk Level: **HIGH** 🔴
- The system will fail for any non-hamburger studies
- Question tracking will be completely broken for other products
- Frontend will show incorrect progress

### With Generic Matcher: **MEDIUM** 🟡
- ~64% accuracy means 1-2 questions might be missed per interview
- Follow-up detection works well (preventing over-counting)
- System remains functional but not perfect

### With Proposed Improvements: **LOW** 🟢
- Expected 85-90% accuracy with embedding-based approach
- Robust across different study types
- Self-improving with usage patterns

## Testing Recommendations

Before deploying to production:
1. Test with at least 3 different study types
2. Verify all 5 questions are tracked in each study
3. Monitor logs for missed detections
4. Implement fallback to explicit question markers ("Question 1", "Next question")

## Code Changes Needed

### 1. Update agent.py
```python
# Replace hardcoded matcher with generic version
from src.generic_semantic_matcher import GenericSemanticQuestionMatcher
matcher = GenericSemanticQuestionMatcher(questions, similarity_threshold=0.40)
```

### 2. Add configuration support
```python
# In supabase.py or config, add study-specific keywords
study_config = {
    "hamburger": ["patty", "sauce", "toppings", "burger"],
    "coffee": ["aroma", "strength", "roast", "brew"],
    "app": ["feature", "interface", "navigation", "usability"]
}
```

### 3. Implement logging for missed questions
```python
# Add to agent.py
if not detected_question and not is_follow_up:
    # Log potential missed questions for analysis
    logger.warning(f"Potential missed question: {agent_text[:100]}")
    # Send telemetry for monitoring
```

## Conclusion

The current implementation works ONLY for hamburger studies. **This must be fixed before using the system with any other type of study.** The generic matcher provides a working solution with acceptable accuracy (64%) that can be improved over time.

**Priority: CRITICAL** - Fix before next deployment or the system will fail for non-hamburger studies.