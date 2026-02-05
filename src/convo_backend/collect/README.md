# Collect · Ingestion & Multilingual Guarantees

This directory contains all **ingestion-layer logic** responsible for capturing raw interview inputs **exactly as they occurred**, before any interpretation or analysis is applied.

This is the **ground truth layer** of Convo.

Everything downstream — analytics, RAG, synthesis, quantitative metrics — depends on the **fidelity, ordering, and language correctness** of the data produced here.

---

## Responsibilities (What This Layer Owns)

The `collect/` layer is responsible for:

- ingesting live audio and speech events,
- producing accurate, time-aligned transcriptions,
- handling multilingual interviews safely,
- translating content **without semantic drift**,
- preserving raw and normalized representations,
- and emitting structured, lossless artifacts for analysis.

This layer **does not analyze** content.  
It **does not decide meaning**.  
It **does not infer intent**.

It captures *what happened* — nothing more, nothing less.

---

## Conceptual Position in the Pipeline

```

Live Interview
↓
Collect   →   Analyze   →   Activate
(capture)    (interpret)   (synthesize)

```

If data is wrong here, it is **wrong forever**.

---

## Expected Substructure

```

src/collect/
├── recordings/      # Audio / video ingestion & references
├── transcription/   # Speech-to-text, segmentation, timestamps
├── translation/     # Language normalization & background translation
└── README.md

```

> Subfolders may evolve, but their responsibilities must not overlap.

---

## Development Principles

- **Lossless capture over cleverness**
- **Multilingual by default**
- **Immutable raw artifacts**
- **Separation between raw and derived data**
- **No analytics logic in ingestion**

---

## Subfolder Responsibilities

### `recordings/`

**What it is**  
Handles ingestion, referencing, and lifecycle of raw audio/video artifacts.

**Owns**
- audio stream identifiers,
- storage references,
- timing alignment metadata,
- participant/source attribution.

**🚫 DO NOT**
- process audio content here,
- modify recordings after capture,
- attach semantic meaning.

**Supports**
- non-verbal cue analysis (mid-term),
- mobile ethnographies,
- auditability and compliance.

---

### `transcription/`

**What it is**  
Transforms audio into **time-aligned text**, preserving:
- utterance boundaries,
- speaker attribution,
- timestamps,
- partial vs. final segments.

**🚫 DO NOT**
- summarize,
- paraphrase,
- translate,
- or normalize language here.

Transcription must reflect **exactly what was said**.

**Supports**
- interview progress tracking,
- quantitative speech metrics,
- semantic matching accuracy,
- non-verbal timing signals.

---

### `translation/`

**What it is**  
Produces **language-normalized representations** of content for:
- semantic matching,
- analytics consistency,
- cross-language research comparability.

Raw language is **never overwritten**.

**Rules**
- Translation is additive, not destructive
- Original language must always be preserved
- Translation must be reversible at the artifact level

**Supports**
- multilingual analytics parity,
- unified analytics engine,
- example-guided thematic analysis,
- global research at scale.

---

## DO-NOT-TOUCH ZONES

- Raw transcription payloads
- Timestamp alignment logic
- Speaker attribution rules
- Language detection baselines
- Event ordering guarantees

Changes here can silently:
- corrupt analytics,
- break semantic matching,
- invalidate quantitative metrics,
- or bias research outcomes.

---

## Safe Development Directions

- Add new ingestion providers (additive only)
- Improve transcription confidence metadata
- Attach language confidence scores
- Emit richer timing / pause signals
- Prepare hooks for non-verbal analysis
- Support mobile and asynchronous inputs

---

## Roadmap Alignment

### Short Term

- Ensure instant analysis and research assistant consume identical transcripts
- Improve RAG grounding via cleaner ingestion
- Support interview progress tracking with higher fidelity signals
- Enable better UI/UX via accurate timestamps

### Mid Term

- Non-verbal cue analysis
- Mobile ethnographies
- Cross-language quantitative comparisons
- GCP-based ingestion infrastructure

---

## Architectural Warning

This layer defines **research truth**.

Mistakes here do not crash systems —  
they quietly **poison insights**.

Treat changes with the same rigor as database migrations.

---

## Status

✅ Production-active  
⚠️ High blast radius  
📐 Foundation of the unified analytics engine
