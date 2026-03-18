# Backend Work Plan

## 2. Backend tree

### 2.0 Target backend structure

Current backend is split between root-level app files and packaged route and service code.

Recommended target:

```text
convo-backend-v2/
├── src/convo_backend/
│   ├── api/
│   │   ├── app.py
│   │   ├── dependencies/
│   │   │   └── auth.py
│   │   ├── routes/
│   │   │   ├── chat_interviews.py
│   │   │   ├── highlight_reels.py
│   │   │   ├── clips.py
│   │   │   ├── study_data.py
│   │   │   └── health.py
│   │   └── schemas/
│   │       ├── highlight_reels.py
│   │       ├── clips.py
│   │       └── study_data.py
│   ├── services/
│   │   ├── highlight_reel_service.py
│   │   ├── clip_creation_service.py
│   │   ├── word_timestamp_service.py
│   │   └── study_data_service.py
│   ├── storage/
│   │   └── supabase/
│   │       ├── highlight_reels_storage.py
│   │       ├── transcript_storage.py
│   │       ├── sentiment_storage.py
│   │       ├── supabase_async.py
│   │       └── supabase_client.py
│   ├── llm/
│   │   ├── provider_registry.py
│   │   ├── model_config.py
│   │   └── capabilities.py
│   └── analyze/
│       └── semantic_matching/
│           ...
├── api_translation.py
├── api_study_data.py
└── start_services.py
```

This is the clean API layer you want.

### Architectural intent

The end-state is:

Frontend <=> API Layer <=> Backend Services <=> Storage and Model Providers

That means:

- route files stay thin
- business logic lives in services
- storage access is isolated
- provider selection is centralized
- root-level app files become transitional wrappers, not long-term architecture

---

## 2.1 Move Research Assistant video clip creation from frontend to backend

### Goal

Backend becomes the source of truth for:

- clip timestamp derivation
- word-level matching
- transcript lookup
- source normalization
- highlight clip creation
- highlight reel append and create behavior

### Delivery outcome

After this phase:

- frontend sends only source facts
- backend derives timestamps and clip strategy
- backend owns highlight reel persistence logic
- highlight reel behavior no longer depends on Next.js business logic

---

## Files to add or modify

### A. Add

`src/convo_backend/api/routes/clips.py`

#### Why

You need a dedicated route layer for clip derivation and creation.

Right now the backend has no confirmed clip route family. Your searches showed no backend highlight or clip route implementation, so this is a new surface.

#### Responsibilities

- validate incoming request
- call clip creation service
- return frontend-safe response

#### Suggested endpoints

Option 1, simpler first phase:

- `POST /clips`

This single endpoint can:

- derive timestamps
- optionally create the clip in a highlight reel
- return normalized clip metadata

Option 2, more explicit split:

- `POST /clips/derive`
- `POST /clips/create`

Preferred first step: use one endpoint until the domain becomes large enough to justify splitting.

#### Targeted functions and classes

Suggested handler:

- `create_clip(request: CreateClipRequest)`

Possible internal helpers:

- `_normalize_clip_response(...)`
- `_map_service_error(...)`

#### Result

UI no longer decides clip semantics.

---

### B. Add

`src/convo_backend/api/schemas/clips.py`

#### Why

Current backend route schemas are mostly route-local or missing. Clip creation needs an explicit, stable contract.

#### Suggested models

- `CreateClipRequest`
- `CreateClipResponse`
- `ClipTimestampResolution`
- `ClipSourceMetadata`

#### Important request fields

- `account_id`
- `study_id`
- `conversation_id`
- `selected_text`
- `source_url`
- `source_type`
- `response_id`
- `selection_start`
- `selection_end`
- `full_text_length`
- `video_start_time`
- `video_end_time`
- `source_metadata`

#### Important response fields

- `selected_text`
- `resolved_video_start_time`
- `resolved_video_end_time`
- `timestamp_source`
- `timestamp_precision`
- `source_metadata`
- optional `highlight_reel_id`
- optional `clip_id`

#### Result

This becomes the stable contract between:

- frontend API layer
- backend route layer
- backend service layer

---

### C. Add

`src/convo_backend/services/clip_creation_service.py`

#### Why

This is the core of the migration.

The frontend should stop doing:

- timestamp approximation
- word-level interpretation
- clip window derivation
- create-or-append behavior

That logic belongs here.

#### Responsibilities

- fetch transcript or source context
- inspect transcript payload shape
- derive best timestamps
- choose strategy:
  - exact word-level
  - utterance-level
  - relative selection approximation
  - current clip fallback

- optionally create clip record through highlight reel storage

#### Suggested methods

- `derive_clip(...)`
- `create_clip(...)`
- `_resolve_timestamps_from_transcript(...)`
- `_resolve_timestamps_from_utterance(...)`
- `_resolve_timestamps_from_selection_ratio(...)`
- `_resolve_highlight_reel_target(...)`

#### Result

All timestamp logic leaves the frontend.

#### Design note

This service should return both:

- resolved timestamps
- the strategy used to derive them

That gives you observability and makes debugging easier.

---

### D. Add

`src/convo_backend/services/word_timestamp_service.py`

#### Why

Your frontend references word-level timestamps and there was a test file path suggesting `/api/word-level-timestamps`, but the actual route file was missing. That implies the concept exists, but the implementation is not confirmed.

#### Responsibilities

- parse transcript payload
- find selected text in word-level transcript data
- return:
  - `start_time`
  - `end_time`
  - `confidence`
  - `match_strategy`

#### Suggested methods

- `extract_timestamps(selected_text: str, transcript: dict)`
- `_extract_words_from_gladia_payload(...)`
- `_match_exact_sequence(...)`
- `_match_fuzzy_sequence(...)`
- `_fallback_to_utterance_window(...)`

#### Result

Reusable service for:

- clip creation
- future transcript tooling
- any later `/word-level-timestamps` endpoint if you decide to expose it

---

### E. Add

`src/convo_backend/storage/supabase/highlight_reels_storage.py`

#### Why

There is currently no backend highlight reel storage surface. Your `rg` confirmed no backend support for:

- `highlight`
- `clip`
- `reel`
- `selected_text`
- `video_start_time`
- `video_end_time`

This is a real missing layer.

#### Responsibilities

- fetch reel by id
- fetch reels by account, study, or user
- create reel
- create clip
- update clip
- delete clip
- reorder clips

#### Suggested methods

- `get_reel(...)`
- `list_reels(...)`
- `create_reel(...)`
- `add_clip(...)`
- `update_clip(...)`
- `delete_clip(...)`
- `reorder_clips(...)`

#### Result

Backend gets a real persistence layer for highlight reels.

#### Design note

Keep Supabase query details here only. Services should call storage abstractions, not inline `.table(...)` chains.

---

### F. Add

`src/convo_backend/api/routes/highlight_reels.py`

#### Why

You need to migrate business ownership away from Next.js API routes.

#### Responsibilities

Backend CRUD for:

- reels
- clips
- reorder operations

#### Suggested endpoints

- `GET /highlight-reels`
- `POST /highlight-reels`
- `GET /highlight-reels/{reel_id}`
- `PUT /highlight-reels/{reel_id}`
- `DELETE /highlight-reels/{reel_id}`
- `POST /highlight-reels/{reel_id}/clips`
- `PUT /highlight-reels/{reel_id}/clips/{clip_id}`
- `DELETE /highlight-reels/{reel_id}/clips/{clip_id}`

You may also add:

- `PUT /highlight-reels/{reel_id}/reorder`

if you want a cleaner explicit reorder route.

#### Result

A consistent backend route family under the packaged API layer.

---

### G. Add

`src/convo_backend/api/schemas/highlight_reels.py`

#### Why

Current highlight reel schema exists only in the frontend app. Backend needs its own authoritative request and response models.

#### Suggested models

- `CreateHighlightReelRequest`
- `UpdateHighlightReelRequest`
- `CreateHighlightClipRequest`
- `UpdateHighlightClipRequest`
- `ReorderClipsRequest`
- `HighlightReelResponse`
- `HighlightClipResponse`

#### Result

Backend no longer depends on frontend Zod definitions.

---

### H. Add migration

A backend-side SQL migration for highlight reels if not already present in the database.

#### Why

Your backend search found no highlight reel schema or migration.

#### Suggested file

`migrations/<timestamp>_create_highlight_reels.sql`

#### Likely tables

- `highlight_reels`
- `highlight_clips`

#### Likely table fields

For `highlight_reels`:

- `id`
- `account_id`
- `user_id`
- `study_id`
- `conversation_id`
- `name`
- `description`
- `created_at`
- `updated_at`

For `highlight_clips`:

- `id`
- `highlight_reel_id`
- `account_id`
- `selected_text`
- `source_url`
- `source_type`
- `video_start_time`
- `video_end_time`
- `context_before`
- `context_after`
- `source_metadata`
- `order_index`
- `created_at`
- optional `updated_at`

#### Result

Backend owns the persistence model explicitly.

---

### I. Modify

`start_services.py`

#### Why

Right now only `api_translation.py` is actively started and proxied. `api_study_data.py` is present but not part of the main runtime path based on your searches.

#### Edit

After API consolidation, this file should start one unified API app instead of multiple fragmented app files.

Preferred direction:

- one FastAPI app in `src/convo_backend/api/app.py`
- one uvicorn process for API
- keep the agent runtime separate only if operationally necessary

#### Result

A cleaner deployment path.

#### Transitional note

You do not need to rewrite everything at once. First make `start_services.py` capable of serving the unified API app, then progressively migrate routes into it.

---

### J. Modify

`api_translation.py`

#### Why

This file is currently both:

- translation API
- mounted host for chat interview routes

That is not scalable.

#### Edit

Reduce it to one of two roles.

Option 1:

- a thin transitional wrapper importing unified `convo_backend.api.app`

Option 2:

- retire it completely after consolidation

#### Result

Chat interviews, study data, clips, and highlight reels live in one route tree.

---

### K. Modify

`api_study_data.py`

#### Why

This is a standalone FastAPI app outside the packaged route structure.

#### Edit

Move its logic into:

- `src/convo_backend/api/routes/study_data.py`
- `src/convo_backend/services/study_data_service.py`

Then leave `api_study_data.py` as either:

- a temporary wrapper, or
- a retired file once rollout is complete

#### Result

Consistent API organization.

---

## 2.1.1 Recommended backend execution order for clip migration

1. Add backend schemas for clips and highlight reels.
2. Add the SQL migration for highlight reel tables.
3. Add `highlight_reels_storage.py`.
4. Add `word_timestamp_service.py`.
5. Add `clip_creation_service.py`.
6. Add `api/routes/clips.py`.
7. Add `api/routes/highlight_reels.py`.
8. Add `api/app.py` and mount the new routes.
9. Update `start_services.py` to serve the unified app.
10. Convert frontend API layer to call the new backend route.

This order gives you storage and service foundations before route exposure.

---

## 2.2 Audit and migrate OpenAI model usage, assess non-OpenAI alternatives

### Goal

Inventory all OpenAI usage and make model and provider choice explicit, swappable, and isolated.

From your searches, OpenAI or OpenAI-adjacent logic appears mainly in:

- `src/convo_backend/embeddings/providers/openai_provider.py`
- `src/convo_backend/analyze/engines/sentiment_engine.py`
- `src/convo_backend/analyze/engines/memory_engine.py`
- `src/convo_backend/collect/translation/question_translator.py`
- `src/convo_backend/agent_runtime/chat/llm.py`
- semantic matcher universal path

Not all of these need migration immediately, but all of them need to be audited.

### Delivery outcome

After this phase:

- provider choice is explicit
- model names are centralized
- OpenAI is one implementation, not an architectural assumption
- non-OpenAI substitution becomes testable and intentional

---

## Files to review and modify

### A. Modify

`src/convo_backend/agent_runtime/chat/llm.py`

#### Why

This is likely the most direct assistant-generation path for chat runtime.

#### Targeted functions and classes

- chat completion wrapper functions
- model selection and configuration resolution
- any direct OpenAI client construction

#### Edit

Refactor this to a provider-agnostic interface, for example:

- `generate_chat_response(...)`

Provider choice should be resolved through config, not hardcoded at call sites.

#### Result

Chat runtime no longer depends directly on OpenAI-specific invocation details.

---

### B. Modify

`src/convo_backend/analyze/engines/memory_engine.py`

#### Why

This file clearly contains an OpenAI-based summarization path with extractive fallback.

#### Targeted functions and classes

- `_summarize_with_llm`

#### Edit

Abstract the summarization call behind a provider interface.
Keep the current extractive fallback.

#### Result

Memory summarization can use:

- OpenAI
- local summarizer
- another hosted provider
- fallback extractive mode

---

### C. Modify

`src/convo_backend/analyze/engines/sentiment_engine.py`

#### Why

This engine likely uses OpenAI for richer sentiment and also has a keyword fallback.

#### Targeted functions and classes

- model-based sentiment call path
- fallback path

#### Edit

Isolate the LLM sentiment call behind a provider adapter.
Keep the keyword fallback for degraded mode.

#### Result

Sentiment is no longer tied directly to OpenAI.

---

### D. Modify

`src/convo_backend/collect/translation/question_translator.py`

#### Why

This file appears to use GPT-style translation according to its role and search output.

#### Targeted functions and classes

- translation provider invocation
- translation configuration

#### Edit

Make translation provider configurable:

- OpenAI
- local translation model
- external translation engine
- cached-only mode if needed

#### Result

Translation becomes swappable and easier to audit for cost and latency.

---

### E. Modify lightly, keep as provider implementation

`src/convo_backend/embeddings/providers/openai_provider.py`

#### Why

This file is already an explicit provider implementation, which is the right shape. The real problem is whether provider selection is centralized.

#### Edit

Keep this as a provider implementation.
Do not spread its logic elsewhere.

Ensure callers consume provider-agnostic abstractions through:

- `base.py`
- `hybrid_provider.py`
- factory or registry layer

#### Result

OpenAI remains an implementation detail, not an architecture.

---

### F. Modify

`src/convo_backend/analyze/semantic_matching/matcher_singleton_universal.py`

#### Why

This is one of the main decision points for local versus universal or OpenAI-backed semantic matching.

#### Edit

Audit:

- where provider choice comes from
- whether it is config-driven
- whether universal provider selection is explicit and testable

Potential improvements:

- move provider and model resolution into a dedicated config module
- make selection visible in logs
- keep fallback behavior explicit

#### Result

Semantic matching provider choice becomes controlled instead of implicit.

---

### G. Add

`src/convo_backend/llm/provider_registry.py`

#### Why

You need one place that answers:

- which provider is used for chat generation
- which provider is used for summarization
- which provider is used for translation
- which provider is used for embeddings

#### Suggested responsibilities

- read env and config
- resolve provider per capability
- instantiate provider clients lazily
- expose stable provider lookup functions

#### Result

A real model governance layer.

---

### H. Add

`src/convo_backend/llm/model_config.py`

#### Why

You need central config for model names and fallbacks.

#### Suggested fields

- chat model
- sentiment model
- summarization model
- translation model
- embeddings provider and model
- fallback provider choices where relevant

#### Result

No more scattered model strings.

---

### I. Add

`src/convo_backend/llm/capabilities.py`

#### Why

A provider capability matrix helps decide safe substitutions.

#### Example capabilities

- supports chat completion
- supports embeddings
- supports translation
- supports JSON-schema output
- latency tier
- cost tier
- supports streaming

#### Result

Migration to non-OpenAI providers becomes intentional.

---

### J. Add

`src/convo_backend/api/routes/health.py`

#### Why

As part of the provider audit, this gives you a place for operational visibility later.

Potential use cases:

- report configured providers
- show active provider choices
- expose degraded-mode warnings
- confirm unified API app is alive

This must not expose secrets.

#### Suggested endpoints

- `GET /health`
- optional `GET /health/providers`

#### Result

Cleaner operational diagnostics while the architecture is being consolidated.

---

## 2.2.1 Recommended backend execution order for provider migration

1. Inventory all direct provider calls.
2. Add `llm/model_config.py`.
3. Add `llm/capabilities.py`.
4. Add `llm/provider_registry.py`.
5. Refactor `agent_runtime/chat/llm.py` to use the registry.
6. Refactor `memory_engine.py` summarization path.
7. Refactor `sentiment_engine.py` sentiment path.
8. Refactor `question_translator.py` translation path.
9. Audit semantic matcher provider selection.
10. Add lightweight health and diagnostic visibility.

This order lets you establish the provider control plane before editing every call site.

---

## 2.3 Backend summary: add, modify, keep transitional

### Add

- `src/convo_backend/api/app.py`
- `src/convo_backend/api/routes/clips.py`
- `src/convo_backend/api/routes/highlight_reels.py`
- `src/convo_backend/api/routes/study_data.py`
- `src/convo_backend/api/routes/health.py`
- `src/convo_backend/api/schemas/clips.py`
- `src/convo_backend/api/schemas/highlight_reels.py`
- `src/convo_backend/api/schemas/study_data.py`
- `src/convo_backend/services/clip_creation_service.py`
- `src/convo_backend/services/word_timestamp_service.py`
- `src/convo_backend/services/highlight_reel_service.py`
- `src/convo_backend/services/study_data_service.py`
- `src/convo_backend/storage/supabase/highlight_reels_storage.py`
- `src/convo_backend/storage/supabase/transcript_storage.py` optional
- `src/convo_backend/llm/provider_registry.py`
- `src/convo_backend/llm/model_config.py`
- `src/convo_backend/llm/capabilities.py`
- `migrations/<timestamp>_create_highlight_reels.sql`

### Modify

- `start_services.py`
- `api_translation.py`
- `api_study_data.py`
- `src/convo_backend/agent_runtime/chat/llm.py`
- `src/convo_backend/analyze/engines/memory_engine.py`
- `src/convo_backend/analyze/engines/sentiment_engine.py`
- `src/convo_backend/collect/translation/question_translator.py`
- `src/convo_backend/analyze/semantic_matching/matcher_singleton_universal.py`

### Keep transitional for now

- `api_translation.py`
- `api_study_data.py`
- existing `chat_interviews.py` route, but mount it under the unified API app

---

## 2.4 Definition of done for backend

### For clip creation migration

Backend is done when:

- backend exposes a clip creation route
- clip timestamp derivation is backend-owned
- backend can resolve timestamps from transcript or fallback strategies
- backend can persist reels and clips
- frontend no longer needs to infer final clip windows
- highlight reel CRUD exists in backend route and service layers

### For provider audit and migration readiness

Backend is done when:

- provider selection is centralized
- model names are centralized
- chat, summarization, sentiment, and translation paths are provider-agnostic at the call-site layer
- OpenAI remains a pluggable provider implementation only
- semantic matching provider selection is explicit and testable
- operational health endpoints exist for the unified API layer

---

## 2.5 Final expected backend position after this work

If this plan is completed, the backend will be standing in a substantially better position:

- the API surface will be organized under a real packaged route structure
- clip creation logic will be server-owned and testable
- highlight reels will have an actual backend storage and service layer
- root-level FastAPI files will stop acting as long-term architecture
- provider choice will be explicit instead of scattered across the codebase
- OpenAI usage will be isolated and replaceable
- the system will be ready for the next task of building a full API structure

That means yes: this work directly advances the architecture toward the exact structure you said you want.
