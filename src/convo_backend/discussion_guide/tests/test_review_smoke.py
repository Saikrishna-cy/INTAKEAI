"""
tests.test_review_smoke
=======================

Smoke test for the end-to-end Discussion Guide review flow.

Purpose:
- Validate the happy path wiring across service-layer flows
- Catch broken integration between:
    guide import/build
    line generation
    reviewer invitation
    review session open
    line comment creation
    review submission
    creator review summary

Notes:
- This is intentionally compact
- Heavy dependencies such as AI and file parsing are mocked
- Persistence is mocked in-memory to keep the test reliable
"""

from __future__ import annotations

from datetime import datetime
import io
import pytest

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideLine,
    GuideLineComment,
    ReviewInvitation,
    ReviewStatus,
    ExternalReviewer,
    ReviewSession,
)
from convo_backend.discussion_guide.service import (
    import_guide_and_build_lines,
    invite_reviewer,
    open_review_session_from_token,
    add_line_comment,
    submit_review_session,
    get_review_dashboard,
)


class DummyUploadFile:
    def __init__(self, filename: str, content: bytes):
        self.filename = filename
        self._buffer = io.BytesIO(content)

    async def read(self) -> bytes:
        return self._buffer.read()

    async def seek(self, offset: int) -> None:
        self._buffer.seek(offset)


class InMemoryStore:
    def __init__(self):
        self.guides: dict[str, DiscussionGuide] = {}
        self.lines_by_guide_and_version: dict[tuple[str, int], list[GuideLine]] = {}
        self.invitations: dict[str, ReviewInvitation] = {}
        self.reviewers: dict[str, ExternalReviewer] = {}
        self.sessions: dict[str, ReviewSession] = {}
        self.comments: dict[str, GuideLineComment] = {}
        self.version_numbers: dict[str, int] = {}


@pytest.mark.asyncio
async def test_full_review_flow_smoke(monkeypatch):
    store = InMemoryStore()

    async def mock_loader_load(file):
        return "Raw uploaded guide text"

    def mock_layout_parse(raw_text):
        class StructuredDoc:
            paragraphs = [
                "## Introduction",
                "Goal: Understand first impressions",
                "Context: User has recently tried the product",
                "What was your first impression?",
                "Why?",
            ]
        return StructuredDoc()

    def mock_cleaner_clean(structured_doc):
        return structured_doc

    async def mock_enhance_structure(text):
        return """
## Introduction
Goal: Understand first impressions
Context: User has recently tried the product

What was your first impression?
Why?
""".strip()

    async def mock_extract_structure(markdown):
        return {
            "sections": [
                {
                    "title": "Introduction",
                    "goal": "Understand first impressions",
                    "context": "User has recently tried the product",
                    "questions": [
                        {"text": "What was your first impression?"},
                        {"text": "Why?"},
                    ],
                }
            ]
        }

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.loader.load",
        mock_loader_load,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.layout_parser.parse",
        mock_layout_parse,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.cleaner.clean",
        mock_cleaner_clean,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.enhance_structure",
        mock_enhance_structure,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.extract_structure",
        mock_extract_structure,
    )

    async def mock_repo_create_guide(supabase, title, raw_markdown=None):
        guide = DiscussionGuide(title=title, raw_markdown=raw_markdown)
        store.guides[guide.id] = guide
        return guide

    async def mock_repo_update_guide(supabase, guide):
        store.guides[guide.id] = guide

    async def mock_repo_get_guide(supabase, guide_id):
        return store.guides.get(guide_id)

    async def mock_save_version(supabase, guide, edited_by, snapshot=None):
        current = store.version_numbers.get(guide.id, 0) + 1
        store.version_numbers[guide.id] = current
        return current

    async def mock_repo_get_latest_line_version_number(supabase, guide_id):
        return store.version_numbers.get(guide_id, 0)

    async def mock_repo_get_latest_version_number(supabase, guide_id):
        return store.version_numbers.get(guide_id, 0)

    async def mock_repo_save_guide_lines(supabase, guide_id, guide_version_number, lines):
        store.lines_by_guide_and_version[(guide_id, guide_version_number)] = list(lines)

    async def mock_repo_get_guide_lines(supabase, guide_id, guide_version_number=None):
        if guide_version_number is None:
            guide_version_number = store.version_numbers.get(guide_id, 0)
        return store.lines_by_guide_and_version.get((guide_id, guide_version_number), [])

    async def mock_repo_get_line_by_id(supabase, line_id):
        for lines in store.lines_by_guide_and_version.values():
            for line in lines:
                if line.id == line_id:
                    return line
        return None

    async def mock_repo_create_review_invitation(supabase, invitation):
        store.invitations[invitation.id] = invitation
        return invitation

    async def mock_repo_get_invitation_by_token_hash(supabase, token_hash):
        for invitation in store.invitations.values():
            if invitation.token_hash == token_hash:
                return invitation
        return None

    async def mock_repo_get_invitations_for_guide(supabase, guide_id, guide_version_number=None):
        return [
            invitation
            for invitation in store.invitations.values()
            if invitation.guide_id == guide_id
            and (
                guide_version_number is None
                or invitation.guide_version_number == guide_version_number
            )
        ]

    async def mock_repo_update_invitation_status(supabase, invitation_id, status):
        invitation = store.invitations[invitation_id]
        invitation.status = status
        store.invitations[invitation_id] = invitation

    async def mock_repo_create_or_get_external_reviewer(supabase, reviewer):
        for existing in store.reviewers.values():
            if (
                existing.guide_id == reviewer.guide_id
                and existing.guide_version_number == reviewer.guide_version_number
                and existing.invitation_id == reviewer.invitation_id
                and existing.email == reviewer.email
                and existing.name == reviewer.name
            ):
                return existing

        store.reviewers[reviewer.id] = reviewer
        return reviewer

    async def mock_repo_create_or_resume_review_session(supabase, session):
        for existing in store.sessions.values():
            if (
                existing.guide_id == session.guide_id
                and existing.guide_version_number == session.guide_version_number
                and existing.reviewer_id == session.reviewer_id
            ):
                existing.last_seen_at = datetime.utcnow()
                store.sessions[existing.id] = existing
                return existing

        session.last_seen_at = datetime.utcnow()
        store.sessions[session.id] = session
        return session

    async def mock_repo_get_review_session(supabase, session_id):
        return store.sessions.get(session_id)

    async def mock_repo_submit_review_session(supabase, session_id):
        session = store.sessions.get(session_id)
        if not session:
            return None

        session.status = ReviewStatus.SUBMITTED
        session.submitted_at = datetime.utcnow()
        session.last_seen_at = session.submitted_at
        store.sessions[session.id] = session
        return session

    async def mock_repo_create_line_comment(supabase, comment):
        store.comments[comment.id] = comment
        return comment

    async def mock_repo_get_comments_by_guide(supabase, guide_id, guide_version_number=None):
        return [
            comment
            for comment in store.comments.values()
            if comment.guide_id == guide_id
            and (
                guide_version_number is None
                or comment.guide_version_number == guide_version_number
            )
        ]

    async def mock_repo_get_comments_by_review_session(supabase, review_session_id):
        return [
            comment
            for comment in store.comments.values()
            if comment.review_session_id == review_session_id
        ]

    async def mock_repo_get_review_summary_for_guide(supabase, guide_id, guide_version_number=None):
        if guide_version_number is None:
            guide_version_number = store.version_numbers.get(guide_id, 0)

        invitations = [
            invitation
            for invitation in store.invitations.values()
            if invitation.guide_id == guide_id
            and invitation.guide_version_number == guide_version_number
        ]
        reviewers = [
            reviewer
            for reviewer in store.reviewers.values()
            if reviewer.guide_id == guide_id
            and reviewer.guide_version_number == guide_version_number
        ]
        sessions = [
            session
            for session in store.sessions.values()
            if session.guide_id == guide_id
            and session.guide_version_number == guide_version_number
        ]
        lines = store.lines_by_guide_and_version.get((guide_id, guide_version_number), [])
        comments = [
            comment
            for comment in store.comments.values()
            if comment.guide_id == guide_id
            and comment.guide_version_number == guide_version_number
        ]

        return {
            "guide_version_number": guide_version_number,
            "invitations": invitations,
            "reviewers": reviewers,
            "sessions": sessions,
            "lines": lines,
            "comments": comments,
        }

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_guide",
        mock_repo_create_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_update_guide",
        mock_repo_update_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_guide",
        mock_repo_get_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.save_version",
        mock_save_version,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_latest_line_version_number",
        mock_repo_get_latest_line_version_number,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_latest_version_number",
        mock_repo_get_latest_version_number,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_save_guide_lines",
        mock_repo_save_guide_lines,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_guide_lines",
        mock_repo_get_guide_lines,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_line_by_id",
        mock_repo_get_line_by_id,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_review_invitation",
        mock_repo_create_review_invitation,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_invitation_by_token_hash",
        mock_repo_get_invitation_by_token_hash,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_invitations_for_guide",
        mock_repo_get_invitations_for_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_update_invitation_status",
        mock_repo_update_invitation_status,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_or_get_external_reviewer",
        mock_repo_create_or_get_external_reviewer,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_or_resume_review_session",
        mock_repo_create_or_resume_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_review_session",
        mock_repo_get_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_submit_review_session",
        mock_repo_submit_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_line_comment",
        mock_repo_create_line_comment,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_comments_by_guide",
        mock_repo_get_comments_by_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_comments_by_review_session",
        mock_repo_get_comments_by_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_review_summary_for_guide",
        mock_repo_get_review_summary_for_guide,
    )

    dummy_file = DummyUploadFile(
        filename="guide.docx",
        content=b"dummy file content",
    )

    supabase = object()

    guide, lines = await import_guide_and_build_lines(
        supabase=supabase,
        file=dummy_file,
        title="Imported Discussion Guide",
    )

    assert guide is not None
    assert guide.title == "Imported Discussion Guide"
    assert len(guide.sections) == 1
    assert len(lines) > 0
    assert guide.id in store.guides
    assert (guide.id, 1) in store.lines_by_guide_and_version

    invitation, raw_token = await invite_reviewer(
        supabase=supabase,
        guide_id=guide.id,
        email="reviewer@example.com",
        invited_by="thaer",
        expires_in_days=14,
    )

    assert invitation.guide_id == guide.id
    assert invitation.guide_version_number == 1
    assert invitation.email == "reviewer@example.com"
    assert invitation.status == ReviewStatus.INVITED
    assert raw_token

    returned_invitation, reviewer, session, review_lines = await open_review_session_from_token(
        supabase=supabase,
        token=raw_token,
        name="John Reviewer",
        email="reviewer@example.com",
        agreed_terms=True,
    )

    assert returned_invitation.id == invitation.id
    assert reviewer.name == "John Reviewer"
    assert reviewer.email == "reviewer@example.com"
    assert reviewer.guide_version_number == 1
    assert session.status == ReviewStatus.IN_PROGRESS
    assert session.guide_version_number == 1
    assert len(review_lines) == len(lines)

    target_line = review_lines[0]

    comment = await add_line_comment(
        supabase=supabase,
        session_id=session.id,
        line_id=target_line.id,
        comment_text="This question should be more specific.",
    )

    assert comment.guide_id == guide.id
    assert comment.guide_version_number == 1
    assert comment.review_session_id == session.id
    assert comment.line_id == target_line.id
    assert comment.comment_text == "This question should be more specific."

    submitted_session = await submit_review_session(
        supabase=supabase,
        session_id=session.id,
    )

    assert submitted_session.status == ReviewStatus.SUBMITTED
    assert submitted_session.submitted_at is not None

    dashboard = await get_review_dashboard(
        supabase=supabase,
        guide_id=guide.id,
    )

    assert dashboard["guide_id"] == guide.id
    assert dashboard["guide_version_number"] == 1
    assert dashboard["review_analysis"].total_reviewers == 1
    assert dashboard["review_analysis"].submitted_reviews == 1
    assert len(dashboard["reviewers"]) == 1
    assert len(dashboard["line_comment_counts"]) == len(lines)

    commented_line_entry = next(
        line for line in dashboard["line_comment_counts"]
        if line["line_id"] == target_line.id
    )

    assert commented_line_entry["comment_count"] == 1
    assert "John Reviewer" in commented_line_entry["reviewer_names"]