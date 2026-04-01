"""
discussion_guide.routes
=======================

FastAPI router for Discussion Guide feature.

Responsibilities:
- Define HTTP endpoints
- Validate input
- Call service layer
- Map domain exceptions to HTTP responses

This file contains NO business logic.
All orchestration is delegated to service.py.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from pydantic import BaseModel, EmailStr
from supabase import Client

from convo_backend.core.dependencies import get_supabase_client
from convo_backend.discussion_guide.service import (
    create_guide,
    get_guide,
    get_guide_lines,
    update_guide,
    preview_extraction,
    approve_guide_only,
    apply_approved_guide,
    import_guide_and_build_lines,
    invite_reviewer,
    list_reviewers_for_creator,
    open_review_session_from_token,
    submit_review_session,
    add_line_comment,
    list_comments_for_creator,
    list_comments_for_reviewer,
    get_review_dashboard,
    get_review_session_state,
)
from convo_backend.discussion_guide.lifecycle import WorkflowTransitionError
from convo_backend.discussion_guide.schemas import (
    DiscussionGuideResponse,
    DiscussionGuideDraftResponse,
    GuideLinesResponse,
    PreviewResponse,
    ReviewInvitationResponse,
    ReviewInvitationListResponse,
    ReviewAccessResponse,
    ReviewSessionResponse,
    ReviewSessionStateResponse,
    GuideLineCommentResponse,
    ReviewSessionCommentsResponse,
    CreatorCommentsSummaryResponse,
    GuideReviewSummaryResponse,
    map_guide,
    map_guide_draft,
    map_guide_lines,
    map_analysis,
    map_duration,
    map_interview_plan,
    map_review_invitation,
    map_review_invitation_list,
    map_review_access_response,
    map_review_session,
    map_review_session_state,
    map_guide_line_comment,
    map_review_session_comments,
    map_creator_comments_summary,
    map_guide_review_summary,
)

router = APIRouter(
    prefix="/discussion-guides",
    tags=["Discussion Guide"],
)

# ============================================================
# Upload validation
# ============================================================

ALLOWED_EXTENSIONS = {"pdf", "docx", "txt"}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


async def validate_upload(file: UploadFile) -> None:
    """
    Validate uploaded discussion guide file.
    """

    if not file.filename:
        raise HTTPException(status_code=400, detail="File must have a name.")

    extension = file.filename.split(".")[-1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file type. Allowed: pdf, docx, txt",
        )

    contents = await file.read()

    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="File exceeds 10MB limit.",
        )

    await file.seek(0)


# ============================================================
# Request schemas
# ============================================================

class CreateGuideRequest(BaseModel):
    title: str


class UpdateGuideRequest(BaseModel):
    title: str


class ApproveRequest(BaseModel):
    approved_by: str


class ApplyRequest(BaseModel):
    study_id: str


class CreateReviewInvitationRequest(BaseModel):
    email: EmailStr
    invited_by: str
    expires_in_days: int = 14


class ReviewAccessRequest(BaseModel):
    token: str
    name: str
    email: EmailStr
    agreed_terms: bool


class CreateLineCommentRequest(BaseModel):
    line_id: str
    comment_text: str


# ============================================================
# Import endpoint
# ============================================================

@router.post("/import", response_model=DiscussionGuideDraftResponse)
async def import_discussion_guide(
    title: str,
    file: UploadFile = File(...),
    supabase: Client = Depends(get_supabase_client),
):
    """
    Import an existing discussion guide file and return
    the generated draft plus reviewable guide lines.
    """

    await validate_upload(file)

    try:
        guide, lines = await import_guide_and_build_lines(
            supabase=supabase,
            file=file,
            title=title,
        )

        return map_guide_draft(guide, lines)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============================================================
# Creator-side review endpoints
# ============================================================

@router.post(
    "/{guide_id}/review-invitations",
    response_model=ReviewInvitationResponse,
)
async def create_review_invitation(
    guide_id: str,
    payload: CreateReviewInvitationRequest,
    supabase: Client = Depends(get_supabase_client),
):
    """
    Invite one external reviewer to review a discussion guide.
    """

    try:
        invitation, raw_token = await invite_reviewer(
            supabase=supabase,
            guide_id=guide_id,
            email=payload.email,
            invited_by=payload.invited_by,
            expires_in_days=payload.expires_in_days,
        )

        return map_review_invitation(
            invitation=invitation,
            review_token=raw_token,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/{guide_id}/reviews",
    response_model=ReviewInvitationListResponse,
)
async def list_review_invitations(
    guide_id: str,
    guide_version_number: Optional[int] = Query(default=None),
    supabase: Client = Depends(get_supabase_client),
):
    """
    Return all invited reviewers and invitation statuses for a guide.

    Optional:
    - guide_version_number lets the creator inspect a specific review cycle
    """

    try:
        invitations = await list_reviewers_for_creator(
            supabase=supabase,
            guide_id=guide_id,
            guide_version_number=guide_version_number,
        )

        effective_version = (
            guide_version_number
            if guide_version_number is not None
            else (invitations[0].guide_version_number if invitations else None)
        )

        return map_review_invitation_list(
            guide_id=guide_id,
            guide_version_number=effective_version,
            invitations=invitations,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/{guide_id}/review-comments",
    response_model=CreatorCommentsSummaryResponse,
)
async def get_creator_comments_summary(
    guide_id: str,
    guide_version_number: Optional[int] = Query(default=None),
    supabase: Client = Depends(get_supabase_client),
):
    """
    Return creator-facing grouped comments for one guide version.

    This supports:
    - comments by line
    - comments by reviewer
    - raw comment list
    """

    try:
        summary = await list_comments_for_creator(
            supabase=supabase,
            guide_id=guide_id,
            guide_version_number=guide_version_number,
        )

        return map_creator_comments_summary(summary)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/{guide_id}/review-summary",
    response_model=GuideReviewSummaryResponse,
)
async def get_guide_review_summary(
    guide_id: str,
    guide_version_number: Optional[int] = Query(default=None),
    supabase: Client = Depends(get_supabase_client),
):
    """
    Return creator-side review dashboard data.

    This endpoint supports:
    - invited reviewer list
    - review statuses
    - comment counts per line
    - reviewer names linked to comments
    - version-scoped review cycles
    """

    try:
        summary = await get_review_dashboard(
            supabase=supabase,
            guide_id=guide_id,
            guide_version_number=guide_version_number,
        )

        return map_guide_review_summary(summary)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============================================================
# Reviewer-side endpoints
# ============================================================

@router.post("/review-access", response_model=ReviewAccessResponse)
async def review_access(
    payload: ReviewAccessRequest,
    supabase: Client = Depends(get_supabase_client),
):
    """
    Validate external reviewer access using:
    - token
    - name
    - email
    - terms acceptance

    Returns:
    - invitation
    - reviewer
    - review session
    - guide lines
    """

    try:
        invitation, reviewer, session, lines = await open_review_session_from_token(
            supabase=supabase,
            token=payload.token,
            name=payload.name,
            email=payload.email,
            agreed_terms=payload.agreed_terms,
        )

        return map_review_access_response(
            invitation=invitation,
            reviewer=reviewer,
            session=session,
            lines=lines,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/review-sessions/{session_id}",
    response_model=ReviewSessionStateResponse,
)
async def get_review_session_endpoint(
    session_id: str,
    supabase: Client = Depends(get_supabase_client),
):
    """
    Resume an in-progress review session.

    Returns:
    - session metadata
    - guide lines for the SAME version as the session
    - the reviewer's existing comments
    """

    try:
        session_state = await get_review_session_state(
            supabase=supabase,
            session_id=session_id,
        )

        return map_review_session_state(session_state)

    except ValueError as e:
        if str(e) == "Review session not found":
            raise HTTPException(status_code=404, detail=str(e))
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/review-sessions/{session_id}/comments",
    response_model=GuideLineCommentResponse,
)
async def create_line_comment(
    session_id: str,
    payload: CreateLineCommentRequest,
    supabase: Client = Depends(get_supabase_client),
):
    """
    Add one comment to one guide line for an active reviewer session.
    """

    try:
        comment = await add_line_comment(
            supabase=supabase,
            session_id=session_id,
            line_id=payload.line_id,
            comment_text=payload.comment_text,
        )

        return map_guide_line_comment(comment)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get(
    "/review-sessions/{session_id}/comments",
    response_model=ReviewSessionCommentsResponse,
)
async def get_reviewer_comments(
    session_id: str,
    supabase: Client = Depends(get_supabase_client),
):
    """
    Return all comments for one reviewer session.
    """

    try:
        comments = await list_comments_for_reviewer(
            supabase=supabase,
            review_session_id=session_id,
        )

        return map_review_session_comments(
            review_session_id=session_id,
            comments=comments,
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post(
    "/review-sessions/{session_id}/submit",
    response_model=ReviewSessionResponse,
)
async def submit_review_session_endpoint(
    session_id: str,
    supabase: Client = Depends(get_supabase_client),
):
    """
    Mark a review session as submitted.
    """

    try:
        session = await submit_review_session(
            supabase=supabase,
            session_id=session_id,
        )

        return map_review_session(session)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ============================================================
# Standard discussion guide endpoints
# ============================================================

@router.post("")
async def create_discussion_guide(
    payload: CreateGuideRequest,
    supabase: Client = Depends(get_supabase_client),
):
    guide = await create_guide(
        supabase=supabase,
        title=payload.title,
    )

    return {"id": guide.id}


@router.get("/{guide_id}", response_model=DiscussionGuideResponse)
async def get_discussion_guide(
    guide_id: str,
    supabase: Client = Depends(get_supabase_client),
):
    guide = await get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise HTTPException(status_code=404, detail="Guide not found")

    return map_guide(guide)


@router.get("/{guide_id}/lines", response_model=GuideLinesResponse)
async def get_discussion_guide_lines(
    guide_id: str,
    guide_version_number: Optional[int] = Query(default=None),
    supabase: Client = Depends(get_supabase_client),
):
    guide = await get_guide(
        supabase=supabase,
        guide_id=guide_id,
    )

    if not guide:
        raise HTTPException(status_code=404, detail="Guide not found")

    lines = await get_guide_lines(
        supabase=supabase,
        guide_id=guide_id,
        guide_version_number=guide_version_number,
    )

    effective_version = (
        guide_version_number
        if guide_version_number is not None
        else (lines[0].guide_version_number if lines else None)
    )

    return map_guide_lines(
        guide_id=guide_id,
        guide_version_number=effective_version,
        lines=lines,
    )


@router.put("/{guide_id}")
async def update_discussion_guide(
    guide_id: str,
    payload: UpdateGuideRequest,
    supabase: Client = Depends(get_supabase_client),
):
    try:
        await update_guide(
            supabase=supabase,
            guide_id=guide_id,
            title=payload.title,
        )

        return {"status": "updated"}

    except WorkflowTransitionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{guide_id}/preview", response_model=PreviewResponse)
async def preview_discussion_guide(
    guide_id: str,
    supabase: Client = Depends(get_supabase_client),
):
    try:
        result = await preview_extraction(
            supabase=supabase,
            guide_id=guide_id,
        )

        return PreviewResponse(
            analysis=map_analysis(result["analysis"]),
            duration=map_duration(result["duration"]),
            interview_plan=map_interview_plan(result["interview_plan"]),
        )

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{guide_id}/approve")
async def approve_guide_endpoint(
    guide_id: str,
    payload: ApproveRequest,
    supabase: Client = Depends(get_supabase_client),
):
    try:
        await approve_guide_only(
            supabase=supabase,
            guide_id=guide_id,
            approved_by=payload.approved_by,
        )

        return {"status": "approved"}

    except WorkflowTransitionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{guide_id}/apply")
async def apply_guide_endpoint(
    guide_id: str,
    payload: ApplyRequest,
    supabase: Client = Depends(get_supabase_client),
):
    try:
        await apply_approved_guide(
            supabase=supabase,
            guide_id=guide_id,
            study_id=payload.study_id,
        )

        return {"status": "applied"}

    except WorkflowTransitionError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))