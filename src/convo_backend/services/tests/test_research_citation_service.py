from __future__ import annotations

from dataclasses import dataclass, field

from convo_backend.services.research_citation_service import ResearchCitationService


@dataclass
class SourceUnit:
    source_id: str
    dataset_id: str
    study_id: str
    account_id: str | None
    response_id: str | None
    source_type: str
    quote: str
    full_text: str
    project_id: str | None = None
    source_url: str | None = None
    video_start_time: float | None = None
    video_end_time: float | None = None
    language: str | None = None
    study_title: str | None = None
    score: float = 0.0
    metadata: dict = field(default_factory=dict)


def test_build_citations_assigns_stable_ids() -> None:
    service = ResearchCitationService()

    sources = [
        SourceUnit(
            source_id="s1",
            dataset_id="study_001",
            study_id="study_001",
            account_id="account_001",
            response_id="r1",
            source_type="transcript",
            quote="First quote",
            full_text="First quote full text",
        ),
        SourceUnit(
            source_id="s2",
            dataset_id="study_002",
            study_id="study_002",
            account_id="account_001",
            response_id="r2",
            source_type="transcript",
            quote="Second quote",
            full_text="Second quote full text",
        ),
    ]

    citations = service.build_citations(sources)
    assert [citation.citation_id for citation in citations] == [1, 2]


def test_build_citations_includes_clip_compatible_metadata() -> None:
    service = ResearchCitationService()

    source = SourceUnit(
        source_id="s1",
        dataset_id="study_001",
        study_id="study_001",
        account_id="account_001",
        response_id="response_001",
        source_type="transcript",
        quote="Users struggled with onboarding.",
        full_text="Users struggled with onboarding and setup.",
        project_id="project_001",
        source_url="https://example.com/video.mp4",
        video_start_time=12.0,
        video_end_time=18.0,
        language="en",
        study_title="Study One",
        score=0.82,
        metadata={"transcript_shape": "utterances"},
    )

    citation = service.build_single_citation(source=source, citation_id=7)

    assert citation.citation_id == 7
    assert citation.response_id == "response_001"
    assert citation.source_url == "https://example.com/video.mp4"
    assert citation.video_start_time == 12.0
    assert citation.video_end_time == 18.0
    assert citation.source_metadata["citation_id"] == 7
    assert citation.source_metadata["dataset_id"] == "study_001"
    assert citation.source_metadata["study_id"] == "study_001"
    assert citation.source_metadata["response_id"] == "response_001"
    assert citation.source_metadata["original_video_start"] == 12.0
    assert citation.source_metadata["original_video_end"] == 18.0
    assert citation.source_metadata["transcript_shape"] == "utterances"


def test_build_citations_maps_multi_study_provenance_correctly() -> None:
    service = ResearchCitationService()

    sources = [
        SourceUnit(
            source_id="s1",
            dataset_id="study_001",
            study_id="study_001",
            account_id="account_001",
            response_id="r1",
            source_type="transcript",
            quote="Study one quote",
            full_text="Study one full text",
            project_id="project_001",
        ),
        SourceUnit(
            source_id="s2",
            dataset_id="study_002",
            study_id="study_002",
            account_id="account_001",
            response_id="r2",
            source_type="transcript",
            quote="Study two quote",
            full_text="Study two full text",
            project_id="project_002",
        ),
    ]

    citations = service.build_citations(sources)

    assert citations[0].dataset_id == "study_001"
    assert citations[0].study_id == "study_001"
    assert citations[0].project_id == "project_001"

    assert citations[1].dataset_id == "study_002"
    assert citations[1].study_id == "study_002"
    assert citations[1].project_id == "project_002"