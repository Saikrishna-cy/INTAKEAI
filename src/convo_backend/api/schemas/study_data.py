from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

VALID_CONDITION_TYPES = {
    "sentiment_below",
    "sentiment_above",
    "keyword_present",
    "keyword_absent",
    "answer_length_short",
    "answer_length_long",
    "custom",
}

THRESHOLD_REQUIRED = {
    "sentiment_below",
    "sentiment_above",
    "answer_length_short",
    "answer_length_long",
}

KEYWORDS_REQUIRED = {
    "keyword_present",
    "keyword_absent",
}


class BranchCondition(BaseModel):
    type: str
    threshold: Optional[float] = None
    keywords: Optional[List[str]] = None

    @field_validator("type")
    @classmethod
    def validate_type(cls, value: str) -> str:
        if value not in VALID_CONDITION_TYPES:
            raise ValueError(
                f"Invalid condition type '{value}'. Must be one of: {sorted(VALID_CONDITION_TYPES)}"
            )
        return value

    @model_validator(mode="after")
    def validate_condition_fields(self) -> "BranchCondition":
        if self.type in THRESHOLD_REQUIRED and self.threshold is None:
            raise ValueError(f"Condition type '{self.type}' requires a 'threshold' value.")

        if self.type in KEYWORDS_REQUIRED and not self.keywords:
            raise ValueError(
                f"Condition type '{self.type}' requires a non-empty 'keywords' list."
            )

        return self


class AddQuestion(BaseModel):
    question: str = Field(..., min_length=1)

    @field_validator("question")
    @classmethod
    def question_not_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("'question' must be a non-empty string.")
        return stripped


class BranchRule(BaseModel):
    rule_id: str
    conditions: List[BranchCondition]
    condition_logic: Optional[str] = "AND"
    skip_questions: Optional[List[int]] = None
    add_questions: Optional[List[AddQuestion]] = None
    goto_question: Optional[int] = None
    priority: Optional[int] = 0

    @field_validator("conditions")
    @classmethod
    def conditions_not_empty(cls, value: List[BranchCondition]) -> List[BranchCondition]:
        if not value:
            raise ValueError("'conditions' must be a non-empty list.")
        return value

    @model_validator(mode="after")
    def validate_has_action(self) -> "BranchRule":
        has_skip = bool(self.skip_questions)
        has_add = bool(self.add_questions)
        has_goto = self.goto_question is not None

        if not (has_skip or has_add or has_goto):
            raise ValueError(
                "Each rule must define at least one action: "
                "'skip_questions', 'add_questions', or 'goto_question'."
            )

        return self


class BranchingRulesRequest(BaseModel):
    branching_rules: List[BranchRule]