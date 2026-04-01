"""
discussion_guide.service
========================

Application orchestration layer for Discussion Guide domain.

Coordinates:

Upload → Ingestion → AI Structuring → Extraction → Parse → Analyze → Estimate → Persist → Workflow
"""

from typing import Dict, Any, List
from datetime import datetime, timedelta
from supabase import Client

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideLine,
    GuideLineComment,
    InterviewPlan,
    ReviewInvitation,
    ReviewStatus,
    ExternalReviewer,
    ReviewSession,
    WorkflowState,
)
from convo_backend.discussion_guide.parser import (
    parse_discussion_guide,
    build_guide_lines,
)
from convo_backend.discussion_guide.analyzer import (
    analyze_guide,
    analyze_review_feedback,
)
from convo_backend.discussion_guide.estimator import estimate_duration
from convo_backend.discussion_guide.review.invitation_service import InvitationService
from convo_backend.discussion_guide.review.token_service import ReviewTokenService
from convo_backend.discussion_guide.review.review_service import ReviewService
from convo_backend.discussion_guide.review.comment_service import CommentService
from convo_backend.discussion_guide.versioning.diff_engine import GuideDiffResult
from convo_backend.discussion_guide.versioning.version_service import VersionService

from convo_backend.discussion_guide.lifecycle import (
    approve_guide,
    apply_guide,
    requires_state,
    WorkflowTransitionError,
)
from convo_backend.discussion_guide.repository import (
    create_guide as repo_create_guide,
    create_review_invitation as repo_create_review_invitation,
    create_or_get_external_reviewer as repo_create_or_get_external_reviewer,
    create_or_resume_review_session as repo_create_or_resume_review_session,
    create_line_comment as repo_create_line_comment,
    get_comments_by_guide as repo_get_comments_by_guide,
    get_comments_by_review_session as repo_get_comments_by_review_session,
    get_guide as repo_get_guide,
    get_guide_lines as repo_get_guide_lines,
    get_invitations_for_guide as repo_get_invitations_for_guide,
    get_invitation_by_token_hash as repo_get_invitation_by_token_hash,
    get_latest_line_version_number as repo_get_latest_line_version_number,
    get_latest_version_number as repo_get_latest_version_number,
    get_line_by_id as repo_get_line_by_id,
    get_review_session as repo_get_review_session,
    get_review_summary_for_guide as repo_get_review_summary_for_guide,
    get_version_by_number as repo_get_version_by_number,
    list_versions as repo_list_versions,
    save_guide_lines as repo_save_guide_lines,
    submit_review_session as repo_submit_review_session,
    update_guide as repo_update_guide,
    update_invitation_status as repo_update_invitation_status,
    save_version,
    attach_guide_to_study,
    study_exists as repo_study_exists,
)

from convo_backend.discussion_guide.ingestion.document_loader import DocumentLoader
from convo_backend.discussion_guide.ingestion.layout_parser import LayoutParser
from convo_backend.discussion_guide.ingestion.document_cleaner import DocumentCleaner

from convo_backend.discussion_guide.ai.ai_structurer import enhance_structure
from convo_backend.discussion_guide.ai.ai_extractor import extract_structure


loader = DocumentLoader()
layout_parser = LayoutParser()
cleaner = DocumentCleaner()

token_service = ReviewTokenService()
invitation_service = InvitationService(token_service=token_service)
review_service = ReviewService(invitation_service=invitation_service)
comment_service = CommentService()
version_service = VersionService()


# ============================================================
# Internal Version Helpers
# ============================================================


async def _create_guide_with_compatibility(
    supabase: Client,
    title: str,
    raw_markdown: str | None = None,
) -> DiscussionGuide:
    """
    Compatibility wrapper for repo_create_guide.

    Why:
    - P1 reviewer concern was valid: introducing new fields/signatures can break
      older internal callers, helper code, or test doubles.
    - Some older mocks or greenfield helper code may still only accept
      (supabase, title).
    """

    try:
        return await repo_create_guide(
            supabase=supabase,
            title=title,
            raw_markdown=raw_markdown,
        )
    except TypeError:
        # Backward-compatible fallback for older mocks/callers.
        guide = await repo_create_guide(
            supabase=supabase,
            title=title,
        )

        # Persist raw_markdown through the normal update flow if possible.
        if raw_markdown is not None:
            guide.raw_markdown = raw_markdown
            await repo_update_guide(
                supabase=supabase,
                guide=guide,
            )

        return guide


async def _persist_lines_for_version(
    supabase: Client,
    guide: DiscussionGuide,
    guide_version_number: int,
) -> List[GuideLine]:
    """
    Build and persist review lines for one exact guide version.

    Why:
    - Centralizes version-aligned line generation
    - Used by import, approval, and regeneration
    - Helps keep snapshot version and line version synchronized (P3)
    """

    lines = build_guide_lines(
        guide,
        guide_version_number=guide_version_number,
    )

    await repo_save_guide_lines(
        supabase=supabase,
        guide_id=guide.id,
        guide_version_number=guide_version_number,
        lines=lines,
    )

    return lines


async def _ensure_current_version_snapshot(
    supabase: Client,
    guide: DiscussionGuide,
    edited_by: str,
) -> int:
    """
    Ensure the current guide state has a persisted snapshot.

    For now, this creates a new version snapshot whenever called.
    That gives the review system a concrete version number to scope:
    - guide lines
    - invitations
    - sessions
    - comments

    This is the backend foundation needed for version-aware review data.
    """

    snapshot = version_service.create_version_snapshot(guide)

    version_number = await save_version(
        supabase=supabase,
        guide=guide,
        edited_by=edited_by,
        snapshot=snapshot,
    )

    return version_number


async def _get_current_review_version_number(
    supabase: Client,
    guide_id: str,
) -> int:
    """
    Resolve the version number used by the current reviewable guide state.

    Preference:
    1. latest stored snapshot version
    2. latest line version
    3. fallback to 1

    Why this order:
    - Reviewer concern P3 was correct: approval creates a new snapshot/version.
    - If default resolution prefers line versions first, review flows can drift
      and still point at a previous version right after approval.
    - Snapshot is the source of truth for "current guide version".
    """

    try:
        latest_snapshot_version = await repo_get_latest_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )
        if latest_snapshot_version > 0:
            return latest_snapshot_version
    except (AttributeError, TypeError):
        # Compatibility fallback for simplified mocks / non-repository stubs.
        pass

    try:
        latest_line_version = await repo_get_latest_line_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )
        if latest_line_version > 0:
            return latest_line_version
    except (AttributeError, TypeError):
        # Compatibility fallback for simplified mocks / non-repository stubs.
        pass

    return 1


# ============================================================
# Basic CRUD
# ============================================================


async def create_guide(
    supabase: Client,
    title: str,
) -> DiscussionGuide:
    return await repo_create_guide(
        supabase=supabase,
        title=title.strip(),
    )


async def get_guide(
    supabase: Client,
    guide_id: str,
) -> DiscussionGuide | None:
    return await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )


async def get_guide_lines(
    supabase: Client,
    guide_id: str,
    guide_version_number: int | None = None,
) -> List[GuideLine]:
    return await repo_get_guide_lines(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )


async def update_guide(
    supabase: Client,
    guide_id: str,
    title: str,
) -> DiscussionGuide:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    if guide.workflow_state != WorkflowState.DRAFT:
        raise WorkflowTransitionError(
            "Only DRAFT guides can be edited."
        )

    guide.title = title.strip()

    await repo_update_guide(
        supabase=supabase,
        guide=guide,
    )

    return guide


@requires_state(WorkflowState.DRAFT)
def update_guide_content(
    guide: DiscussionGuide,
    new_content: str,
) -> None:
    guide.raw_markdown = new_content


# ============================================================
# Import / Build Flow
# ============================================================


async def import_guide_and_build_lines(
    supabase: Client,
    file,
    title: str,
) -> tuple[DiscussionGuide, List[GuideLine]]:
    """
    Import pipeline for uploaded discussion guides.

    Important:
    - raw_markdown is preserved and persisted
    - an initial version snapshot is created
    - lines are generated and stored against that exact version
    """

    raw_text = await loader.load(file)
    structured_doc = layout_parser.parse(raw_text)
    clean_doc = cleaner.clean(structured_doc)

    normalized_markdown = await enhance_structure(
        "\n".join(clean_doc.paragraphs)
    )

    await extract_structure(normalized_markdown)

    parsed_guide = parse_discussion_guide(normalized_markdown)
    parsed_guide.title = title.strip()
    parsed_guide.raw_markdown = normalized_markdown

    analyze_guide(parsed_guide)
    estimate_duration(parsed_guide)

    persisted_guide = await _create_guide_with_compatibility(
        supabase=supabase,
        title=parsed_guide.title,
        raw_markdown=parsed_guide.raw_markdown,
    )

    parsed_guide.id = persisted_guide.id
    parsed_guide.workflow_state = persisted_guide.workflow_state

    await repo_update_guide(
        supabase=supabase,
        guide=parsed_guide,
    )

    guide_version_number = await _ensure_current_version_snapshot(
        supabase=supabase,
        guide=parsed_guide,
        edited_by="system_import",
    )

    versioned_lines = await _persist_lines_for_version(
        supabase=supabase,
        guide=parsed_guide,
        guide_version_number=guide_version_number,
    )

    return parsed_guide, versioned_lines


async def process_uploaded_discussion_guide(
    supabase: Client,
    file,
    title: str,
) -> DiscussionGuide:
    guide, _ = await import_guide_and_build_lines(
        supabase=supabase,
        file=file,
        title=title,
    )
    return guide


# ============================================================
# Review Invitations
# ============================================================


async def invite_reviewer(
    supabase: Client,
    guide_id: str,
    email: str,
    invited_by: str,
    expires_in_days: int = 14,
) -> tuple[ReviewInvitation, str]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    guide_version_number = await _get_current_review_version_number(
        supabase=supabase,
        guide_id=guide_id,
    )

    expires_at = datetime.utcnow() + timedelta(days=expires_in_days)

    invitation, raw_token = invitation_service.create_invitation(
        guide_id=guide_id,
        guide_version_number=guide_version_number,
        email=email,
        invited_by=invited_by,
        expires_at=expires_at,
    )

    versioned_invitation = ReviewInvitation(
        id=invitation.id,
        guide_id=invitation.guide_id,
        guide_version_number=guide_version_number,
        email=invitation.email,
        invited_by=invitation.invited_by,
        token_hash=invitation.token_hash,
        status=invitation.status,
        expires_at=invitation.expires_at,
        created_at=invitation.created_at,
    )

    await repo_create_review_invitation(
        supabase=supabase,
        invitation=versioned_invitation,
    )

    return versioned_invitation, raw_token


async def list_reviewers_for_creator(
    supabase: Client,
    guide_id: str,
    guide_version_number: int | None = None,
) -> List[ReviewInvitation]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    if guide_version_number is None:
        guide_version_number = await _get_current_review_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )

    return await repo_get_invitations_for_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )


async def revoke_reviewer_invitation(
    supabase: Client,
    guide_id: str,
    invitation_id: str,
) -> None:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    await repo_update_invitation_status(
        supabase=supabase,
        invitation_id=invitation_id,
        status=ReviewStatus.REVOKED,
    )


# ============================================================
# Reviewer Access / Sessions
# ============================================================


async def open_review_session_from_token(
    supabase: Client,
    token: str,
    name: str,
    email: str,
    agreed_terms: bool,
) -> tuple[ReviewInvitation, ExternalReviewer, ReviewSession, List[GuideLine]]:
    if not token or not token.strip():
        raise ValueError("Review token is required")

    token_hash = token_service.hash_token(token)

    invitation = await repo_get_invitation_by_token_hash(
        supabase=supabase,
        token_hash=token_hash,
    )

    if not invitation:
        raise ValueError("Review invitation not found")

    reviewer = ExternalReviewer(
        guide_id=invitation.guide_id,
        guide_version_number=invitation.guide_version_number,
        invitation_id=invitation.id,
        name=name,
        email=email,
        accepted_terms_at=datetime.utcnow(),
    )

    session = ReviewSession(
        guide_id=invitation.guide_id,
        guide_version_number=invitation.guide_version_number,
        reviewer_id=reviewer.id,
        status=ReviewStatus.IN_PROGRESS,
    )

    reviewer, session = review_service.open_or_resume_session(
        invitation=invitation,
        raw_token=token,
        name=name,
        email=email,
        agreed_terms=agreed_terms,
        reviewer=reviewer,
        session=session,
    )

    persisted_reviewer = await repo_create_or_get_external_reviewer(
        supabase=supabase,
        reviewer=reviewer,
    )

    session.reviewer_id = persisted_reviewer.id

    persisted_session = await repo_create_or_resume_review_session(
        supabase=supabase,
        session=session,
    )

    if invitation.status == ReviewStatus.INVITED:
        await repo_update_invitation_status(
            supabase=supabase,
            invitation_id=invitation.id,
            status=ReviewStatus.IN_PROGRESS,
        )
        invitation.status = ReviewStatus.IN_PROGRESS

    lines = await repo_get_guide_lines(
        supabase=supabase,
        guide_id=invitation.guide_id,
        guide_version_number=invitation.guide_version_number,
    )

    return invitation, persisted_reviewer, persisted_session, lines


async def submit_review_session(
    supabase: Client,
    session_id: str,
) -> ReviewSession:
    session = await repo_get_review_session(
        supabase=supabase,
        session_id=session_id,
    )

    if not session:
        raise ValueError("Review session not found")

    review_service.submit_session(session)

    persisted = await repo_submit_review_session(
        supabase=supabase,
        session_id=session_id,
    )

    if not persisted:
        raise ValueError("Failed to submit review session")

    return persisted


# ============================================================
# Line Comment Flow
# ============================================================


async def add_line_comment(
    supabase: Client,
    session_id: str,
    line_id: str,
    comment_text: str,
) -> GuideLineComment:
    session = await repo_get_review_session(
        supabase=supabase,
        session_id=session_id,
    )

    if not session:
        raise ValueError("Review session not found")

    line = await repo_get_line_by_id(
        supabase=supabase,
        line_id=line_id,
    )

    if not line:
        raise ValueError("Guide line not found")

    if line.guide_id != session.guide_id:
        raise ValueError("Guide line does not belong to the same guide as the review session")

    if line.guide_version_number != session.guide_version_number:
        raise ValueError("Guide line version does not match the review session version")

    comment = comment_service.add_comment(
        session=session,
        line=line,
        comment_text=comment_text,
    )

    versioned_comment = GuideLineComment(
        id=comment.id,
        guide_id=comment.guide_id,
        guide_version_number=session.guide_version_number,
        review_session_id=comment.review_session_id,
        line_id=comment.line_id,
        comment_text=comment.comment_text,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )

    return await repo_create_line_comment(
        supabase=supabase,
        comment=versioned_comment,
    )


async def list_comments_for_creator(
    supabase: Client,
    guide_id: str,
    guide_version_number: int | None = None,
) -> Dict[str, Any]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    if guide_version_number is None:
        guide_version_number = await _get_current_review_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )

    comments = await repo_get_comments_by_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    return {
        "guide_id": guide_id,
        "guide_version_number": guide_version_number,
        "comments": comments,
        "comments_by_line": comment_service.group_comments_by_line(comments),
        "comments_by_reviewer": comment_service.group_comments_by_reviewer(comments),
    }


async def list_comments_for_reviewer(
    supabase: Client,
    review_session_id: str,
) -> List[GuideLineComment]:
    session = await repo_get_review_session(
        supabase=supabase,
        session_id=review_session_id,
    )

    if not session:
        raise ValueError("Review session not found")

    return await repo_get_comments_by_review_session(
        supabase=supabase,
        review_session_id=review_session_id,
    )


# ============================================================
# Creator Review Dashboard
# ============================================================


async def get_review_dashboard(
    supabase: Client,
    guide_id: str,
    guide_version_number: int | None = None,
) -> Dict[str, Any]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    if guide_version_number is None:
        guide_version_number = await _get_current_review_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )

    summary_data = await repo_get_review_summary_for_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    invitations = summary_data["invitations"]
    reviewers = summary_data["reviewers"]
    sessions = summary_data["sessions"]
    lines = summary_data["lines"]
    comments = summary_data["comments"]

    review_analysis = analyze_review_feedback(
        guide=guide,
        lines=lines,
        comments=comments,
        invitations=invitations,
        sessions=sessions,
    )

    reviewer_lookup = {reviewer.id: reviewer for reviewer in reviewers}
    session_lookup = {session.id: session for session in sessions}

    comments_by_line = comment_service.group_comments_by_line(comments)
    comments_by_reviewer = comment_service.group_comments_by_reviewer(comments)

    line_comment_counts = []
    for line in lines:
        line_comments = comments_by_line.get(line.id, [])
        reviewer_names = []

        for comment in line_comments:
            session = session_lookup.get(comment.review_session_id)
            if not session:
                continue

            reviewer = reviewer_lookup.get(session.reviewer_id)
            if reviewer:
                reviewer_names.append(reviewer.name)

        line_comment_counts.append(
            {
                "line_id": line.id,
                "line_number": line.line_number,
                "text": line.text,
                "line_type": line.line_type.value,
                "comment_count": len(line_comments),
                "reviewer_names": sorted(set(reviewer_names)),
            }
        )

    reviewer_summaries = []
    for invitation in invitations:
        matching_reviewer = next(
            (
                reviewer
                for reviewer in reviewers
                if reviewer.invitation_id == invitation.id
            ),
            None,
        )

        matching_session = None
        if matching_reviewer:
            matching_session = next(
                (
                    session
                    for session in sessions
                    if session.reviewer_id == matching_reviewer.id
                ),
                None,
            )

        reviewer_comments = []
        if matching_session:
            reviewer_comments = comments_by_reviewer.get(matching_session.id, [])

        reviewer_summaries.append(
            {
                "invitation_id": invitation.id,
                "name": matching_reviewer.name if matching_reviewer else None,
                "email": invitation.email,
                "status": (
                    matching_session.status.value
                    if matching_session
                    else invitation.status.value
                ),
                "comment_count": len(reviewer_comments),
                "review_session_id": matching_session.id if matching_session else None,
            }
        )

    return {
        "guide_id": guide_id,
        "guide_version_number": guide_version_number,
        "review_analysis": review_analysis,
        "reviewers": reviewer_summaries,
        "line_comment_counts": line_comment_counts,
        "comments": comments,
        "comments_by_line": comments_by_line,
        "comments_by_reviewer": comments_by_reviewer,
    }


# ============================================================
# Versioning / Diff Foundation
# ============================================================


async def create_version_snapshot(
    supabase: Client,
    guide_id: str,
    edited_by: str,
) -> Dict[str, Any]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    snapshot = version_service.create_version_snapshot(guide)

    await save_version(
        supabase=supabase,
        guide=guide,
        edited_by=edited_by,
        snapshot=snapshot,
    )

    return snapshot


async def list_guide_versions(
    supabase: Client,
    guide_id: str,
) -> List[dict]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    return await repo_list_versions(
        supabase=supabase,
        guide_id=guide_id,
    )


async def compare_guide_versions(
    supabase: Client,
    guide_id: str,
    old_version_number: int,
    new_version_number: int,
) -> GuideDiffResult:
    old_version = await repo_get_version_by_number(
        supabase=supabase,
        guide_id=guide_id,
        version_number=old_version_number,
    )

    if not old_version:
        raise ValueError("Old version not found")

    new_version = await repo_get_version_by_number(
        supabase=supabase,
        guide_id=guide_id,
        version_number=new_version_number,
    )

    if not new_version:
        raise ValueError("New version not found")

    return version_service.compare_versions(
        old_snapshot=old_version["snapshot"],
        new_snapshot=new_version["snapshot"],
    )


async def detect_stale_review_state(
    supabase: Client,
    guide_id: str,
) -> Dict[str, Any]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    versions = await repo_list_versions(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not versions:
        return {
            "guide_id": guide_id,
            "has_baseline_version": False,
            "is_stale_against_latest_version": False,
            "diff": None,
        }

    latest_version = versions[0]
    current_snapshot = version_service.create_version_snapshot(guide)

    diff = version_service.compare_versions(
        old_snapshot=latest_version["snapshot"],
        new_snapshot=current_snapshot,
    )

    return {
        "guide_id": guide_id,
        "has_baseline_version": True,
        "baseline_version_number": latest_version["version_number"],
        "is_stale_against_latest_version": diff.has_changes,
        "diff": diff,
    }


# ============================================================
# Preview / Runtime Helpers
# ============================================================


def _extract_interview_plan(guide: DiscussionGuide) -> InterviewPlan:
    questions = []
    goal = None
    context = None

    for section in guide.sections:
        if section.goal and not goal:
            goal = section.goal

        if section.context and not context:
            context = section.context

        questions.extend(section.questions)

    if not goal:
        raise ValueError("Guide must contain at least one section goal.")

    if not context:
        raise ValueError("Guide must contain section context.")

    if not questions:
        raise ValueError("Guide must contain at least one question.")

    return InterviewPlan(
        goal=goal,
        context=context,
        questions=questions,
    )


async def preview_extraction(
    supabase: Client,
    guide_id: str,
) -> Dict[str, Any]:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    analysis = analyze_guide(guide)
    duration = estimate_duration(guide)
    interview_plan = _extract_interview_plan(guide)

    return {
        "analysis": analysis,
        "duration": duration,
        "interview_plan": interview_plan,
    }


# ============================================================
# Approval / Apply
# ============================================================


async def approve_guide_only(
    supabase: Client,
    guide_id: str,
    approved_by: str,
) -> None:
    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    analysis = analyze_guide(guide)

    if analysis.total_questions == 0:
        raise ValueError("Cannot approve empty guide")

    if guide.workflow_state == WorkflowState.APPROVED:
        raise WorkflowTransitionError("Guide is already approved.")

    if guide.workflow_state == WorkflowState.DRAFT:
        from convo_backend.discussion_guide.lifecycle import move_to_review
        move_to_review(guide)

    approve_guide(guide)

    snapshot = version_service.create_version_snapshot(guide)

    approved_version_number = await save_version(
        supabase=supabase,
        guide=guide,
        edited_by=approved_by,
        snapshot=snapshot,
    )

    # P3 fix:
    # Keep the newly approved snapshot version aligned with a matching line set.
    await _persist_lines_for_version(
        supabase=supabase,
        guide=guide,
        guide_version_number=approved_version_number,
    )

    await repo_update_guide(
        supabase=supabase,
        guide=guide,
    )


async def apply_approved_guide(
    supabase: Client,
    guide_id: str,
    study_id: str,
) -> None:
    """
    Apply an approved guide to a study.

    Critical fix:
    - validate study existence BEFORE mutating guide workflow state
    """

    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    if guide.workflow_state == WorkflowState.APPLIED:
        raise WorkflowTransitionError("Guide is already applied.")

    if guide.workflow_state != WorkflowState.APPROVED:
        raise WorkflowTransitionError(
            "Only APPROVED guides can be applied."
        )

    study_is_valid = await repo_study_exists(
        supabase=supabase,
        study_id=study_id,
    )

    if not study_is_valid:
        raise ValueError("Study not found")

    apply_guide(guide)

    await repo_update_guide(
        supabase=supabase,
        guide=guide,
    )

    await attach_guide_to_study(
        supabase=supabase,
        guide_id=guide.id,
        study_id=study_id,
    )


# ============================================================
# Regeneration
# ============================================================


async def regenerate_if_changed(
    supabase: Client,
    guide_id: str,
) -> None:
    """
    Rebuild guide structure from persisted raw_markdown.

    Critical fixes:
    - relies on raw_markdown now being truly persisted/hydrated
    - creates a new version snapshot for the regenerated structure
    - stores regenerated lines against that new version
    """

    guide = await repo_get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise ValueError("Guide not found")

    if not guide.raw_markdown:
        return

    parsed_guide = parse_discussion_guide(guide.raw_markdown)

    parsed_guide.id = guide.id
    parsed_guide.workflow_state = guide.workflow_state
    parsed_guide.title = guide.title
    parsed_guide.raw_markdown = guide.raw_markdown

    guide.sections = parsed_guide.sections
    guide.raw_markdown = parsed_guide.raw_markdown

    await repo_update_guide(
        supabase=supabase,
        guide=guide,
    )

    guide_version_number = await _ensure_current_version_snapshot(
        supabase=supabase,
        guide=guide,
        edited_by="system_regeneration",
    )

    await _persist_lines_for_version(
        supabase=supabase,
        guide=guide,
        guide_version_number=guide_version_number,
    )


# ============================================================
# Review Session Resume State
# ============================================================


async def get_review_session_state(
    supabase: Client,
    session_id: str,
) -> Dict[str, Any]:
    """
    Return full reviewer session state for resume flow.

    Includes:
    - session
    - guide lines for the SAME version as the session
    - reviewer comments for that session
    """

    session = await repo_get_review_session(
        supabase=supabase,
        session_id=session_id,
    )

    if not session:
        raise ValueError("Review session not found")

    lines = await repo_get_guide_lines(
        supabase=supabase,
        guide_id=session.guide_id,
        guide_version_number=session.guide_version_number,
    )

    comments = await repo_get_comments_by_review_session(
        supabase=supabase,
        review_session_id=session_id,
    )

    return {
        "session": session,
        "lines": lines,
        "comments": comments,
    }