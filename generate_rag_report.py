"""
Generates RAG_IMPROVEMENTS_REPORT.pdf -- plain text, no colors.
Run: python generate_rag_report.py
"""

from fpdf import FPDF
import os

OUTPUT = os.path.join(os.path.dirname(__file__), "RAG_IMPROVEMENTS_REPORT.pdf")

SECTIONS = [
    # (type, text)
    # types: "title", "h1", "h2", "h3", "body", "code", "bullet", "space"
    ("title", "RAG Improvements Report"),
    ("body",  "Project: Convo Backend v2   |   Date: February 2026   |   Author: Engineering"),
    ("space", ""),

    # ── OVERVIEW ──────────────────────────────────────────────────────────────
    ("h1", "1. Overview"),
    ("body",
     "This document describes the changes made to improve RAG (Retrieval-Augmented "
     "Generation) response quality in the Convo AI interview platform. Convo is a "
     "voice-based AI interviewer that conducts user research studies. Unlike a classic "
     "document-retrieval RAG system, its retrieval layer is responsible for (a) detecting "
     "which interview question the agent just asked, (b) detecting which questions a "
     "participant has already answered implicitly, and (c) injecting relevant interview "
     "context into the LLM so it generates targeted, non-repetitive follow-up questions."),
    ("body",
     "Three root problems were identified and addressed:"),
    ("bullet", "No interview memory -- the LLM had no structured record of what the participant said earlier, causing generic and repetitive follow-ups."),
    ("bullet", "Pure vector matching -- question detection used only cosine similarity, missing exact keyword matches and producing false positives on semantically similar questions."),
    ("bullet", "Weak follow-up guidance -- the interview prompt gave the LLM one-line notes per question type, with no actionable probing strategy."),
    ("space", ""),

    # ── COMMIT MESSAGE ─────────────────────────────────────────────────────────
    ("h1", "2. Commit Message"),
    ("code", """\
feat: improve RAG response quality with hybrid retrieval, interview
      memory engine, and targeted follow-up prompting

New:
  src/convo_backend/analyze/engines/memory_engine.py
    - InterviewMemoryEngine: tracks per-question participant answers
      in real-time across the full interview session
    - Answer completeness scoring (0.0 shallow to 1.0 thorough)
      using word count, lexical richness, depth-signal phrases
      ("because", "for example", "specifically"), and shallow-
      deflection detection ("I don't know", "not sure")
    - TF-based keyword/topic extraction -- zero new dependencies
    - LLM summarization via gpt-4o-mini with extractive fallback
    - build_context_injection_string(): produces a "Live Interview
      Memory" block appended to session instructions so Convo never
      repeats questions and probes at the right depth
    - Async callback hook: agent.py can push memory updates to the
      OpenAI RealtimeModel session instructions mid-interview
    - finalize_question_summary(): called on question transition;
      summarizes the completed question and fires the callback
    - get_full_report(): post-interview analytics per question

  RAG_IMPROVEMENTS.md
    - 6-step integration guide for agent.py (copy-paste ready)
    - New env vars documentation
    - Long-term roadmap table

Modified:
  src/convo_backend/analyze/semantic_matching/
  embedding_semantic_matcher.py
    - _BM25Index: pure-Python Okapi BM25 sparse index (no new
      packages), scores normalised to [0, 1]
    - Hybrid scoring: final = alpha*vector + (1-alpha)*BM25
      default alpha=0.75, env: QUESTION_MATCHER_HYBRID_ALPHA
    - Inter-question confusion matrix pre-computed at init;
      question pairs with mutual cosine sim >= 0.70 require
      +0.08 extra gap -- prevents false positives on similar
      question pairs
    - detect_answered_questions() uses hybrid scores for more
      accurate Smart Skip
    - Structural bonuses now regex-based (not string.in) and
      capped at 0.18 total

  src/convo_backend/agent_runtime/agent/prompts.py
    - Per question type follow-up strategies with example phrases:
        SHORT_ANSWER  -- probe with specific example or "why"
        IN_DEPTH_ANSWER -- probe with concrete walkthrough, causality
        MULTIPLE_CHOICE -- confirm selection + reason probe
        STACK_RANKING -- confirm full ranking order
    - Anti-repetition rules: never rephrase primary question,
      vary acknowledgments, max 2 follow-ups per question
    - Mirror-language rule: use participant's own words
    - get_dynamic_context_suffix() helper
    - build_question_probe_hint() for per-question targeted probing

  src/convo_backend/analyze/engines/base.py
    - InterviewContext dataclass: added
        answer_summaries: Dict[int, str]
        answer_completeness_scores: Dict[int, float]
        covered_topics: Set[str]

  src/convo_backend/analyze/engines/__init__.py
    - Exports InterviewMemoryEngine alongside existing engines

No database migration required.
Integration guide: RAG_IMPROVEMENTS.md"""),
    ("space", ""),

    # ── FILES CHANGED ──────────────────────────────────────────────────────────
    ("h1", "3. Files Changed"),

    ("h2", "3.1  NEW -- memory_engine.py"),
    ("body",
     "Path: src/convo_backend/analyze/engines/memory_engine.py"),
    ("body",
     "This is the most impactful change. It introduces a new analysis engine -- "
     "InterviewMemoryEngine -- that plugs into the existing InterviewOrchestrator "
     "alongside SentimentEngine and BranchingEngine."),
    ("h3", "What it does"),
    ("bullet", "process_user_speech(): Called after every participant utterance. Appends the text to a per-question buffer, scores completeness, and extracts keywords."),
    ("bullet", "finalize_question_summary(): Called when the agent transitions to the next primary question. Summarizes the completed answer via gpt-4o-mini (or extracts key sentences locally if OpenAI is unavailable). Stores the summary in InterviewContext.answer_summaries."),
    ("bullet", "build_context_injection_string(): Produces a plain-text memory block listing what the participant said for each completed question, the depth label (shallow / moderate / thorough), and a targeted probe hint for shallow answers. This string is appended to the LLM session instructions."),
    ("bullet", "get_full_report(): Returns a structured dict for post-interview analytics (summaries, completeness scores, topics per question)."),
    ("h3", "Why it matters"),
    ("body",
     "Without memory, the LLM only sees the static interview script. After the "
     "participant answers Question 1, the LLM has no structured record of what was "
     "said. When it later asks a follow-up, it cannot reference the specific thing "
     "the participant mentioned. With memory injection, the LLM instruction block "
     "is updated mid-interview to include what was said, at what depth, and what to "
     "probe -- making every follow-up specific and grounded."),
    ("h3", "Answer completeness scoring formula"),
    ("body",
     "Score = (word_count_score x 0.45) + (lexical_richness x 0.25) + (depth_signals x 0.30) - shallow_penalty"),
    ("bullet", "word_count_score: min(1.0, word_count / 70) -- saturates at 70 words"),
    ("bullet", "lexical_richness: ratio of unique meaningful words (>3 chars, not a stop word) to total meaningful words, capped at 1.0"),
    ("bullet", "depth_signals: count of phrases like 'because', 'for example', 'specifically', 'due to' -- capped at 3 hits"),
    ("bullet", "shallow_penalty: 0.18 per deflecting phrase ('I don't know', 'not sure', 'not applicable') -- capped at 0.5"),
    ("space", ""),

    ("h2", "3.2  MODIFIED -- embedding_semantic_matcher.py"),
    ("body",
     "Path: src/convo_backend/analyze/semantic_matching/embedding_semantic_matcher.py"),
    ("h3", "BM25 hybrid retrieval"),
    ("body",
     "The existing matcher used pure cosine similarity between the agent's speech "
     "and pre-computed question embeddings. This works well for paraphrased matches "
     "but can miss exact keyword overlaps. For example, a participant saying 'how "
     "often daily' would not strongly match 'How frequently do you use it?' purely "
     "on semantic similarity because 'daily' and 'frequently' are close but not "
     "identical in embedding space."),
    ("body",
     "The new _BM25Index class implements Okapi BM25 using only Python standard "
     "library and numpy -- no new packages are added to requirements.txt. BM25 scores "
     "are normalised to [0, 1] and combined with vector scores as follows:"),
    ("body",
     "    hybrid_score = alpha x vector_score + (1 - alpha) x bm25_score"),
    ("body",
     "The default alpha is 0.75 (75% vector, 25% BM25). This preserves the semantic "
     "strength of the vector model while adding keyword recall. Alpha is configurable "
     "via the environment variable QUESTION_MATCHER_HYBRID_ALPHA."),
    ("h3", "Inter-question confusion matrix"),
    ("body",
     "A pairwise cosine similarity matrix between all questions is computed once at "
     "initialisation. If the top-1 and top-2 matched questions have mutual similarity "
     "above 0.70, the required confidence gap is raised by 0.08 (and by 0.04 for "
     "similarity above 0.55). This prevents false positives on studies where two "
     "questions are inherently similar (e.g. 'What do you like most?' vs 'What do "
     "you like least?')."),
    ("h3", "Smart Skip improvement"),
    ("body",
     "detect_answered_questions() now uses hybrid scores rather than pure vector "
     "scores. A participant who answers 'I use it daily' will now correctly trigger "
     "a skip for a frequency question because BM25 catches the word 'daily'."),
    ("space", ""),

    ("h2", "3.3  MODIFIED -- prompts.py"),
    ("body",
     "Path: src/convo_backend/agent_runtime/agent/prompts.py"),
    ("body",
     "The interview system prompt was restructured with per-question-type follow-up "
     "strategies and anti-repetition rules."),
    ("h3", "Per question type strategies"),
    ("bullet", "SHORT_ANSWER: If answer is under 15 words or vague, probe once with a specific example request or a 'why' question. Maximum one follow-up then move on."),
    ("bullet", "IN_DEPTH_ANSWER: Probe for concrete walkthroughs ('walk me through a specific time'), causality ('why do you think that is'), and impact ('how did that affect you'). Never restate what was just said."),
    ("bullet", "MULTIPLE_CHOICE: Present exact options, confirm selection, then ask 'Is there a specific reason you chose that one?' -- one follow-up only."),
    ("bullet", "STACK_RANKING: Read items, confirm full ranking order, probe one item placement if ranking is partial."),
    ("h3", "Anti-repetition and quality rules"),
    ("bullet", "Never rephrase the primary question as a follow-up."),
    ("bullet", "Vary acknowledgment phrases -- do not say 'Great!' or 'Awesome!' every turn."),
    ("bullet", "Maximum 2 follow-up questions per primary question (unless question type instructs otherwise)."),
    ("bullet", "Mirror-language rule: if the participant says 'frustrating', use 'frustrating' in the follow-up -- not a synonym."),
    ("bullet", "Depth threshold: if an answer is under 15 words, treat it as requiring a probe regardless of question type."),
    ("h3", "New helper functions"),
    ("bullet", "get_dynamic_context_suffix(context_summary): wraps the memory block string for appending to session instructions."),
    ("bullet", "build_question_probe_hint(question, completeness_score, answer_summary): returns a targeted 1-2 sentence probe instruction for a specific question. Used for per-question injection."),
    ("space", ""),

    ("h2", "3.4  MODIFIED -- base.py"),
    ("body",
     "Path: src/convo_backend/analyze/engines/base.py"),
    ("body",
     "Three fields added to the InterviewContext dataclass:"),
    ("bullet", "answer_summaries: Dict[int, str] -- stores the LLM-generated or extractive summary per question index (1-indexed)."),
    ("bullet", "answer_completeness_scores: Dict[int, float] -- stores the completeness score (0.0 to 1.0) per question, updated after every participant utterance."),
    ("bullet", "covered_topics: Set[str] -- accumulates extracted keywords across all questions. Used in the memory injection block to show what topics have been discussed."),
    ("body",
     "All three fields have empty defaults so existing code that creates an "
     "InterviewContext without these fields continues to work without changes."),
    ("space", ""),

    ("h2", "3.5  MODIFIED -- __init__.py"),
    ("body",
     "Path: src/convo_backend/analyze/engines/__init__.py"),
    ("body",
     "InterviewMemoryEngine added to the public exports so it can be imported as:"),
    ("body",
     "    from convo_backend.analyze.engines import InterviewMemoryEngine"),
    ("space", ""),

    # ── INTEGRATION ────────────────────────────────────────────────────────────
    ("h1", "4. Integration Into agent.py"),
    ("body",
     "Six changes are required in agent.py. Full copy-paste code is in "
     "RAG_IMPROVEMENTS.md. Summary:"),
    ("bullet", "Change 1 -- Import InterviewMemoryEngine and get_dynamic_context_suffix."),
    ("bullet", "Change 2 -- Register the engine: orchestrator.register_engine(InterviewMemoryEngine()). Must be registered after SentimentEngine and BranchingEngine."),
    ("bullet", "Change 3 -- Store the base prompt string: base_prompt = prompt (after create_interview_guide call)."),
    ("bullet", "Change 4 -- Store a reference: memory_engine = orchestrator._engines.get('memory')."),
    ("bullet", "Change 5 -- On question transition: create an async task that calls finalize_question_summary(), builds the context string, and pushes updated instructions to realtime_model.sessions[0].session.update(). Wrapped in try/except for LiveKit version safety."),
    ("bullet", "Change 6 (optional) -- Include memory_engine.get_full_report() in the post-interview log."),
    ("space", ""),

    # ── ENV VARS ───────────────────────────────────────────────────────────────
    ("h1", "5. New Environment Variables"),
    ("bullet", "QUESTION_MATCHER_HYBRID_ALPHA (default: 0.75) -- weight of vector score in hybrid formula. Range 0.0 to 1.0. Increase toward 1.0 for purely semantic matching. Decrease toward 0.0 to rely more on keyword overlap."),
    ("bullet", "No new variables required for the memory engine. It reuses OPENAI_API_KEY already present in the environment."),
    ("space", ""),

    # ── NO MIGRATION ───────────────────────────────────────────────────────────
    ("h1", "6. Database Changes"),
    ("body",
     "None. No Supabase migration is required for this change set. All new state "
     "(summaries, completeness scores, topics) is held in-memory inside "
     "InterviewContext for the duration of the session and discarded on cleanup. "
     "If post-interview analytics storage is needed in the future, a "
     "studies_question_summaries table can be added, but that is out of scope "
     "for this change."),
    ("space", ""),

    # ── HOW TO TEST ────────────────────────────────────────────────────────────
    ("h1", "7. How to Test"),
    ("h2", "7.1  Unit tests (no Minecraft / LiveKit required)"),
    ("code", """\
cd D:/convo-backend-v2
python -c "
import sys; sys.path.insert(0, 'src')
from convo_backend.analyze.engines.memory_engine import (
    _score_completeness, _extract_keywords, _summarize_extractive
)
from convo_backend.analyze.engines.base import InterviewContext

# Shallow answer
assert _score_completeness(\"I don't know\") < 0.30

# Deep answer
score = _score_completeness(
    'Because I use it daily and specifically the notifications stack '
    'up. For example, I got 12 in one hour. The reason I stopped '
    'using that feature is the noise.'
)
assert score > 0.55, f'Expected >0.55 got {score}'

# Context fields present
ctx = InterviewContext(study_id='t', total_questions=2, questions=[])
assert hasattr(ctx, 'answer_summaries')
assert hasattr(ctx, 'answer_completeness_scores')
assert hasattr(ctx, 'covered_topics')
print('PASS')
" """),
    ("h2", "7.2  Hybrid matcher test"),
    ("body",
     "Start a study with two questions that are lexically different but cover the "
     "same topic. Verify that the matcher still detects the correct question when "
     "the agent paraphrases it. Then check that a literal keyword query (e.g. 'daily') "
     "raises the BM25 score for a frequency question, confirming the hybrid effect."),
    ("h2", "7.3  Live interview integration test"),
    ("bullet", "Apply the 6 agent.py changes from RAG_IMPROVEMENTS.md."),
    ("bullet", "Start a real interview with at least 3 questions."),
    ("bullet", "After answering Q1, check agent logs for: [Memory] Q1 summarized."),
    ("bullet", "Verify the next follow-up from Convo references something specific from the Q1 answer."),
    ("bullet", "Give a one-word answer to a SHORT_ANSWER question. Verify Convo probes for an example."),
    ("bullet", "Give a very detailed answer. Verify Convo moves on without probing further."),
    ("space", ""),

    # ── LONG TERM ROADMAP ──────────────────────────────────────────────────────
    ("h1", "8. Long-Term Roadmap"),
    ("body",
     "The following improvements are recommended for the next quarters "
     "(startup growth perspective):"),
    ("h3", "High priority"),
    ("bullet", "Study Knowledge Base: allow researchers to upload background documents (product briefs, prior research) per study. Chunk and embed them. Convo retrieves the 2-3 most relevant passages during the interview to ask informed, contextual questions rather than generic ones."),
    ("bullet", "Cross-interview theme mining: after a study is complete, embed all participant answers and cluster them. Surface dominant themes and outlier responses to the researcher automatically."),
    ("h3", "Medium priority"),
    ("bullet", "Fine-tune the embedding model on domain-specific question/answer pairs from completed Convo studies. The paraphrase-multilingual-MiniLM-L12-v2 model is general-purpose; a fine-tuned version would improve matching accuracy for interview-specific language."),
    ("bullet", "Replace heuristic completeness scoring with a small classifier trained on researcher-labelled answers (shallow vs thorough). This would be more accurate across languages."),
    ("h3", "Low priority"),
    ("bullet", "Multilingual BM25: the current tokenizer is a plain word-boundary regex. For non-English studies, replace with a language-aware tokenizer (spacy or Stanza) for better keyword extraction in morphologically rich languages."),
    ("bullet", "Real-time topic clustering across concurrent interviews for the same study -- surface emerging themes to the researcher while the study is still running."),
    ("space", ""),

    # ── FOOTER ────────────────────────────────────────────────────────────────
    ("h1", "9. Summary"),
    ("body",
     "Five files were changed (one new, four modified). No migration is required. "
     "The changes address all three identified RAG weaknesses: memory, retrieval "
     "accuracy, and follow-up quality. The integration requires six targeted changes "
     "to agent.py, documented with copy-paste code in RAG_IMPROVEMENTS.md. "
     "All new code is covered by unit-testable pure functions with local fallbacks "
     "so the system degrades gracefully if OpenAI is unavailable."),
]


class PDF(FPDF):
    def header(self):
        pass  # no header

    def footer(self):
        self.set_y(-13)
        self.set_font("Courier", size=8)
        self.set_text_color(120, 120, 120)
        self.cell(0, 8, f"Page {self.page_no()}", align="C")
        self.set_text_color(0, 0, 0)


def make_pdf():
    pdf = PDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_margins(22, 20, 22)

    for kind, text in SECTIONS:
        if kind == "space":
            pdf.ln(4)

        elif kind == "title":
            pdf.set_font("Helvetica", "B", 18)
            pdf.cell(0, 10, text, new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", size=10)
            pdf.ln(2)

        elif kind == "h1":
            pdf.ln(4)
            pdf.set_font("Helvetica", "B", 13)
            pdf.cell(0, 8, text, new_x="LMARGIN", new_y="NEXT")
            # thin rule
            pdf.set_draw_color(0, 0, 0)
            pdf.line(pdf.get_x(), pdf.get_y(), pdf.get_x() + 166, pdf.get_y())
            pdf.ln(2)

        elif kind == "h2":
            pdf.ln(3)
            pdf.set_font("Helvetica", "B", 11)
            pdf.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

        elif kind == "h3":
            pdf.ln(2)
            pdf.set_font("Helvetica", "BI", 10)
            pdf.cell(0, 6, text, new_x="LMARGIN", new_y="NEXT")

        elif kind == "body":
            pdf.set_font("Helvetica", size=10)
            pdf.multi_cell(0, 5.5, text)
            pdf.ln(1)

        elif kind == "bullet":
            pdf.set_font("Helvetica", size=10)
            # indent + bullet
            pdf.set_x(pdf.get_x() + 6)
            pdf.multi_cell(0, 5.5, "- " + text)
            pdf.ln(0.5)

        elif kind == "code":
            pdf.set_font("Courier", size=8)
            pdf.set_fill_color(245, 245, 245)
            for line in text.splitlines():
                pdf.set_x(pdf.get_x() + 4)
                pdf.cell(0, 4.5, line, new_x="LMARGIN", new_y="NEXT", fill=True)
            pdf.ln(2)

    pdf.output(OUTPUT)
    print(f"PDF written to: {OUTPUT}")


if __name__ == "__main__":
    make_pdf()
