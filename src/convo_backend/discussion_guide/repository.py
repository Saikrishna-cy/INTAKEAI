"""
discussion_guide.repository
===========================

Persistence layer for Discussion Guide domain.

Responsibilities:
- CRUD operations for discussion guides
- Section and question persistence
- Guide line persistence
- Review invitation persistence
- External reviewer persistence
- Review session persistence
- Line comment persistence
- Version snapshot storage
- Domain ↔ DB mapping
"""

from typing import List, Optional
from uuid import uuid4
from datetime import datetime

from supabase import Client

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
    GuideLine,
    GuideLineComment,
    LineType,
    ReviewInvitation,
    ReviewStatus,
    ExternalReviewer,
    ReviewSession,
    WorkflowState,
)


# ============================================================
# Internal Helpers
# ============================================================


def _safe_guide_version_number(row: dict, default: int = 1) -> int:
    """
    Backward-compatible guide version resolver.

    Why:
    - New schema expects guide_version_number on version-scoped rows
    - Reviewer concern P2 was valid: old/seed/partial rows may not have it
    - For a brand-new feature this should normally always exist, but we still
      avoid hard-failing on reads and treat missing values as version 1
    """

    raw_value = row.get("guide_version_number")

    if raw_value is None:
        return default

    try:
        version_number = int(raw_value)
    except (TypeError, ValueError):
        return default

    return version_number if version_number > 0 else default


# ============================================================
# Helper Mappers
# ============================================================


def _row_to_guide(
    guide_row,
    section_rows,
    question_rows,
) -> DiscussionGuide:
    """
    Convert DB rows into a DiscussionGuide domain object.

    Important:
    - raw_markdown is hydrated from the discussion_guides table
    - section order is preserved explicitly
    - question order is preserved explicitly
    """

    sections_map = {}

    ordered_section_rows = sorted(
        section_rows,
        key=lambda row: row.get("order", 0),
    )

    for s in ordered_section_rows:
        sections_map[s["id"]] = Section(
            id=s["id"],
            title=s["title"],
            goal=s.get("goal"),
            context=s.get("context"),
            questions=[],
        )

    ordered_question_rows = sorted(
        question_rows,
        key=lambda row: (
            row.get("section_id", ""),
            row.get("order", 0),
        ),
    )

    for q in ordered_question_rows:
        section_id = q["section_id"]
        if section_id in sections_map:
            sections_map[section_id].questions.append(
                GuideQuestion(
                    id=q["id"],
                    text=q["text"],
                    is_follow_up=q["is_follow_up"],
                    estimated_seconds=q.get("estimated_seconds", 0),
                )
            )

    return DiscussionGuide(
        id=guide_row["id"],
        title=guide_row["title"],
        raw_markdown=guide_row.get("raw_markdown"),
        workflow_state=WorkflowState(guide_row["workflow_state"]),
        sections=list(sections_map.values()),
    )


def _row_to_guide_line(line_row) -> GuideLine:
    return GuideLine(
        id=line_row["id"],
        guide_id=line_row["guide_id"],
        guide_version_number=_safe_guide_version_number(line_row),
        section_id=line_row.get("section_id"),
        line_number=line_row["line_number"],
        text=line_row["text"],
        line_type=LineType(line_row["line_type"]),
        anchor_key=line_row["anchor_key"],
    )


def _row_to_review_invitation(row) -> ReviewInvitation:
    return ReviewInvitation(
        id=row["id"],
        guide_id=row["guide_id"],
        guide_version_number=_safe_guide_version_number(row),
        email=row["email"],
        invited_by=row["invited_by"],
        token_hash=row["token_hash"],
        status=ReviewStatus(row["status"]),
        expires_at=datetime.fromisoformat(row["expires_at"])
        if row.get("expires_at")
        else None,
        created_at=datetime.fromisoformat(row["created_at"])
        if row.get("created_at")
        else datetime.utcnow(),
    )


def _row_to_external_reviewer(row) -> ExternalReviewer:
    return ExternalReviewer(
        id=row["id"],
        guide_id=row["guide_id"],
        guide_version_number=_safe_guide_version_number(row),
        invitation_id=row["invitation_id"],
        name=row["name"],
        email=row["email"],
        accepted_terms_at=datetime.fromisoformat(row["accepted_terms_at"]),
    )


def _row_to_review_session(row) -> ReviewSession:
    return ReviewSession(
        id=row["id"],
        guide_id=row["guide_id"],
        guide_version_number=_safe_guide_version_number(row),
        reviewer_id=row["reviewer_id"],
        status=ReviewStatus(row["status"]),
        started_at=datetime.fromisoformat(row["started_at"])
        if row.get("started_at")
        else datetime.utcnow(),
        submitted_at=datetime.fromisoformat(row["submitted_at"])
        if row.get("submitted_at")
        else None,
        last_seen_at=datetime.fromisoformat(row["last_seen_at"])
        if row.get("last_seen_at")
        else None,
    )


def _row_to_guide_line_comment(row) -> GuideLineComment:
    return GuideLineComment(
        id=row["id"],
        guide_id=row["guide_id"],
        guide_version_number=_safe_guide_version_number(row),
        review_session_id=row["review_session_id"],
        line_id=row["line_id"],
        comment_text=row["comment_text"],
        created_at=datetime.fromisoformat(row["created_at"])
        if row.get("created_at")
        else datetime.utcnow(),
        updated_at=datetime.fromisoformat(row["updated_at"])
        if row.get("updated_at")
        else datetime.utcnow(),
    )


# ============================================================
# Version Helpers
# ============================================================


async def get_latest_version_number(
    supabase: Client,
    guide_id: str,
) -> int:
    """
    Return the latest stored version number for a guide.

    If no versions exist yet, returns 0.
    """

    res = (
        supabase.table("discussion_guide_versions")
        .select("version_number")
        .eq("guide_id", guide_id)
        .order("version_number", desc=True)
        .execute()
    )

    if not res.data:
        return 0

    return int(res.data[0]["version_number"])


async def get_latest_line_version_number(
    supabase: Client,
    guide_id: str,
) -> int:
    """
    Return the latest guide_version_number stored in guide lines.

    If no guide lines exist yet, returns 0.

    Backward-compatibility:
    - rows missing guide_version_number are ignored here
    """

    res = (
        supabase.table("discussion_guide_lines")
        .select("guide_version_number")
        .eq("guide_id", guide_id)
        .order("guide_version_number", desc=True)
        .execute()
    )

    if not res.data:
        return 0

    valid_versions = []
    for row in res.data:
        raw_value = row.get("guide_version_number")
        if raw_value is None:
            continue
        try:
            parsed = int(raw_value)
        except (TypeError, ValueError):
            continue
        if parsed > 0:
            valid_versions.append(parsed)

    if not valid_versions:
        return 0

    return max(valid_versions)


# ============================================================
# Core CRUD Operations
# ============================================================


async def create_guide(
    supabase: Client,
    title: str,
    raw_markdown: Optional[str] = None,
) -> DiscussionGuide:
    """
    Create a new guide in DRAFT state.

    raw_markdown is stored when available so later regeneration,
    diffing, and versioning flows have a stable source.
    """

    guide_id = str(uuid4())

    supabase.table("discussion_guides").insert(
        {
            "id": guide_id,
            "title": title,
            "raw_markdown": raw_markdown,
            "workflow_state": WorkflowState.DRAFT.value,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat(),
        }
    ).execute()

    return DiscussionGuide(
        id=guide_id,
        title=title,
        raw_markdown=raw_markdown,
        workflow_state=WorkflowState.DRAFT,
        sections=[],
    )


async def update_guide(
    supabase: Client,
    guide: DiscussionGuide,
) -> None:
    """
    Persist full guide state.

    Important:
    - raw_markdown is persisted
    - section order is persisted
    - question order is persisted
    """

    supabase.table("discussion_guides").update(
        {
            "title": guide.title,
            "raw_markdown": guide.raw_markdown,
            "workflow_state": guide.workflow_state.value,
            "updated_at": datetime.utcnow().isoformat(),
        }
    ).eq("id", guide.id).execute()

    section_ids_res = (
        supabase.table("discussion_guide_sections")
        .select("id")
        .eq("guide_id", guide.id)
        .execute()
    )

    existing_section_ids = [s["id"] for s in section_ids_res.data]

    if existing_section_ids:
        (
            supabase.table("discussion_guide_questions")
            .delete()
            .in_("section_id", existing_section_ids)
            .execute()
        )

    (
        supabase.table("discussion_guide_sections")
        .delete()
        .eq("guide_id", guide.id)
        .execute()
    )

    for section_order, section in enumerate(guide.sections):
        supabase.table("discussion_guide_sections").insert(
            {
                "id": section.id,
                "guide_id": guide.id,
                "title": section.title,
                "goal": section.goal,
                "context": section.context,
                "order": section_order,
            }
        ).execute()

        for question_order, question in enumerate(section.questions):
            supabase.table("discussion_guide_questions").insert(
                {
                    "id": question.id,
                    "section_id": section.id,
                    "text": question.text,
                    "is_follow_up": question.is_follow_up,
                    "estimated_seconds": question.estimated_seconds,
                    "order": question_order,
                }
            ).execute()


async def get_guide(
    supabase: Client,
    guide_id: str,
) -> Optional[DiscussionGuide]:
    """
    Load full guide with sections and questions.

    Important:
    - raw_markdown is hydrated
    - questions are ordered explicitly
    """

    guide_res = (
        supabase.table("discussion_guides")
        .select("*")
        .eq("id", guide_id)
        .execute()
    )

    if not guide_res.data:
        return None

    guide_row = guide_res.data[0]

    sections_res = (
        supabase.table("discussion_guide_sections")
        .select("*")
        .eq("guide_id", guide_id)
        .order("order")
        .execute()
    )

    section_rows = sections_res.data
    section_ids = [s["id"] for s in section_rows]

    if section_ids:
        questions_res = (
            supabase.table("discussion_guide_questions")
            .select("*")
            .in_("section_id", section_ids)
            .execute()
        )
        question_rows = sorted(
            questions_res.data,
            key=lambda row: (
                row.get("section_id", ""),
                row.get("order", 0),
            ),
        )
    else:
        question_rows = []

    return _row_to_guide(
        guide_row=guide_row,
        section_rows=section_rows,
        question_rows=question_rows,
    )


# ============================================================
# Guide Lines
# ============================================================


async def save_guide_lines(
    supabase: Client,
    guide_id: str,
    guide_version_number: int,
    lines: List[GuideLine],
) -> None:
    """
    Persist guide lines for one specific guide version.

    Important:
    - only replaces lines for the SAME guide_id + guide_version_number
    - preserves older line versions for older review cycles
    """

    (
        supabase.table("discussion_guide_lines")
        .delete()
        .eq("guide_id", guide_id)
        .eq("guide_version_number", guide_version_number)
        .execute()
    )

    if not lines:
        return

    rows = [
        {
            "id": line.id,
            "guide_id": guide_id,
            "guide_version_number": line.guide_version_number,
            "section_id": line.section_id,
            "line_number": line.line_number,
            "text": line.text,
            "line_type": line.line_type.value,
            "anchor_key": line.anchor_key,
            "created_at": datetime.utcnow().isoformat(),
        }
        for line in lines
    ]

    supabase.table("discussion_guide_lines").insert(rows).execute()


async def get_guide_lines(
    supabase: Client,
    guide_id: str,
    guide_version_number: Optional[int] = None,
) -> List[GuideLine]:
    """
    Return guide lines for a guide.

    If guide_version_number is omitted, resolution prefers:
    1. latest line version
    2. latest snapshot version
    """

    if guide_version_number is None:
        guide_version_number = await get_latest_line_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )

        if guide_version_number <= 0:
            guide_version_number = await get_latest_version_number(
                supabase=supabase,
                guide_id=guide_id,
            )

    if guide_version_number <= 0:
        return []

    res = (
        supabase.table("discussion_guide_lines")
        .select("*")
        .eq("guide_id", guide_id)
        .eq("guide_version_number", guide_version_number)
        .order("line_number")
        .execute()
    )

    return [_row_to_guide_line(row) for row in res.data]


async def get_line_by_id(
    supabase: Client,
    line_id: str,
) -> Optional[GuideLine]:
    res = (
        supabase.table("discussion_guide_lines")
        .select("*")
        .eq("id", line_id)
        .execute()
    )

    if not res.data:
        return None

    return _row_to_guide_line(res.data[0])


# ============================================================
# Review Invitations
# ============================================================


async def create_review_invitation(
    supabase: Client,
    invitation: ReviewInvitation,
) -> ReviewInvitation:
    supabase.table("discussion_guide_review_invitations").insert(
        {
            "id": invitation.id,
            "guide_id": invitation.guide_id,
            "guide_version_number": invitation.guide_version_number,
            "email": invitation.email,
            "invited_by": invitation.invited_by,
            "token_hash": invitation.token_hash,
            "status": invitation.status.value,
            "expires_at": invitation.expires_at.isoformat()
            if invitation.expires_at
            else None,
            "created_at": invitation.created_at.isoformat(),
        }
    ).execute()

    return invitation


async def get_invitation_by_token_hash(
    supabase: Client,
    token_hash: str,
) -> Optional[ReviewInvitation]:
    res = (
        supabase.table("discussion_guide_review_invitations")
        .select("*")
        .eq("token_hash", token_hash)
        .execute()
    )

    if not res.data:
        return None

    return _row_to_review_invitation(res.data[0])


async def get_invitations_for_guide(
    supabase: Client,
    guide_id: str,
    guide_version_number: Optional[int] = None,
) -> List[ReviewInvitation]:
    query = (
        supabase.table("discussion_guide_review_invitations")
        .select("*")
        .eq("guide_id", guide_id)
    )

    if guide_version_number is not None:
        query = query.eq("guide_version_number", guide_version_number)

    res = query.order("created_at").execute()

    return [_row_to_review_invitation(row) for row in res.data]


async def update_invitation_status(
    supabase: Client,
    invitation_id: str,
    status: ReviewStatus,
) -> None:
    (
        supabase.table("discussion_guide_review_invitations")
        .update({"status": status.value})
        .eq("id", invitation_id)
        .execute()
    )


# ============================================================
# External Reviewers
# ============================================================


async def create_or_get_external_reviewer(
    supabase: Client,
    reviewer: ExternalReviewer,
) -> ExternalReviewer:
    existing_res = (
        supabase.table("discussion_guide_external_reviewers")
        .select("*")
        .eq("guide_id", reviewer.guide_id)
        .eq("guide_version_number", reviewer.guide_version_number)
        .eq("invitation_id", reviewer.invitation_id)
        .eq("email", reviewer.email)
        .eq("name", reviewer.name)
        .execute()
    )

    if existing_res.data:
        return _row_to_external_reviewer(existing_res.data[0])

    supabase.table("discussion_guide_external_reviewers").insert(
        {
            "id": reviewer.id,
            "guide_id": reviewer.guide_id,
            "guide_version_number": reviewer.guide_version_number,
            "invitation_id": reviewer.invitation_id,
            "name": reviewer.name,
            "email": reviewer.email,
            "accepted_terms_at": reviewer.accepted_terms_at.isoformat(),
        }
    ).execute()

    return reviewer


async def get_external_reviewers_for_guide(
    supabase: Client,
    guide_id: str,
    guide_version_number: Optional[int] = None,
) -> List[ExternalReviewer]:
    query = (
        supabase.table("discussion_guide_external_reviewers")
        .select("*")
        .eq("guide_id", guide_id)
    )

    if guide_version_number is not None:
        query = query.eq("guide_version_number", guide_version_number)

    res = query.order("accepted_terms_at").execute()

    return [_row_to_external_reviewer(row) for row in res.data]


# ============================================================
# Review Sessions
# ============================================================


async def create_or_resume_review_session(
    supabase: Client,
    session: ReviewSession,
) -> ReviewSession:
    existing_res = (
        supabase.table("discussion_guide_review_sessions")
        .select("*")
        .eq("guide_id", session.guide_id)
        .eq("guide_version_number", session.guide_version_number)
        .eq("reviewer_id", session.reviewer_id)
        .execute()
    )

    if existing_res.data:
        existing = existing_res.data[0]
        now_iso = datetime.utcnow().isoformat()

        (
            supabase.table("discussion_guide_review_sessions")
            .update({"last_seen_at": now_iso})
            .eq("id", existing["id"])
            .execute()
        )

        existing["last_seen_at"] = now_iso
        return _row_to_review_session(existing)

    now_iso = datetime.utcnow().isoformat()

    supabase.table("discussion_guide_review_sessions").insert(
        {
            "id": session.id,
            "guide_id": session.guide_id,
            "guide_version_number": session.guide_version_number,
            "reviewer_id": session.reviewer_id,
            "status": session.status.value,
            "started_at": session.started_at.isoformat(),
            "submitted_at": session.submitted_at.isoformat()
            if session.submitted_at
            else None,
            "last_seen_at": now_iso,
        }
    ).execute()

    session.last_seen_at = datetime.utcnow()
    return session


async def get_review_session(
    supabase: Client,
    session_id: str,
) -> Optional[ReviewSession]:
    res = (
        supabase.table("discussion_guide_review_sessions")
        .select("*")
        .eq("id", session_id)
        .execute()
    )

    if not res.data:
        return None

    return _row_to_review_session(res.data[0])


async def get_review_sessions_for_guide(
    supabase: Client,
    guide_id: str,
    guide_version_number: Optional[int] = None,
) -> List[ReviewSession]:
    query = (
        supabase.table("discussion_guide_review_sessions")
        .select("*")
        .eq("guide_id", guide_id)
    )

    if guide_version_number is not None:
        query = query.eq("guide_version_number", guide_version_number)

    res = query.order("started_at").execute()

    return [_row_to_review_session(row) for row in res.data]


async def submit_review_session(
    supabase: Client,
    session_id: str,
) -> Optional[ReviewSession]:
    submitted_at = datetime.utcnow().isoformat()

    (
        supabase.table("discussion_guide_review_sessions")
        .update(
            {
                "status": ReviewStatus.SUBMITTED.value,
                "submitted_at": submitted_at,
                "last_seen_at": submitted_at,
            }
        )
        .eq("id", session_id)
        .execute()
    )

    return await get_review_session(
        supabase=supabase,
        session_id=session_id,
    )


# ============================================================
# Line Comments
# ============================================================


async def create_line_comment(
    supabase: Client,
    comment: GuideLineComment,
) -> GuideLineComment:
    supabase.table("discussion_guide_line_comments").insert(
        {
            "id": comment.id,
            "guide_id": comment.guide_id,
            "guide_version_number": comment.guide_version_number,
            "review_session_id": comment.review_session_id,
            "line_id": comment.line_id,
            "comment_text": comment.comment_text,
            "created_at": comment.created_at.isoformat(),
            "updated_at": comment.updated_at.isoformat(),
        }
    ).execute()

    return comment


async def get_comments_by_guide(
    supabase: Client,
    guide_id: str,
    guide_version_number: Optional[int] = None,
) -> List[GuideLineComment]:
    query = (
        supabase.table("discussion_guide_line_comments")
        .select("*")
        .eq("guide_id", guide_id)
    )

    if guide_version_number is not None:
        query = query.eq("guide_version_number", guide_version_number)

    res = query.order("created_at").execute()

    return [_row_to_guide_line_comment(row) for row in res.data]


async def get_comments_by_line(
    supabase: Client,
    line_id: str,
) -> List[GuideLineComment]:
    res = (
        supabase.table("discussion_guide_line_comments")
        .select("*")
        .eq("line_id", line_id)
        .order("created_at")
        .execute()
    )

    return [_row_to_guide_line_comment(row) for row in res.data]


async def get_comments_by_review_session(
    supabase: Client,
    review_session_id: str,
) -> List[GuideLineComment]:
    res = (
        supabase.table("discussion_guide_line_comments")
        .select("*")
        .eq("review_session_id", review_session_id)
        .order("created_at")
        .execute()
    )

    return [_row_to_guide_line_comment(row) for row in res.data]


# ============================================================
# Review Summary
# ============================================================


async def get_review_summary_for_guide(
    supabase: Client,
    guide_id: str,
    guide_version_number: Optional[int] = None,
) -> dict:
    """
    Return creator-summary-friendly review data for one specific guide version.

    If guide_version_number is omitted, resolution prefers:
    1. latest line version
    2. latest snapshot version
    """

    if guide_version_number is None:
        guide_version_number = await get_latest_line_version_number(
            supabase=supabase,
            guide_id=guide_id,
        )

        if guide_version_number <= 0:
            guide_version_number = await get_latest_version_number(
                supabase=supabase,
                guide_id=guide_id,
            )

    invitations = await get_invitations_for_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    reviewers = await get_external_reviewers_for_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    sessions = await get_review_sessions_for_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    lines = await get_guide_lines(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    comments = await get_comments_by_guide(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    return {
        "guide_version_number": guide_version_number,
        "invitations": invitations,
        "reviewers": reviewers,
        "sessions": sessions,
        "lines": lines,
        "comments": comments,
    }


# ============================================================
# Versioning
# ============================================================


async def save_version(
    supabase: Client,
    guide: DiscussionGuide,
    edited_by: str,
    snapshot: Optional[dict] = None,
) -> int:
    """
    Save immutable snapshot of guide.

    Returns:
        The newly created version number.
    """

    versions_res = (
        supabase.table("discussion_guide_versions")
        .select("version_number")
        .eq("guide_id", guide.id)
        .execute()
    )

    next_version = 1
    if versions_res.data:
        next_version = max(v["version_number"] for v in versions_res.data) + 1

    if snapshot is None:
        snapshot = {
            "id": guide.id,
            "title": guide.title,
            "workflow_state": guide.workflow_state.value,
            "raw_markdown": guide.raw_markdown,
            "sections": [
                {
                    "id": s.id,
                    "title": s.title,
                    "goal": s.goal,
                    "context": s.context,
                    "questions": [
                        {
                            "id": q.id,
                            "text": q.text,
                            "is_follow_up": q.is_follow_up,
                            "estimated_seconds": q.estimated_seconds,
                            "order": q_order,
                        }
                        for q_order, q in enumerate(s.questions)
                    ],
                }
                for s in guide.sections
            ],
        }

    supabase.table("discussion_guide_versions").insert(
        {
            "id": str(uuid4()),
            "guide_id": guide.id,
            "version_number": next_version,
            "snapshot": snapshot,
            "edited_by": edited_by,
            "edited_at": datetime.utcnow().isoformat(),
        }
    ).execute()

    return next_version


async def list_versions(
    supabase: Client,
    guide_id: str,
) -> List[dict]:
    res = (
        supabase.table("discussion_guide_versions")
        .select("id, version_number, snapshot, edited_by, edited_at")
        .eq("guide_id", guide_id)
        .order("version_number", desc=True)
        .execute()
    )

    return res.data


async def get_version_by_number(
    supabase: Client,
    guide_id: str,
    version_number: int,
) -> Optional[dict]:
    res = (
        supabase.table("discussion_guide_versions")
        .select("id, guide_id, version_number, snapshot, edited_by, edited_at")
        .eq("guide_id", guide_id)
        .eq("version_number", version_number)
        .execute()
    )

    if not res.data:
        return None

    return res.data[0]


# ============================================================
# Legacy Internal Comments
# ============================================================


async def add_comment(
    supabase: Client,
    guide_id: str,
    section_id: Optional[str],
    user_id: str,
    content: str,
) -> None:
    supabase.table("discussion_guide_comments").insert(
        {
            "id": str(uuid4()),
            "guide_id": guide_id,
            "section_id": section_id,
            "user_id": user_id,
            "content": content,
            "resolved": False,
            "created_at": datetime.utcnow().isoformat(),
        }
    ).execute()


async def resolve_comment(
    supabase: Client,
    comment_id: str,
) -> None:
    (
        supabase.table("discussion_guide_comments")
        .update({"resolved": True})
        .eq("id", comment_id)
        .execute()
    )


# ============================================================
# Study Binding
# ============================================================


async def study_exists(
    supabase: Client,
    study_id: str,
) -> bool:
    """
    Check whether a study exists.

    Used before mutating guide state so an invalid study_id cannot
    accidentally lock a guide into APPLIED.
    """

    res = (
        supabase.table("studies")
        .select("id")
        .eq("id", study_id)
        .execute()
    )

    return bool(res.data)


async def attach_guide_to_study(
    supabase: Client,
    guide_id: str,
    study_id: str,
) -> None:
    """
    Attach guide to study and mark applied timestamp.

    Safety:
    - verifies the study exists before update
    - verifies the update actually matched/updated a row
    """

    exists = await study_exists(
        supabase=supabase,
        study_id=study_id,
    )

    if not exists:
        raise ValueError("Study not found")

    update_res = (
        supabase.table("studies")
        .update(
            {
                "discussion_guide_id": guide_id,
                "applied_at": datetime.utcnow().isoformat(),
            }
        )
        .eq("id", study_id)
        .execute()
    )

    if not update_res.data:
        raise ValueError("Failed to attach guide to study")