# Storage · Persistence Contracts & Data Integrity

This directory defines **how Convo remembers things**.

It is the **single source of truth** for:

- what gets persisted,
- how it is structured,
- how long it lives,
- how it may be safely read by analytics, agents, assistants, and UI,
- and which identifiers are authoritative across account, project, study, session, response, and citation boundaries.

Every layer above this one assumes that **storage contracts are stable**.

Breaking those contracts does not always cause crashes —
it causes **silent analytical corruption**.

---

## Responsibilities (What This Layer Owns)

The `storage/` layer is responsible for:

- persistence of interview artifacts,
- persistence of transcripts, transcript-like chat payloads, and translations,
- storage of embeddings and caches,
- durable identifiers for sessions, participants, responses, questions, studies, projects, and accounts,
- transactional boundaries for writes,
- read-safe access patterns for analytics and RAG,
- account/project/study scoping of stored research data,
- stable source references for citation-backed experiences,
- and schema stability over time.

This layer **does not**:

- interpret meaning,
- perform analytics,
- decide business logic,
- rank retrieval results,
- generate assistant answers,
- or control interview flow.

It stores _facts_, not _opinions_.

---

## Conceptual Position in the Pipeline

```text
Collect   →   Storage   →   Analyze   →   Activate
(raw)        (truth)       (meaning)     (insight)
```

If this layer is wrong, **every insight downstream is suspect**.

---

## Expected Substructure

```text
src/storage/
├── supabase/     # Database access & persistence contracts
├── caching/      # Embeddings & computation caches
└── README.md
```

> Folder boundaries reflect **data semantics**, not infrastructure details.

---

## Design Principles

- **Schema stability over convenience**
- **Explicit contracts over implicit behavior**
- **Additive evolution only**
- **Write once, read many**
- **Account-level isolation by default**
- **Stable source identity over UI convenience**
- **Playback and citation grounding must remain reproducible**

---

## Subfolder Responsibilities

### `supabase/`

**What it is**
The primary persistence layer for:

- interview sessions,
- questions and answers,
- transcripts and translations,
- analysis outputs,
- highlight reels and clips,
- account, project, study, response, and conversation scoping.

This is where **durable research state** lives.

**Owns**

- table schemas,
- row-level security assumptions,
- account / project / study / session boundaries,
- transactional write logic,
- async + sync database clients,
- durable source identifiers and joins.

**🚫 DO NOT**

- change schemas casually,
- rename fields without migrations,
- overload columns with multiple meanings,
- mix raw and derived data in the same field,
- treat frontend payload shape as authoritative if it conflicts with stored truth.

**Why this is dangerous**

- Analytics engines depend on stable schemas
- Research Assistant retrieval depends on predictable joins
- Citation playback depends on durable source references
- UI and exports assume field-level semantics
- Account-level synthesis depends on correct cross-study boundaries

**Supports**

- unified analytics engine,
- account-level research assistant,
- quantitative analysis,
- cross-project analytics,
- citation-backed assistant experiences,
- auditability and compliance.

---

### `caching/`

**What it is**
A controlled layer for **derived, reproducible acceleration artifacts**.

Typically includes:

- embeddings caches,
- semantic matching helpers,
- precomputed representations.

Caches are **performance optimizations**, never sources of truth.

**Rules**

- Cache entries must be reproducible
- Cache misses must always be safe
- Cache invalidation must not break correctness
- Cached retrieval helpers must never replace authoritative stored source data

**🚫 DO NOT**

- store authoritative data here,
- assume cache presence,
- couple cache keys to unstable schemas,
- persist citation identity only in cache.

**Supports**

- faster instant analysis,
- improved retrieval performance,
- lower compute cost,
- smoother UI responsiveness.

---

## Storage Scope Levels

Storage must support artifacts that are scoped to different levels of the research system.

### Account scope

Used for:

- account-level Research Assistant,
- cross-project synthesis,
- account-wide analytics and future unified retrieval.

### Project scope

Used for:

- project-level rollups,
- grouped research programs,
- multi-study synthesis within a project.

### Study scope

Used for:

- study configuration,
- study questions,
- study-specific participant responses,
- study-bounded retrieval and playback.

### Session / response scope

Used for:

- interview transcripts,
- chat histories,
- participant answers,
- clip derivation,
- source-level citation grounding.

These scopes must remain explicit.
Do not collapse them into ambiguous IDs or overloaded fields.

---

## Research Assistant Storage Contract

The account-level Research Assistant depends on storage as a **grounding layer**, not a reasoning layer.

Storage must provide enough stable structure for the assistant to:

- resolve which datasets are in scope,
- fetch data only from datasets the user may access,
- retrieve source candidates across multiple studies/projects,
- preserve source provenance across merged contexts,
- and emit citations that can still open the correct underlying video/transcript source.

### Storage requirements for the Research Assistant

Stored data must preserve, directly or through safe joins:

- `account_id`
- `project_id` when applicable
- `study_id`
- `response_id` or equivalent source-row identifier
- transcript payload or transcript-backed source text
- stable source type
- conversation/session linkage when relevant
- playback-relevant metadata when available

### What storage is **not** responsible for

Storage does **not**:

- decide which datasets should be selected,
- rank sources,
- merge evidence,
- reconcile contradictory findings,
- or generate citations in final UI shape.

It only preserves the durable facts required for those layers to do so safely.

---

## Multi-Dataset Retrieval Scope

For the MVP, the Research Assistant will query **multiple selected datasets** by fanning out retrieval across those datasets and merging the results before the LLM call.

Storage must support this by making the following possible:

- resolve a selected set of datasets to authoritative study/project/account records,
- filter inaccessible datasets out before retrieval,
- fetch candidate responses/transcripts for each dataset,
- preserve enough metadata to merge sources without losing origin.

### Important consequence

The retrieval layer may merge results from many studies, but storage must ensure each source unit remains traceable back to its originating:

- account,
- project,
- study,
- response,
- and source row or transcript payload.

Without that traceability, citation correctness and playback correctness break.

---

## Source Normalization Rules

For account-level assistant behavior, all retrieved source units must normalize to a stable storage-backed identity.

At minimum, normalized sources should remain traceable to:

- dataset selection origin
- study origin
- response origin
- source type
- source text / quote span
- playback metadata if available

### Why this matters

A merged assistant answer may cite sources from multiple studies.
If source normalization is unstable:

- citations point to the wrong response,
- clip derivation fails,
- multi-study evidence gets conflated,
- and user trust collapses.

Storage should therefore preserve durable identifiers even if frontend-facing citation shapes evolve.

---

## Citation and Playback Contract Expectations

The Research Assistant citation experience is only trustworthy if every citation can be traced back to storage-backed source facts.

Storage must support citation-backed playback through durable fields such as:

- response identity
- study identity
- source URL or media linkage when available
- transcript-backed text selection context
- playback timing metadata when already known
- conversation linkage where relevant for highlight reels / saved clips

### Important rule

Citation metadata may evolve at the API/UI layer, but storage-backed source identity must remain stable.

The backend clip flow already relies on durable source facts such as:

- `response_id`
- `study_id`
- `account_id`
- source metadata
- transcript payloads
- playback timing context

Those facts must remain joinable and additive.

---

## Why Clip Metadata Must Remain Additive

The clip creation flow is already a compatibility anchor for citation playback.

Because assistant citations may become richer over time, clip-related metadata must evolve **additively**.

### Safe additions

Examples of safe additive metadata:

- dataset identifiers
- project identifiers
- retrieval score
- source labels
- normalized citation metadata
- richer playback hints

### Unsafe changes

Do **not**:

- reinterpret existing fields,
- replace authoritative IDs with display-only labels,
- make previously optional source facts required without migration,
- or remove existing source metadata paths used by clip derivation.

### Principle

When extending citation/playback data:
**add fields, preserve prior meaning, never repurpose source identity fields**.

---

## MVP Multi-Query Approach vs Unified Index

### MVP approach: multi-query fan-out

The current near-term direction is:

1. user selects one or more datasets,
2. retrieval runs across each selected dataset,
3. candidate sources are merged,
4. the LLM answers from merged context,
5. citations preserve original dataset/study/response identity.

**Storage implications**

- strong dataset scoping is required,
- stable source joins are required,
- unified global indexing is not required yet,
- and transcript/source truth must remain study-grounded.

### Future approach: true unified index

A future unified index would allow retrieval across datasets through one account-level retrieval surface rather than per-dataset fan-out.

That would require storage and indexing support for:

- canonical chunking across studies,
- unified source metadata schema,
- indexing/backfill pipelines,
- update propagation when transcripts or studies change,
- access filtering at retrieval time,
- and stricter account/project/study provenance guarantees.

### Tradeoff summary

**MVP multi-query fan-out**

- lower implementation cost,
- lower infra complexity,
- easier to ship safely now,
- but latency grows with selected dataset count.

**Unified index**

- better long-term scalability,
- cleaner cross-dataset ranking,
- simpler retrieval surface later,
- but significantly higher infra and migration cost.

Storage must support the MVP now without blocking the unified-index path later.

---

## DO-NOT-TOUCH ZONES

- Database schemas without migrations
- Primary keys and foreign key relationships
- Account / project / study / session boundaries
- Historical data interpretation rules
- Embedding identity assumptions
- Response/source identifiers used for citations and playback
- Transcript payload meaning once persisted

Breaking these will:

- corrupt longitudinal studies,
- invalidate comparisons,
- destroy account isolation,
- break citation playback,
- or silently bias analytics and assistant outputs.

---

## Safe Development Directions

- Add new tables or columns (additive only)
- Introduce versioned schemas
- Add read-optimized views
- Improve async access patterns
- Add storage adapters for new analytics engines
- Introduce event-backed persistence (append-only)
- Add storage helpers for account-level assistant retrieval
- Introduce stable normalized source views for retrieval/citations

---

## Roadmap Alignment

### Short Term

- Unified analytics engine reads from shared storage contracts
- Account-level research assistant
- Multi-dataset assistant retrieval with preserved citation grounding
- Quantitative metrics (completion, duration, drop-off)
- Better retrieval grounding via clean persistence
- UI/UX improvements driven by reliable stored signals

### Mid Term

- Cross-project analytics at account level
- Project-level and account-level source normalization
- Migration to GCP-managed storage
- Larger-scale embedding stores
- Stronger audit and compliance guarantees
- Recruitment panel integrations
- Unified retrieval index across datasets

---

## Architectural Warning

This layer defines **what is considered “real”** by the system.

If it changes unexpectedly:

- analytics drift,
- assistant grounding degrades,
- citation playback becomes unreliable,
- trust erodes,
- and research credibility suffers.

When in doubt: **add, don’t mutate**.

---

## Status

✅ Production-critical
⚠️ High blast radius
🧱 Foundation for unified analytics, grounded assistants, and long-term research
