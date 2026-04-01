# Discussion Guide Test Suite

This folder contains the test suite for the `discussion_guide` backend module.

The tests cover the current backend responsibilities across:

- document ingestion
- AI-assisted structuring
- guide parsing
- structural analysis
- duration estimation
- workflow transitions
- API behavior
- review flow foundations
- versioning and diff foundations
- smoke-level end-to-end validation

The test runner used is **pytest**.

Official documentation: https://docs.pytest.org/en/stable/

---

# Purpose of This Test Suite

The goal of this suite is to protect the Discussion Guide backend against regressions while the module evolves from a simple guide parser into a review-aware research workflow system.

At this stage, the suite is intended to validate:

```text
Upload / import discussion guide
↓
Document ingestion
↓
AI-assisted normalization
↓
Guide parsing
↓
Guide analysis
↓
Duration estimation
↓
Guide line generation
↓
Reviewer invitation
↓
Review session flow
↓
Line comments
↓
Creator-side review summary
↓
Versioning / diff foundation
```

---

# Directory Structure

```text
tests/
│
├── README.md
├── conftest.py
├── __init__.py
│
├── test_pdf_loader.py
├── test_docx_loader.py
├── test_ai_structurer.py
├── test_parser.py
├── test_analyzer.py
├── test_duration_estimator.py
├── test_estimator.py
├── test_workflow.py
├── test_discussion_guide_api.py
│
├── test_line_anchor.py
├── test_invitation_service.py
├── test_review_service.py
├── test_comment_service.py
├── test_review_api.py
├── test_review_smoke.py
│
├── test_version_service.py
└── test_diff_engine.py
```

---

# Test Groups

## 1. Document Ingestion Tests

Files:

```text
test_pdf_loader.py
test_docx_loader.py
```

These tests validate the ingestion layer.

Covered behavior:

- PDF text extraction
- DOCX text extraction
- raw text loading
- invalid or unsupported input handling

Validated pipeline:

```text
UploadFile
↓
DocumentLoader
↓
Extracted raw text
```

These tests focus on loader correctness, not on AI or persistence.

---

## 2. AI Structuring Tests

File:

```text
test_ai_structurer.py
```

These tests validate the AI normalization layer.

Covered behavior:

- prompt output handling
- normalized markdown structure
- empty input protection
- failure handling for invalid AI responses

Important:

These tests should mock the AI boundary. They must not depend on a real external API call.

Validated pipeline:

```text
Raw text
↓
AI structurer
↓
Normalized markdown
```

---

## 3. Parsing Tests

Files:

```text
test_parser.py
test_line_anchor.py
```

These tests validate the transformation from normalized guide text into internal domain structures.

Covered behavior:

- section extraction
- goal extraction
- context extraction
- question detection
- follow-up detection
- line generation for reviewable guide lines
- stable line ordering
- stable anchor generation

Validated pipeline:

```text
Normalized markdown
↓
Discussion guide parser
↓
DiscussionGuide
   ├── Sections
   ├── Questions
   └── GuideLines
```

These tests are critical because line-addressable review depends on parser stability.

---

## 4. Structural Analysis Tests

File:

```text
test_analyzer.py
```

These tests validate the structural analysis layer.

Covered behavior:

- total question counting
- follow-up counting
- missing goal detection
- too many questions warnings
- overall guide warning generation

This layer is deterministic and rule-based.

---

## 5. Duration Estimation Tests

Files:

```text
test_duration_estimator.py
test_estimator.py
```

These tests validate interview timing estimation.

Covered behavior:

- time estimation from questions
- duration growth as questions increase
- section overhead
- empty guide handling
- warning threshold behavior

Validated pipeline:

```text
Guide structure
↓
Duration estimator
↓
Estimated interview duration
```

---

## 6. Workflow / Lifecycle Tests

File:

```text
test_workflow.py
```

These tests validate guide lifecycle state transitions.

States covered:

```text
DRAFT
↓
IN_REVIEW
↓
APPROVED
↓
APPLIED
```

Covered behavior:

- valid transitions succeed
- invalid transitions fail
- editing restrictions are enforced
- lifecycle behavior remains deterministic

---

## 7. API Tests

Files:

```text
test_discussion_guide_api.py
test_review_api.py
```

These tests validate HTTP-layer behavior for both the guide domain and the review domain.

Examples of covered endpoints:

```text
POST /discussion-guides
GET  /discussion-guides/{id}
PUT  /discussion-guides/{id}
POST /discussion-guides/{id}/preview
POST /discussion-guides/{id}/approve
POST /discussion-guides/{id}/apply
POST /discussion-guides/import

POST /discussion-guides/{guide_id}/review-invitations
GET  /discussion-guides/{guide_id}/reviews
POST /discussion-guides/review-access
GET  /discussion-guides/review-sessions/{session_id}
POST /discussion-guides/review-sessions/{session_id}/comments
GET  /discussion-guides/review-sessions/{session_id}/comments
POST /discussion-guides/review-sessions/{session_id}/submit
GET  /discussion-guides/{guide_id}/review-comments
GET  /discussion-guides/{guide_id}/review-summary
```

These tests ensure correct request validation, status codes, and response mapping.

---

## 8. Review Domain Tests

Files:

```text
test_invitation_service.py
test_review_service.py
test_comment_service.py
```

These tests validate the external review flow.

Covered behavior:

- secure invitation creation
- token validation behavior
- review session open/resume logic
- reviewer identity validation
- terms acceptance requirements
- comment creation rules
- invalid session / invalid line rejection

Validated flow:

```text
Invite reviewer
↓
Open review session
↓
Comment on guide lines
↓
Resume / submit review
```

---

## 9. Versioning and Diff Tests

Files:

```text
test_version_service.py
test_diff_engine.py
```

These tests validate the versioning foundation and structural diff logic.

Covered behavior:

- guide snapshot creation
- snapshot restore
- comparison between two versions
- added / removed / modified sections
- added / removed / modified questions
- added / removed / modified lines

This is the foundation for future stale-review detection.

---

## 10. Smoke Test

File:

```text
test_review_smoke.py
```

This is the compact happy-path integration-style test.

It validates the main backend wiring across the external review flow:

```text
Create/import guide
↓
Build guide lines
↓
Invite reviewer
↓
Open review session with token + email + name
↓
Add line comment
↓
Submit review
↓
Creator fetches review summary
```

Important characteristics:

- mocks heavy ingestion and AI dependencies
- focuses on cross-layer wiring
- is intended to be fast and reliable
- should be used after merges to catch broken integration

This is not a replacement for unit tests. It is a compact integration safety check.

---

# Running the Tests

## Run all Discussion Guide tests

From the project root:

```bash
pytest src/convo_backend/discussion_guide/tests -v
```

---

## Run tests from inside the test folder

If you are already inside:

```text
src/convo_backend/discussion_guide/tests
```

run:

```bash
pytest -v
```

---

## Run one specific test file

Examples:

```bash
pytest src/convo_backend/discussion_guide/tests/test_parser.py -v
pytest src/convo_backend/discussion_guide/tests/test_pdf_loader.py -v
pytest src/convo_backend/discussion_guide/tests/test_review_smoke.py -v
```

---

## Run one specific test function

Example:

```bash
pytest src/convo_backend/discussion_guide/tests/test_parser.py::test_parser_creates_discussion_guide -v
```

---

## Run only the review-related tests

```bash
pytest \
src/convo_backend/discussion_guide/tests/test_line_anchor.py \
src/convo_backend/discussion_guide/tests/test_invitation_service.py \
src/convo_backend/discussion_guide/tests/test_review_service.py \
src/convo_backend/discussion_guide/tests/test_comment_service.py \
src/convo_backend/discussion_guide/tests/test_review_api.py \
src/convo_backend/discussion_guide/tests/test_review_smoke.py \
-v
```

---

## Run only versioning tests

```bash
pytest \
src/convo_backend/discussion_guide/tests/test_diff_engine.py \
src/convo_backend/discussion_guide/tests/test_version_service.py \
-v
```

---

## Run only the smoke test

```bash
pytest src/convo_backend/discussion_guide/tests/test_review_smoke.py -v
```

---

# Expected Output

A successful run should end with output similar to:

```text
============================= test session starts =============================
collected XX items

...

============================== XX passed in 2.10s ==============================
```

The exact test count will grow as the module expands.

A passing run means the tested layer is functioning as expected for the currently covered scenarios.

---

# What a Passing Suite Means

If the suite passes, it gives confidence that:

- document ingestion works
- AI structuring boundaries are stable
- parsing is functioning
- guide analysis works
- duration estimation behaves correctly
- workflow rules are enforced
- API endpoints are wired correctly
- invitation and review flows are operational
- line comments are functioning
- creator review summaries are retrievable
- version snapshots and diff logic are working
- the smoke-level happy path is intact

It does not mean the system is fully production-verified. It means the covered backend behavior remains stable under the tested scenarios.

---

# Common Failures

## 1. Import errors

If you see:

```text
ModuleNotFoundError
```

run tests from the project root:

```bash
pytest src/convo_backend/discussion_guide/tests -v
```

This ensures the package imports resolve correctly.

---

## 2. Missing dependencies

Install the required test dependencies in the active virtual environment.

Typical packages:

```bash
pip install pytest pytest-asyncio python-docx pdfminer.six
```

Depending on your local setup, additional project dependencies may also be required.

---

## 3. Async test failures

If async tests fail, make sure async pytest support is installed:

```bash
pip install pytest-asyncio
```

Also confirm your pytest configuration supports async execution.

---

## 4. AI-dependent tests failing

AI structuring tests should mock the AI call boundary.

If a test tries to call the real API, fix the mocking rather than relying on network access.

---

## 5. Smoke test instability

The smoke test should mock:

- file ingestion complexity
- AI normalization
- AI extraction
- persistence where needed

If it becomes slow or flaky, reduce external dependencies and keep it focused on the service wiring.

---

# Test Design Notes

This suite intentionally mixes several test levels:

- unit tests for pure logic
- service tests for orchestration
- API tests for route contracts
- a smoke test for end-to-end happy-path validation

That split is useful because the Discussion Guide module now spans:

- parsing
- orchestration
- review flow
- versioning
- API exposure

A single test style is not enough to cover all of those safely.

---

# Recommended Local Workflow

Recommended order when developing:

## 1. Run the focused test file for the module you changed

Example:

```bash
pytest src/convo_backend/discussion_guide/tests/test_comment_service.py -v
```

## 2. Run the related smoke or API test

Example:

```bash
pytest src/convo_backend/discussion_guide/tests/test_review_smoke.py -v
```

## 3. Run the full discussion guide suite before opening the PR

```bash
pytest src/convo_backend/discussion_guide/tests -v
```

This keeps local iteration fast while still protecting the broader module before merge.

---

# Future Testing Improvements

Potential next improvements include:

```text
deeper repository integration tests
real database-backed review flow tests
full route coverage for every review endpoint
stale-review/version comparison service tests
large guide stress tests
prompt regression tests
real uploaded document fixtures
```

Possible future full-pipeline validation:

```text
Upload real guide
↓
Run ingestion
↓
Run AI normalization
↓
Parse guide
↓
Build guide lines
↓
Invite reviewer
↓
Submit review
↓
Compare versions after edits
```

That would validate more of the production path, but it should be added carefully to avoid making the suite slow or brittle.

---

# Bottom Line

This test suite exists to protect the backend contract of the Discussion Guide module while the product expands from guide parsing into a collaborative external review workflow.

Use the smoke test to catch broken wiring.
Use the focused unit tests to validate logic.
Use the full suite before merging.
