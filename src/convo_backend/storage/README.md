# Storage · Persistence Contracts & Data Integrity

This directory defines **how Convo remembers things**.

It is the **single source of truth** for:

- what gets persisted,
- how it is structured,
- how long it lives,
- and how it may be safely read by analytics, agents, and UI.

Every layer above this one assumes that **storage contracts are stable**.

Breaking those contracts does not always cause crashes —  
it causes **silent analytical corruption**.

---

## Responsibilities (What This Layer Owns)

The `storage/` layer is responsible for:

- persistence of interview artifacts,
- storage of embeddings and caches,
- durable identifiers for sessions, participants, questions, and accounts,
- transactional boundaries for writes,
- read-safe access patterns for analytics and RAG,
- and schema stability over time.

This layer **does not**:

- interpret meaning,
- perform analytics,
- decide business logic,
- or control interview flow.

It stores _facts_, not _opinions_.

---

## Conceptual Position in the Pipeline

```

Collect   →   Storage   →   Analyze   →   Activate
(raw)        (truth)       (meaning)     (insight)

```

If this layer is wrong, **every insight downstream is suspect**.

---

## Expected Substructure

```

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

---

## Subfolder Responsibilities

### `supabase/`

**What it is**  
The primary persistence layer for:

- interview sessions,
- questions and answers,
- transcripts and translations,
- analysis outputs,
- account and project scoping.

This is where **durable research state** lives.

**Owns**

- table schemas,
- row-level security assumptions,
- account / project / session boundaries,
- transactional write logic,
- async + sync database clients.

**🚫 DO NOT**

- change schemas casually,
- rename fields without migrations,
- overload columns with multiple meanings,
- mix raw and derived data in the same field.

**Why this is dangerous**

- Analytics engines depend on stable schemas
- RAG pipelines rely on predictable joins
- UI and exports assume field-level semantics

**Supports**

- unified analytics engine,
- account-level research assistant,
- quantitative analysis,
- cross-project analytics,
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

**🚫 DO NOT**

- store authoritative data here,
- assume cache presence,
- couple cache keys to unstable schemas.

**Supports**

- faster instant analysis,
- improved RAG performance,
- lower compute cost,
- smoother UI responsiveness.

---

## DO-NOT-TOUCH ZONES

- Database schemas without migrations
- Primary keys and foreign key relationships
- Account / project / session boundaries
- Historical data interpretation rules
- Embedding identity assumptions

Breaking these will:

- corrupt longitudinal studies,
- invalidate comparisons,
- destroy account isolation,
- or silently bias analytics.

---

## Safe Development Directions

- Add new tables or columns (additive only)
- Introduce versioned schemas
- Add read-optimized views
- Improve async access patterns
- Add storage adapters for new analytics engines
- Introduce event-backed persistence (append-only)

---

## Roadmap Alignment

### Short Term

- Unified analytics engine reads from shared storage contracts
- Account-level research assistant
- Quantitative metrics (completion, duration, drop-off)
- Better RAG grounding via clean persistence
- UI/UX improvements driven by reliable stored signals

### Mid Term

- Cross-project analytics at account level
- Migration to GCP-managed storage
- Larger-scale embedding stores
- Stronger audit and compliance guarantees
- Recruitment panel integrations

---

## Architectural Warning

This layer defines **what is considered “real”** by the system.

If it changes unexpectedly:

- analytics drift,
- trust erodes,
- and research credibility suffers.

When in doubt: **add, don’t mutate**.

---

## Status

✅ Production-critical  
⚠️ High blast radius  
🧱 Foundation for unified analytics and long-term research
