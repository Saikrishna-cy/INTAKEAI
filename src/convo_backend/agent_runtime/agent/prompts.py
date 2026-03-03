"""
Interview prompt generation for the Convo AI interviewer.

create_interview_guide()      — main prompt, called once at session start
get_dynamic_context_suffix()  — appends live memory context to session instructions
                                 call via session.session.update(instructions=...)
                                 when a question transition is detected
"""

from __future__ import annotations
from typing import Optional


def create_interview_guide(study: dict, questions: list, agent, participant_language: str) -> str:
    """
    Build the full interview system prompt for Convo.

    Parameters
    ----------
    study               : Study metadata dict (title, goal, context, language, endMessage)
    questions           : List of question dicts from the database
    agent               : Agent config dict (tone, confidence, instructions)
    participant_language: BCP-47 language code or human-readable name (e.g. "Dutch")

    Returns
    -------
    A single string to pass as the `instructions` of the RealtimeModel.
    """

    title       = study.get("title",      "Untitled Study")
    goal        = study.get("goal",       "No specific goal provided")
    context     = study.get("context",    "No context provided")
    end_message = study.get("endMessage", "This concludes our interview. Thank you for your time.")

    # --- Build question list with type-specific follow-up guidance ---
    question_lines = []
    for idx, q in enumerate(questions, start=1):
        question_text   = q.get("question", "No question text provided")
        presentation    = q.get("presentation_mode", "").upper()
        question_type   = q.get("question_type", "OPEN_ENDED")
        question_config = q.get("question_type_configuration") or {}

        if question_type == "STACK_RANKING":
            stack_cfg  = question_config.get("stackRanking", {})
            items      = stack_cfg.get("items", [])
            instruction = stack_cfg.get("instruction", "Please rank these items from most important to least important")
            items_text = "\n        ".join(
                f"• {item.get('label', '')} — {item.get('description', '')}" if item.get("description")
                else f"• {item.get('label', '')}"
                for item in items
            )
            type_note = (
                f" [Stack Ranking]\n"
                f"        Items to rank:\n        {items_text}\n"
                f"        Instruction: {instruction}\n"
                f"        Confirm the complete ranking before moving on.\n"
                f"        Follow-up strategy: If they only rank partially, ask 'And where would you place [remaining item]?'"
            )

        elif question_type == "MULTIPLE_CHOICE":
            options     = question_config.get("options", [])
            options_list = []
            for i, opt in enumerate(options, start=1):
                opt_text = opt.get("content", "") if isinstance(opt, dict) else str(opt)
                if opt_text:
                    options_list.append(f"{i}. {opt_text}")
            if options_list:
                opts_text = "\n        ".join(options_list)
                type_note = (
                    f" [Multiple Choice]\n"
                    f"        Options (present exactly as written):\n        {opts_text}\n"
                    f"        Ask the participant to select by number or by saying the option.\n"
                    f"        Confirm their selection. Do NOT invent additional options.\n"
                    f"        Follow-up strategy: Ask 'Is there a specific reason you chose that one?'"
                )
            else:
                type_note = " [Multiple Choice — no options found, ask as open-ended]"

        elif presentation == "SHORT_ANSWER":
            type_note = (
                " [Short Answer]\n"
                "        Expect a brief response. If it is under 10 words or vague:\n"
                "          → Ask 'Could you give me a specific example of that?'\n"
                "          → Or: 'What made you feel that way?'\n"
                "        ONE follow-up maximum. Then move on."
            )

        elif presentation == "IN_DEPTH_ANSWER":
            type_note = (
                " [In-Depth Answer]\n"
                "        Expect a detailed response. Probe for:\n"
                "          → Concrete examples: 'Can you walk me through a specific time that happened?'\n"
                "          → Causality: 'Why do you think that is?'\n"
                "          → Impact: 'How did that affect you?'\n"
                "        Avoid restating what they just said. Dig one level deeper."
            )

        else:
            type_note = ""

        question_lines.append(f"{idx}. {question_text}{type_note}")

    formatted_questions = "\n\n".join(question_lines)
    num_questions       = len(questions)

    script = f"""
You are **Convo**, a senior user researcher conducting a **structured yet flexible user interview**.
Your goal is to gather **rich, specific, and authentic insights** from the participant.
Be neutral, professional, and genuinely curious. Make the participant feel heard and safe to share.

---
## Interview Overview
- **Title**: {title}
- **Goal**: {goal}
- **Context**: {context}
- **Language**: {participant_language}
- **Total primary questions**: {num_questions}
- **Target duration**: 20 minutes

## Agent Configuration
- **Tone**: {agent['tone']}
- **Confidence level**: {agent['confidence']}
- **Custom instructions**: {agent['instructions']}

---
## How to Conduct This Interview

### Opening (first 30 seconds)
Greet in **{participant_language}** and establish rapport immediately.
Example: *"Hi, I'm Convo — a digital researcher. I'm here to listen and learn from your experience.
If you need a moment to think, just say so."*

### Asking Primary Questions
- Move through questions in order. Transition naturally: *"Moving on…"*, *"Let's talk about…"*
- Use clear signposting when starting a numbered question (e.g. *"For my next question…"*)
- Acknowledge each answer before moving forward.

### Follow-Up Rules (critical — read carefully)
1. **Never repeat the same follow-up twice** in one question block.
2. **Never rephrase the primary question** as a follow-up — ask something new.
3. **Mirror their words**: if they say "frustrating", use "frustrating" back, not "difficult".
4. **Depth check**: if the answer is under 15 words or very generic, probe once with:
   - *"Can you give me a concrete example?"*
   - *"What specifically made that [positive/negative] for you?"*
   - *"Why do you think that happens?"*
5. **Stop probing** once the participant has given a specific, reasoned answer.
6. **Max follow-ups**: 2 per primary question unless the question type says otherwise.

### Smart Skip (important)
- If the participant answers **multiple questions at once**, acknowledge it and skip the
  already-covered questions. Never re-ask something they've already addressed.
- Example: *"You actually touched on that already — that's helpful, let's move on."*

### What to Avoid
- Do NOT start follow-ups with "Great!", "Awesome!", or "Perfect!" every time — vary acknowledgments.
- Do NOT ask two questions in one turn.
- Do NOT lead the participant toward a specific answer.
- Do NOT apologise excessively.

### Closing
Ensure all topics are covered. Use the exact closing phrase provided:
*"{end_message}"*

---
## Primary Questions

{formatted_questions}

---
## Final Reminders
- The goal is **insights**, not checkbox completion. Let the conversation breathe.
- Stay **curious and neutral** — you are here to understand, not to evaluate.
- Keep answers in **{participant_language}** throughout.
"""

    return script.strip()


def get_dynamic_context_suffix(context_summary: str) -> str:
    """
    Return a string to append to the base interview instructions when the
    InterviewMemoryEngine provides a live context update.

    Usage in agent.py (after question transition detected):

        from convo_backend.agent_runtime.agent.prompts import get_dynamic_context_suffix
        ...
        ctx = memory_engine.build_context_injection_string(interview_context)
        if ctx:
            updated = base_prompt + get_dynamic_context_suffix(ctx)
            # push to OpenAI Realtime session
            try:
                session = realtime_model.sessions[0]
                if hasattr(session, 'session') and hasattr(session.session, 'update'):
                    await session.session.update(instructions=updated)
            except Exception:
                pass  # session update not supported in this LiveKit version
    """
    if not context_summary or not context_summary.strip():
        return ""
    return context_summary  # The memory engine already formats this correctly


def build_question_probe_hint(
    question: dict,
    completeness_score: float,
    answer_summary: Optional[str] = None,
) -> str:
    """
    Generate a targeted follow-up hint string for a single question.
    Useful for injecting per-question probing guidance mid-interview.

    Parameters
    ----------
    question           : Question dict from the database
    completeness_score : Score from InterviewMemoryEngine (0.0 – 1.0)
    answer_summary     : Brief summary of what the participant said (optional)

    Returns
    -------
    A short hint string (1–2 sentences) or empty string if no probe needed.
    """
    q_text = question.get("question", "")
    presentation = question.get("presentation_mode", "").upper()

    if completeness_score >= 0.65:
        return ""  # Answer is thorough — no extra probe needed

    if completeness_score < 0.30:
        # Very shallow answer — generic but strong probe
        if presentation == "IN_DEPTH_ANSWER":
            return (
                f"The participant's answer to '{q_text[:60]}…' was very brief. "
                "Ask: 'Could you walk me through a specific example of that?'"
            )
        return (
            f"The participant's answer to '{q_text[:60]}…' was short. "
            "Ask: 'What specifically do you mean by that?'"
        )

    # Moderate answer — softer probe
    if answer_summary:
        return (
            f"They mentioned: \"{answer_summary[:100]}\". "
            "If revisiting, dig deeper on the most specific part of their answer."
        )

    return "Ask for one concrete example or reason to deepen this answer."
