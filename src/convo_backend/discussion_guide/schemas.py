"""
discussion_guide.schemas
========================

Pydantic models for API layer.
"""

from typing import List, Optional, Dict
from pydantic import BaseModel

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
    GuideLine,
    GuideLineComment,
    GuideAnalysisResult,
    ReviewAnalysisResult,
    DurationEstimate,
    InterviewPlan,
    ReviewInvitation,
    ExternalReviewer,
    ReviewSession,
)


class GuideQuestionResponse(BaseModel):
    id: str
    text: str
    is_follow_up: bool
    estimated_seconds: int


class SectionResponse(BaseModel):
    id: str
    title: str
    goal: Optional[str]
    context: Optional[str]
    questions: List[GuideQuestionResponse]


class GuideLineResponse(BaseModel):
    id: str
    guide_id: str
    guide_version_number: int
    section_id: Optional[str]
    line_number: int
    text: str
    line_type: str
    anchor_key: str


class GuideLinesResponse(BaseModel):
    guide_id: str
    guide_version_number: Optional[int]
    lines: List[GuideLineResponse]


class GuideLineCommentResponse(BaseModel):
    id: str
    guide_id: str
    guide_version_number: int
    review_session_id: str
    line_id: str
    comment_text: str
    created_at: str
    updated_at: str


class ReviewSessionCommentsResponse(BaseModel):
    review_session_id: str
    comments: List[GuideLineCommentResponse]


class LineCommentsGroupResponse(BaseModel):
    line_id: str
    comments: List[GuideLineCommentResponse]


class ReviewerCommentsGroupResponse(BaseModel):
    review_session_id: str
    comments: List[GuideLineCommentResponse]


class CreatorCommentsSummaryResponse(BaseModel):
    guide_id: str
    guide_version_number: int
    comments: List[GuideLineCommentResponse]
    comments_by_line: List[LineCommentsGroupResponse]
    comments_by_reviewer: List[ReviewerCommentsGroupResponse]


class ReviewInvitationResponse(BaseModel):
    id: str
    guide_id: str
    guide_version_number: int
    email: str
    invited_by: str
    status: str
    expires_at: Optional[str]
    created_at: str
    review_token: Optional[str] = None


class ReviewInvitationListResponse(BaseModel):
    guide_id: str
    guide_version_number: Optional[int]
    invitations: List[ReviewInvitationResponse]


class ReviewerSummaryResponse(BaseModel):
    invitation_id: str
    name: Optional[str]
    email: str
    status: str
    comment_count: int
    review_session_id: Optional[str]


class LineCommentCountResponse(BaseModel):
    line_id: str
    line_number: int
    text: str
    line_type: str
    comment_count: int
    reviewer_names: List[str]


class ReviewAnalysisResponse(BaseModel):
    total_reviewers: int
    submitted_reviews: int
    commented_lines: int
    most_commented_lines: List[str]
    lines_with_conflicting_feedback: List[str]


class GuideReviewSummaryResponse(BaseModel):
    guide_id: str
    guide_version_number: int
    review_analysis: ReviewAnalysisResponse
    reviewers: List[ReviewerSummaryResponse]
    line_comment_counts: List[LineCommentCountResponse]
    comments_by_line: List[LineCommentsGroupResponse]
    comments_by_reviewer: List[ReviewerCommentsGroupResponse]


class ExternalReviewerResponse(BaseModel):
    id: str
    guide_id: str
    guide_version_number: int
    invitation_id: str
    name: str
    email: str
    accepted_terms_at: str


class ReviewSessionResponse(BaseModel):
    id: str
    guide_id: str
    guide_version_number: int
    reviewer_id: str
    status: str
    started_at: str
    submitted_at: Optional[str]
    last_seen_at: Optional[str]


class ReviewAccessResponse(BaseModel):
    invitation: ReviewInvitationResponse
    reviewer: ExternalReviewerResponse
    session: ReviewSessionResponse
    lines: List[GuideLineResponse]


class ReviewSessionStateResponse(BaseModel):
    session: ReviewSessionResponse
    lines: List[GuideLineResponse]
    comments: List[GuideLineCommentResponse]


class DiscussionGuideResponse(BaseModel):
    id: str
    title: str
    workflow_state: str
    sections: List[SectionResponse]


class DiscussionGuideDraftResponse(BaseModel):
    id: str
    title: str
    workflow_state: str
    sections: List[SectionResponse]
    lines: List[GuideLineResponse]


class GuideAnalysisResponse(BaseModel):
    total_questions: int
    total_followups: int
    warnings: List[str]


class DurationEstimateResponse(BaseModel):
    total_seconds: int
    warning_level: Optional[str]
    total_minutes: float


class InterviewPlanResponse(BaseModel):
    goal: str
    context: str
    total_questions: int
    total_estimated_seconds: int


class PreviewResponse(BaseModel):
    analysis: GuideAnalysisResponse
    duration: DurationEstimateResponse
    interview_plan: InterviewPlanResponse


def map_question(q: GuideQuestion) -> GuideQuestionResponse:
    return GuideQuestionResponse(
        id=q.id,
        text=q.text,
        is_follow_up=q.is_follow_up,
        estimated_seconds=q.estimated_seconds,
    )


def map_section(section: Section) -> SectionResponse:
    return SectionResponse(
        id=section.id,
        title=section.title,
        goal=section.goal,
        context=section.context,
        questions=[map_question(q) for q in section.questions],
    )


def map_line(line: GuideLine) -> GuideLineResponse:
    return GuideLineResponse(
        id=line.id,
        guide_id=line.guide_id,
        guide_version_number=line.guide_version_number,
        section_id=line.section_id,
        line_number=line.line_number,
        text=line.text,
        line_type=line.line_type.value,
        anchor_key=line.anchor_key,
    )


def map_guide_line_comment(
    comment: GuideLineComment,
) -> GuideLineCommentResponse:
    return GuideLineCommentResponse(
        id=comment.id,
        guide_id=comment.guide_id,
        guide_version_number=comment.guide_version_number,
        review_session_id=comment.review_session_id,
        line_id=comment.line_id,
        comment_text=comment.comment_text,
        created_at=comment.created_at.isoformat(),
        updated_at=comment.updated_at.isoformat(),
    )


def map_review_session_comments(
    review_session_id: str,
    comments: List[GuideLineComment],
) -> ReviewSessionCommentsResponse:
    return ReviewSessionCommentsResponse(
        review_session_id=review_session_id,
        comments=[map_guide_line_comment(comment) for comment in comments],
    )


def map_creator_comments_summary(
    summary: Dict,
) -> CreatorCommentsSummaryResponse:
    comments = summary["comments"]
    comments_by_line = summary["comments_by_line"]
    comments_by_reviewer = summary["comments_by_reviewer"]

    return CreatorCommentsSummaryResponse(
        guide_id=summary["guide_id"],
        guide_version_number=summary["guide_version_number"],
        comments=[map_guide_line_comment(comment) for comment in comments],
        comments_by_line=[
            LineCommentsGroupResponse(
                line_id=line_id,
                comments=[
                    map_guide_line_comment(comment)
                    for comment in grouped_comments
                ],
            )
            for line_id, grouped_comments in comments_by_line.items()
        ],
        comments_by_reviewer=[
            ReviewerCommentsGroupResponse(
                review_session_id=review_session_id,
                comments=[
                    map_guide_line_comment(comment)
                    for comment in grouped_comments
                ],
            )
            for review_session_id, grouped_comments in comments_by_reviewer.items()
        ],
    )


def map_review_invitation(
    invitation: ReviewInvitation,
    review_token: Optional[str] = None,
) -> ReviewInvitationResponse:
    return ReviewInvitationResponse(
        id=invitation.id,
        guide_id=invitation.guide_id,
        guide_version_number=invitation.guide_version_number,
        email=invitation.email,
        invited_by=invitation.invited_by,
        status=invitation.status.value,
        expires_at=invitation.expires_at.isoformat() if invitation.expires_at else None,
        created_at=invitation.created_at.isoformat(),
        review_token=review_token,
    )


def map_review_invitation_list(
    guide_id: str,
    guide_version_number: Optional[int],
    invitations: List[ReviewInvitation],
) -> ReviewInvitationListResponse:
    return ReviewInvitationListResponse(
        guide_id=guide_id,
        guide_version_number=guide_version_number,
        invitations=[map_review_invitation(invitation) for invitation in invitations],
    )


def map_external_reviewer(
    reviewer: ExternalReviewer,
) -> ExternalReviewerResponse:
    return ExternalReviewerResponse(
        id=reviewer.id,
        guide_id=reviewer.guide_id,
        guide_version_number=reviewer.guide_version_number,
        invitation_id=reviewer.invitation_id,
        name=reviewer.name,
        email=reviewer.email,
        accepted_terms_at=reviewer.accepted_terms_at.isoformat(),
    )


def map_review_session(
    session: ReviewSession,
) -> ReviewSessionResponse:
    return ReviewSessionResponse(
        id=session.id,
        guide_id=session.guide_id,
        guide_version_number=session.guide_version_number,
        reviewer_id=session.reviewer_id,
        status=session.status.value,
        started_at=session.started_at.isoformat(),
        submitted_at=session.submitted_at.isoformat() if session.submitted_at else None,
        last_seen_at=session.last_seen_at.isoformat() if session.last_seen_at else None,
    )


def map_review_access_response(
    invitation: ReviewInvitation,
    reviewer: ExternalReviewer,
    session: ReviewSession,
    lines: List[GuideLine],
) -> ReviewAccessResponse:
    return ReviewAccessResponse(
        invitation=map_review_invitation(invitation),
        reviewer=map_external_reviewer(reviewer),
        session=map_review_session(session),
        lines=[map_line(line) for line in lines],
    )


def map_guide(guide: DiscussionGuide) -> DiscussionGuideResponse:
    return DiscussionGuideResponse(
        id=guide.id,
        title=guide.title,
        workflow_state=guide.workflow_state.value,
        sections=[map_section(s) for s in guide.sections],
    )


def map_review_session_state(session_state: Dict) -> ReviewSessionStateResponse:
    return ReviewSessionStateResponse(
        session=map_review_session(session_state["session"]),
        lines=[map_line(line) for line in session_state["lines"]],
        comments=[
            map_guide_line_comment(comment)
            for comment in session_state["comments"]
        ],
    )


def map_guide_draft(
    guide: DiscussionGuide,
    lines: List[GuideLine],
) -> DiscussionGuideDraftResponse:
    return DiscussionGuideDraftResponse(
        id=guide.id,
        title=guide.title,
        workflow_state=guide.workflow_state.value,
        sections=[map_section(s) for s in guide.sections],
        lines=[map_line(line) for line in lines],
    )


def map_guide_lines(
    guide_id: str,
    guide_version_number: Optional[int],
    lines: List[GuideLine],
) -> GuideLinesResponse:
    return GuideLinesResponse(
        guide_id=guide_id,
        guide_version_number=guide_version_number,
        lines=[map_line(line) for line in lines],
    )


def map_analysis(a: GuideAnalysisResult) -> GuideAnalysisResponse:
    return GuideAnalysisResponse(
        total_questions=a.total_questions,
        total_followups=a.total_followups,
        warnings=a.warnings,
    )


def map_review_analysis(a: ReviewAnalysisResult) -> ReviewAnalysisResponse:
    return ReviewAnalysisResponse(
        total_reviewers=a.total_reviewers,
        submitted_reviews=a.submitted_reviews,
        commented_lines=a.commented_lines,
        most_commented_lines=a.most_commented_lines,
        lines_with_conflicting_feedback=a.lines_with_conflicting_feedback,
    )


def map_duration(d: DurationEstimate) -> DurationEstimateResponse:
    return DurationEstimateResponse(
        total_seconds=d.total_seconds,
        warning_level=d.warning_level,
        total_minutes=d.total_minutes(),
    )


def map_interview_plan(p: InterviewPlan) -> InterviewPlanResponse:
    return InterviewPlanResponse(
        goal=p.goal,
        context=p.context,
        total_questions=p.total_questions(),
        total_estimated_seconds=p.total_estimated_seconds(),
    )


def map_guide_review_summary(
    summary: Dict,
) -> GuideReviewSummaryResponse:
    return GuideReviewSummaryResponse(
        guide_id=summary["guide_id"],
        guide_version_number=summary["guide_version_number"],
        review_analysis=map_review_analysis(summary["review_analysis"]),
        reviewers=[
            ReviewerSummaryResponse(
                invitation_id=reviewer["invitation_id"],
                name=reviewer["name"],
                email=reviewer["email"],
                status=reviewer["status"],
                comment_count=reviewer["comment_count"],
                review_session_id=reviewer["review_session_id"],
            )
            for reviewer in summary["reviewers"]
        ],
        line_comment_counts=[
            LineCommentCountResponse(
                line_id=line["line_id"],
                line_number=line["line_number"],
                text=line["text"],
                line_type=line["line_type"],
                comment_count=line["comment_count"],
                reviewer_names=line["reviewer_names"],
            )
            for line in summary["line_comment_counts"]
        ],
        comments_by_line=[
            LineCommentsGroupResponse(
                line_id=line_id,
                comments=[
                    map_guide_line_comment(comment)
                    for comment in grouped_comments
                ],
            )
            for line_id, grouped_comments in summary["comments_by_line"].items()
        ],
        comments_by_reviewer=[
            ReviewerCommentsGroupResponse(
                review_session_id=review_session_id,
                comments=[
                    map_guide_line_comment(comment)
                    for comment in grouped_comments
                ],
            )
            for review_session_id, grouped_comments in summary["comments_by_reviewer"].items()
        ],
    )