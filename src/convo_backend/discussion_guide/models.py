"""
discussion_guide.models
=======================

Pure domain models for the Discussion Guide module.

Design Principles:
- No database logic
- No FastAPI dependencies
- No Pydantic
- No infrastructure coupling
- Deterministic and testable
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional
import uuid
from datetime import datetime


# ============================================================
# Workflow State
# ============================================================

class WorkflowState(str, Enum):
    """
    Represents the lifecycle state of a Discussion Guide.

    DRAFT      → Editable by authors
    IN_REVIEW  → Awaiting reviewer approval
    APPROVED   → Locked version approved
    APPLIED    → Bound to a Study and used at runtime
    """

    DRAFT = "DRAFT"
    IN_REVIEW = "IN_REVIEW"
    APPROVED = "APPROVED"
    APPLIED = "APPLIED"


# ============================================================
# Workflow Transition Record
# ============================================================

@dataclass(frozen=True)
class WorkflowTransitionRecord:
    """
    Immutable record of a workflow state transition.
    """

    from_state: WorkflowState
    to_state: WorkflowState
    timestamp: datetime = field(default_factory=datetime.utcnow)


# ============================================================
# Guide Line Types
# ============================================================

class LineType(str, Enum):
    """
    Represents a reviewable rendered line inside a discussion guide.
    """

    SECTION_TITLE = "SECTION_TITLE"
    GOAL = "GOAL"
    CONTEXT = "CONTEXT"
    QUESTION = "QUESTION"
    FOLLOW_UP = "FOLLOW_UP"
    NOTE = "NOTE"


# ============================================================
# Review Status
# ============================================================

class ReviewStatus(str, Enum):
    """
    Represents the status of an invitation / reviewer session flow.
    """

    INVITED = "INVITED"
    IN_PROGRESS = "IN_PROGRESS"
    SUBMITTED = "SUBMITTED"
    REVOKED = "REVOKED"


# ============================================================
# Guide Line
# ============================================================

@dataclass
class GuideLine:
    """
    Represents one rendered, commentable line in the guide.

    guide_version_number scopes the line to the exact guide version
    from which it was generated. This is critical for avoiding stale
    comments after the guide changes and lines are regenerated.

    Backward compatibility note:
    - defaulting to 1 avoids breaking older internal helpers/tests/callers
      that still construct GuideLine without explicitly passing a version.
    - service/repository should still set the real version explicitly.
    """

    guide_id: str
    line_number: int
    text: str
    line_type: LineType
    anchor_key: str
    guide_version_number: int = 1
    section_id: Optional[str] = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.guide_id or not self.guide_id.strip():
            raise ValueError("GuideLine guide_id cannot be empty")

        if self.guide_version_number <= 0:
            raise ValueError("GuideLine guide_version_number must be positive")

        if self.line_number <= 0:
            raise ValueError("GuideLine line_number must be positive")

        if not self.text or not self.text.strip():
            raise ValueError("GuideLine text cannot be empty")

        if not self.anchor_key or not self.anchor_key.strip():
            raise ValueError("GuideLine anchor_key cannot be empty")

        self.guide_id = self.guide_id.strip()
        self.text = self.text.strip()
        self.anchor_key = self.anchor_key.strip()

        if self.section_id:
            self.section_id = self.section_id.strip()


# ============================================================
# Review Invitation
# ============================================================

@dataclass
class ReviewInvitation:
    """
    Represents an invitation sent by the creator to an external reviewer.

    guide_version_number binds the invite to the exact version under review.
    Re-inviting after guide changes should generally create a new invitation
    or at least a new review cycle scoped to a new version.

    Backward compatibility note:
    - defaulting to 1 avoids immediate breakage for older internal call sites.
    """

    guide_id: str
    email: str
    invited_by: str
    token_hash: str
    guide_version_number: int = 1
    status: ReviewStatus = ReviewStatus.INVITED
    expires_at: Optional[datetime] = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.guide_id or not self.guide_id.strip():
            raise ValueError("ReviewInvitation guide_id cannot be empty")

        if self.guide_version_number <= 0:
            raise ValueError("ReviewInvitation guide_version_number must be positive")

        if not self.email or not self.email.strip():
            raise ValueError("ReviewInvitation email cannot be empty")

        if not self.invited_by or not self.invited_by.strip():
            raise ValueError("ReviewInvitation invited_by cannot be empty")

        if not self.token_hash or not self.token_hash.strip():
            raise ValueError("ReviewInvitation token_hash cannot be empty")

        self.guide_id = self.guide_id.strip()
        self.email = self.email.strip().lower()
        self.invited_by = self.invited_by.strip()
        self.token_hash = self.token_hash.strip()


# ============================================================
# External Reviewer
# ============================================================

@dataclass
class ExternalReviewer:
    """
    Represents an external reviewer identity captured when accessing
    the external review page.

    guide_version_number ensures the identity is tied to the same review
    cycle/version as the invitation and session.

    Backward compatibility note:
    - defaulting to 1 avoids immediate breakage for older internal call sites.
    """

    guide_id: str
    invitation_id: str
    name: str
    email: str
    accepted_terms_at: datetime
    guide_version_number: int = 1
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.guide_id or not self.guide_id.strip():
            raise ValueError("ExternalReviewer guide_id cannot be empty")

        if self.guide_version_number <= 0:
            raise ValueError("ExternalReviewer guide_version_number must be positive")

        if not self.invitation_id or not self.invitation_id.strip():
            raise ValueError("ExternalReviewer invitation_id cannot be empty")

        if not self.name or not self.name.strip():
            raise ValueError("ExternalReviewer name cannot be empty")

        if not self.email or not self.email.strip():
            raise ValueError("ExternalReviewer email cannot be empty")

        self.guide_id = self.guide_id.strip()
        self.invitation_id = self.invitation_id.strip()
        self.name = self.name.strip()
        self.email = self.email.strip().lower()


# ============================================================
# Review Session
# ============================================================

@dataclass
class ReviewSession:
    """
    Represents a reviewer's review session for one guide version.

    Backward compatibility note:
    - defaulting to 1 avoids immediate breakage for older internal call sites.
    """

    guide_id: str
    reviewer_id: str
    guide_version_number: int = 1
    status: ReviewStatus = ReviewStatus.IN_PROGRESS
    started_at: datetime = field(default_factory=datetime.utcnow)
    submitted_at: Optional[datetime] = None
    last_seen_at: Optional[datetime] = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.guide_id or not self.guide_id.strip():
            raise ValueError("ReviewSession guide_id cannot be empty")

        if self.guide_version_number <= 0:
            raise ValueError("ReviewSession guide_version_number must be positive")

        if not self.reviewer_id or not self.reviewer_id.strip():
            raise ValueError("ReviewSession reviewer_id cannot be empty")

        self.guide_id = self.guide_id.strip()
        self.reviewer_id = self.reviewer_id.strip()


# ============================================================
# Guide Line Comment
# ============================================================

@dataclass
class GuideLineComment:
    """
    Represents one reviewer comment attached to one exact guide line.

    guide_version_number must match:
    - the session version
    - the line version

    This prevents comments written for an older guide version from being
    mixed with lines from a newer regenerated guide.

    Backward compatibility note:
    - defaulting to 1 avoids immediate breakage for older internal call sites.
    """

    guide_id: str
    review_session_id: str
    line_id: str
    comment_text: str
    guide_version_number: int = 1
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.guide_id or not self.guide_id.strip():
            raise ValueError("GuideLineComment guide_id cannot be empty")

        if self.guide_version_number <= 0:
            raise ValueError("GuideLineComment guide_version_number must be positive")

        if not self.review_session_id or not self.review_session_id.strip():
            raise ValueError("GuideLineComment review_session_id cannot be empty")

        if not self.line_id or not self.line_id.strip():
            raise ValueError("GuideLineComment line_id cannot be empty")

        if not self.comment_text or not self.comment_text.strip():
            raise ValueError("GuideLineComment comment_text cannot be empty")

        self.guide_id = self.guide_id.strip()
        self.review_session_id = self.review_session_id.strip()
        self.line_id = self.line_id.strip()
        self.comment_text = self.comment_text.strip()


# ============================================================
# Guide Question
# ============================================================

@dataclass
class GuideQuestion:
    """
    Represents a single interview question.
    """

    text: str
    is_follow_up: bool = False
    estimated_seconds: int = 90
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.text or not self.text.strip():
            raise ValueError("GuideQuestion text cannot be empty")

        if self.estimated_seconds <= 0:
            raise ValueError("estimated_seconds must be positive")

        self.text = self.text.strip()

    def is_main_question(self) -> bool:
        return not self.is_follow_up


# ============================================================
# Section
# ============================================================

@dataclass
class Section:
    """
    Logical grouping of questions under a goal and context.
    """

    title: str
    goal: Optional[str] = None
    context: Optional[str] = None
    questions: List[GuideQuestion] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __post_init__(self):
        if not self.title or not self.title.strip():
            raise ValueError("Section title cannot be empty")

        self.title = self.title.strip()

        if self.goal:
            self.goal = self.goal.strip()

        if self.context:
            self.context = self.context.strip()

    def add_question(self, question: GuideQuestion) -> None:
        self.questions.append(question)

    def total_questions(self) -> int:
        return len(self.questions)

    def total_followups(self) -> int:
        return sum(1 for q in self.questions if q.is_follow_up)

    def total_main_questions(self) -> int:
        return sum(1 for q in self.questions if not q.is_follow_up)


# ============================================================
# Discussion Guide (Aggregate Root)
# ============================================================

@dataclass
class DiscussionGuide:
    """
    Aggregate root of the Discussion Guide domain.
    """

    title: str
    raw_markdown: Optional[str] = None
    workflow_state: WorkflowState = WorkflowState.DRAFT
    sections: List[Section] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    workflow_history: List[WorkflowTransitionRecord] = field(default_factory=list)

    def __post_init__(self):
        if not self.title or not self.title.strip():
            raise ValueError("DiscussionGuide title cannot be empty")

        self.title = self.title.strip()

    def add_section(self, section: Section) -> None:
        self.sections.append(section)

    def total_sections(self) -> int:
        return len(self.sections)

    def total_questions(self) -> int:
        return sum(section.total_questions() for section in self.sections)

    def total_followups(self) -> int:
        return sum(section.total_followups() for section in self.sections)

    def total_main_questions(self) -> int:
        return sum(section.total_main_questions() for section in self.sections)

    def is_empty(self) -> bool:
        return self.total_questions() == 0

    def transition_state(self, new_state: WorkflowState) -> None:
        if self.workflow_state == new_state:
            return

        transition = WorkflowTransitionRecord(
            from_state=self.workflow_state,
            to_state=new_state,
        )

        self.workflow_history.append(transition)
        self.workflow_state = new_state


# ============================================================
# Guide Analysis Result
# ============================================================

@dataclass
class GuideAnalysisResult:
    """
    Result produced by the structural analyzer.
    """

    total_questions: int
    total_followups: int
    warnings: List[str] = field(default_factory=list)

    def has_warnings(self) -> bool:
        return len(self.warnings) > 0


# ============================================================
# Review Analysis Result
# ============================================================

@dataclass
class ReviewAnalysisResult:
    """
    Creator-facing summary of review activity and review health.
    """

    total_reviewers: int
    submitted_reviews: int
    commented_lines: int
    most_commented_lines: List[str] = field(default_factory=list)
    lines_with_conflicting_feedback: List[str] = field(default_factory=list)


# ============================================================
# Duration Estimate
# ============================================================

@dataclass
class DurationEstimate:
    """
    Represents the estimated duration of the interview.
    """

    total_seconds: int
    warning_level: Optional[str] = None

    def total_minutes(self) -> float:
        return round(self.total_seconds / 60.0, 2)

    def is_over_soft_limit(self) -> bool:
        return self.warning_level == "WARNING"

    def is_over_hard_limit(self) -> bool:
        return self.warning_level == "OVER_LIMIT"


# ============================================================
# Interview Plan
# ============================================================

@dataclass
class InterviewPlan:
    """
    Flattened execution plan used during interview runtime.
    """

    goal: str
    context: str
    questions: List[GuideQuestion]

    def __post_init__(self):
        if not self.goal or not self.goal.strip():
            raise ValueError("InterviewPlan goal cannot be empty")

        if not self.context or not self.context.strip():
            raise ValueError("InterviewPlan context cannot be empty")

        if not self.questions:
            raise ValueError("InterviewPlan must contain at least one question")

        self.goal = self.goal.strip()
        self.context = self.context.strip()

    def total_questions(self) -> int:
        return len(self.questions)

    def total_estimated_seconds(self) -> int:
        return sum(q.estimated_seconds for q in self.questions)
