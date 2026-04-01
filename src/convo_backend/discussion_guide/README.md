# 📘 Convo Discussion Guide Domain (Backend)

---

## Overview

The **Discussion Guide Domain** is a workflow-safe, versioned backend system for creating, reviewing, and deploying research discussion guides.

It supports:

- Structured guide authoring
- AI-assisted ingestion and parsing
- Interview plan extraction
- Workflow state enforcement
- External reviewer collaboration
- Line-level commenting
- Versioning and study binding

The system is designed for **deterministic behavior**, **testability**, and **production-safe evolution**.

---

## Architecture Principles

- Domain-driven design (DDD)
- Explicit workflow state machine
- Separation of concerns:
  - domain logic
  - services
  - repository layer
  - API layer

- API-first design
- Additive schema evolution (no breaking changes)

---

# 📂 Project Structure

```
src/
└── convo_backend/
    ├── core/
    │   └── dependencies.py
    │
    ├── discussion_guide/
    │
    │   # Core domain
    │   ├── models.py
    │   ├── parser.py
    │   ├── analyzer.py
    │   ├── estimator.py
    │   ├── workflow.py
    │
    │   # AI + ingestion
    │   ├── ai_structurer.py
    │   ├── ingestion/
    │   │   └── document_loader.py
    │
    │   # Data + orchestration
    │   ├── repository.py
    │   ├── service.py
    │
    │   # External review system
    │   ├── review/
    │   │   ├── token_service.py
    │   │   ├── invitation_service.py
    │   │   ├── review_service.py
    │   │   ├── comment_service.py
    │
    │   # API layer
    │   ├── routes.py
    │   ├── schemas.py
    │   ├── api.py
    │
    │   # Tests
    │   ├── tests/
    │   │   └── ...
    │
    │   └── __init__.py
    │
    └── question_engine/
        └── ...
```

---

# Installation

### 1️⃣ Create virtual environment

```bash
python -m venv venv
source venv/bin/activate
```

Windows:

```bash
venv\Scripts\activate
```

---

### 2️⃣ Install dependencies

```bash
pip install -r requirements.txt
```

---

### 3️⃣ Required Environment Variables

```env
SUPABASE_URL=
SUPABASE_SERVICE_KEY=
OPENAI_API_KEY=
```

---

# Running Tests

Run all tests:

```bash
pytest
```

Run only discussion guide tests:

```bash
pytest src/convo_backend/discussion_guide/tests -v
```

Coverage target:

```
≥ 80%
```

---

# API Overview

Base prefix:

```
/discussion-guides
```

---

## Core Guide Endpoints

### Create Guide

```
POST /discussion-guides
```

Returns:

```json
{ "id": "guide_id" }
```

---

### Get Guide

```
GET /discussion-guides/{guide_id}
```

---

### Update Guide (DRAFT only)

```
PUT /discussion-guides/{guide_id}
```

Fails if guide is not in `DRAFT`.

---

### Get Guide Lines

```
GET /discussion-guides/{guide_id}/lines
```

Returns flattened, ordered guide lines.

---

### Import Guide (PDF / DOCX / TXT)

```
POST /discussion-guides/import
```

Pipeline:

```
Upload → Extract → AI Structurer → Parser → Lines
```

---

### Preview Extraction

```
POST /discussion-guides/{guide_id}/preview
```

Returns:

- structural analysis
- duration estimate
- interview plan

No persistence.

---

### Approve Guide

```
POST /discussion-guides/{guide_id}/approve
```

Rules:

- Must contain valid structure
- Creates immutable version snapshot

---

### Apply Guide to Study

```
POST /discussion-guides/{guide_id}/apply
```

Rules:

- Must be APPROVED
- Cannot be applied twice

---

# External Reviewer System

This replaces Google Docs-style review with a fully controlled backend flow.

---

## Creator-Side Endpoints

### Invite Reviewer

```
POST /discussion-guides/{guide_id}/review-invitations
```

Generates:

- secure token
- invitation record

---

### List Reviewers

```
GET /discussion-guides/{guide_id}/reviews
```

---

### Review Summary Dashboard

```
GET /discussion-guides/{guide_id}/review-summary
```

Includes:

- reviewer statuses
- comment counts
- completion state

---

### Comments Summary

```
GET /discussion-guides/{guide_id}/review-comments
```

---

## Reviewer-Side Endpoints

### Access Review (Secure Entry)

```
POST /discussion-guides/review-access
```

Requires:

- token
- email (must match invitation)
- name
- terms acceptance

Returns:

- session
- guide lines

---

### Get Review Session

```
GET /discussion-guides/review-sessions/{session_id}
```

---

### Add Line Comment

```
POST /discussion-guides/review-sessions/{session_id}/comments
```

---

### Get Reviewer Comments

```
GET /discussion-guides/review-sessions/{session_id}/comments
```

---

### Submit Review

```
POST /discussion-guides/review-sessions/{session_id}/submit
```

Locks the session.

---

# Review Flow (End-to-End)

```
Creator creates guide
        ↓
Creator invites reviewer
        ↓
Reviewer opens secure link
        ↓
Token validation + identity check
        ↓
Review session created/resumed
        ↓
Guide lines loaded
        ↓
Reviewer adds comments (line-level)
        ↓
Reviewer submits review
        ↓
Creator sees summary + comments
```

---

# Workflow State Machine

```
DRAFT → IN_REVIEW → APPROVED → APPLIED
```

### Rules

- Only `DRAFT` is editable
- `APPROVED` is immutable
- `APPLIED` is final
- Approval creates version snapshot
- Runtime uses approved version only

---

# Extraction Pipeline

```
AI Structurer
   ↓
Parser
   ↓
Analyzer
   ↓
Estimator
   ↓
Interview Plan
```

---

# Runtime Usage

Runtime uses:

```
InterviewPlan:
    goal
    context
    ordered questions
```

Used by:

- AI agents
- interview runtime
- analytics engines

---

# Data Model (Simplified)

```
Guide
  Sections
    Questions

GuideLines (flattened runtime representation)

Review System:
  ReviewInvitation
  ExternalReviewer
  ReviewSession
  GuideLineComment
```

---

# Features Implemented

✔ Guide creation + editing
✔ Section + question parsing
✔ AI ingestion pipeline
✔ Duration estimation
✔ Workflow enforcement
✔ Immutable versioning
✔ Study binding
✔ External reviewer system
✔ Secure token-based access
✔ Line-level commenting
✔ Review sessions (resume + submit)
✔ Creator-side review dashboard
✔ API test coverage
✔ Smoke test (end-to-end flow)

---

# Known Limitations

The system is structurally solid but not yet fully research-native.

Missing:

### 1. Rich Section Metadata

- time allocation
- purpose
- moderator notes
- listen-for signals

---

### 2. Question Typing

Currently:

```
Question
```

Needed:

- MAIN
- PROBE
- EXERCISE
- STIMULUS

---

### 3. Version Diffing

No structural comparison between:

- draft vs approved
- versions

---

### 4. Collaboration Layer

Not implemented:

- multi-user editing
- roles (owner/editor/viewer)
- comment threads
- optimistic locking

---

# Strategic Status

This system is:

- workflow-safe
- version-safe
- API-complete
- externally reviewable
- production-ready for guided research flows

Next phase:

```
Research-native modeling + collaboration layer
```

---

# Summary

The backend currently supports:

✔ Full guide lifecycle
✔ AI-assisted structuring
✔ Review workflows (external + secure)
✔ Commenting and feedback loops
✔ Deployment into runtime studies

It does not yet support:

❌ collaborative editing
❌ advanced research metadata
❌ version diff visualization
