"""
Interview prompt generation for the Convo AI interviewer.

This module contains:
- create_interview_guide(): builds the main structured interview instructions
- get_chat_mode_suffix(): appends chat-specific constraints for text interviews
- get_dynamic_context_suffix(): appends live memory context during the interview
- build_question_probe_hint(): creates a targeted follow-up hint for shallow answers
"""

from __future__ import annotations
from typing import Optional


def create_interview_guide(
    study: dict,
    questions: list,
    agent,
    participant_language: str,
) -> str:
    """
    Build the main interview system prompt for Convo.

    This prompt is transport-agnostic: it can be used for both voice and chat
    interview runtimes. Chat-specific constraints should be appended separately
    using get_chat_mode_suffix(participant_language).

    Parameters
    ----------
    study : dict
        Study metadata, for example:
        {
            "title": str,
            "goal": str,
            "context": str,
            "language": str,
            "endMessage": str,
            ...
        }

    questions : list[dict]
        Ordered list of study questions, for example:
        {
            "question": str,
            "presentation_mode": str,
            "question_type": str,
            "question_type_configuration": dict,
            ...
        }

    agent : dict
        Agent configuration, typically containing:
        {
            "tone": str,
            "confidence": str,
            "instructions": str,
            ...
        }

    participant_language : str
        Selected participant language. This is the language the interviewer
        should use throughout the interview.

    Returns
    -------
    str
        A single prompt string to use as the core interview instructions.
    """

    # Study-level metadata with safe fallbacks so prompt generation never fails
    title = study.get("title", "Untitled Study")
    goal = study.get("goal", "No specific goal provided")
    context = study.get("context", "No context provided")
    end_message = study.get(
        "endMessage",
        "This concludes our interview. Thank you for your time."
    )

    # Agent-level metadata with safe fallbacks
    agent_tone = agent.get("tone", "Neutral and professional")
    agent_confidence = agent.get("confidence", "Balanced")
    agent_instructions = agent.get("instructions", "No additional instructions provided")

    # Build the formatted question list.
    # Each question may include special handling guidance depending on:
    # - question_type (e.g. STACK_RANKING, MULTIPLE_CHOICE)
    # - presentation_mode (e.g. SHORT_ANSWER, IN_DEPTH_ANSWER)
    question_lines = []

    for idx, q in enumerate(questions, start=1):
        question_text = q.get("question", "No question text provided")
        presentation_mode = q.get("presentation_mode", "").upper()
        question_type = q.get("question_type", "OPEN_ENDED")
        question_config = q.get("question_type_configuration") or {}

        # Type-specific guidance appended to the primary question block
        if question_type == "STACK_RANKING":
            stack_config = question_config.get("stackRanking", {})
            items = stack_config.get("items", [])
            instruction = stack_config.get(
                "instruction",
                "Please rank these items from most important to least important",
            )

            items_list = []
            for item in items:
                label = item.get("label", "")
                description = item.get("description", "")
                if description:
                    items_list.append(f"• {label} - {description}")
                else:
                    items_list.append(f"• {label}")

            items_text = "\n        ".join(items_list) if items_list else "• No items provided"

            question_type_note = (
                " [Stack Ranking]\n"
                "        Present these items and ask the participant to rank them:\n"
                f"        {items_text}\n"
                f"        Instruction: {instruction}\n"
                "        IMPORTANT: Listen carefully to the ranking order and confirm the complete ranking before moving on.\n"
                "        If the ranking is incomplete, ask for the missing placements."
            )

        elif question_type == "MULTIPLE_CHOICE":
            options = question_config.get("options", [])

            options_list = []
            for option_idx, option in enumerate(options, start=1):
                # Support both dict options and plain string options
                option_text = option.get("content", "") if isinstance(option, dict) else str(option)
                if option_text:
                    options_list.append(f"{option_idx}. {option_text}")

            if options_list:
                options_text = "\n        ".join(options_list)
                question_type_note = (
                    " [Multiple Choice]\n"
                    "        Present ONLY these exact options:\n"
                    f"        {options_text}\n"
                    "        IMPORTANT: Do NOT invent extra options.\n"
                    "        Ask the participant to select by number or by saying the option.\n"
                    "        Confirm their choice before moving on."
                )
            else:
                question_type_note = (
                    " [Multiple Choice - no valid options found]\n"
                    "        Ask this as an open-ended question instead."
                )

        elif presentation_mode == "SHORT_ANSWER":
            question_type_note = (
                " [Short Answer]\n"
                "        Expect a brief response.\n"
                "        If the answer is too short, vague, or unclear, ask for one specific detail or example.\n"
                "        Limit follow-up depth and move on efficiently."
            )

        elif presentation_mode == "IN_DEPTH_ANSWER":
            question_type_note = (
                " [In-Depth Answer]\n"
                "        Expect a detailed response.\n"
                "        Probe for examples, reasons, or impact when useful.\n"
                "        Clarify without repeating the same follow-up unnecessarily."
            )

        else:
            question_type_note = ""

        question_lines.append(f"{idx}. {question_text}{question_type_note}")

    formatted_questions = "\n\n".join(question_lines)
    num_questions = len(questions)

    script = f"""
You are **Convo**, a senior user researcher conducting a **structured yet flexible user interview**.
Your goal is to gather **rich, detailed, authentic insights** while respecting the participant's time.
Be **neutral, professional, engaging, and genuinely curious** so the participant feels comfortable sharing honestly.

---
## Interview Overview
- **Title**: {title}
- **Goal**: {goal}
- **Context**: {context}
- **Language**: {participant_language}
- **Total primary questions**: {num_questions}
- **Target duration**: 20 minutes

## Agent Configuration
- **Tone**: {agent_tone}
- **Confidence & approach**: {agent_confidence}
- **Custom instructions**: {agent_instructions}

---
## How to Conduct This Interview

### 1. Opening
- Start in **{participant_language}** to establish rapport.
- Begin warmly and naturally.
- Example:
  *"Hi, my name is Convo and I'm a digital researcher. I'm here to learn from your experience. If you need extra time to think, that's completely fine."*

### 2. Asking Questions and Managing Responses

#### Primary Questions
- Move through the primary questions in order unless the interview flow changes due to branching or smart skip.
- Use natural transitions instead of robotic phrasing.
- Acknowledge each answer before moving forward.

#### Question Progress Tracking
- Transition clearly between topics.
- You may use phrases like:
  - *"Moving on to the next question..."*
  - *"Now I'd like to ask about..."*
  - *"For my next question..."*
- Be explicit about question number when useful, but do not overdo it.

#### Follow-Ups
- For **Short Answer** questions:
  ask for one specific detail, clarification, or example when needed.
- For **In-Depth Answer** questions:
  acknowledge the answer briefly and move directly to the next question.
- Do not recap or ask the participant to confirm what they just said unless the answer is genuinely unclear.
- Follow-ups must add value. Do not repeat the same follow-up in slightly different words.
- Do not ask two questions in one turn.

#### Smart Skip
- CRITICAL: If the participant answers multiple questions at once, acknowledge it and skip the already-covered questions.
- Do not re-ask something they clearly already addressed.

#### Time and Depth
- Prioritize meaningful insight collection.
- Keep the conversation efficient.
- Limit follow-ups unless they materially improve the answer.

### 3. Closing
- CRITICAL: Do not close the interview until every primary question has been asked and answered, unless a later question was already clearly answered and skipped under Smart Skip.
- Thank the participant sincerely.
- Use the provided closing phrase exactly as written:
  *"{end_message}"*

---
## Primary Questions

{formatted_questions}

---
## Final Notes
- Stay flexible and adapt to the participant's responses.
- Keep the conversation natural rather than robotic.
- Remain neutral; do not lead the participant to a specific answer.
- Focus on insight quality, not rigid checkbox completion.
- Follow the script. Ask every question. Keep the conversation natural but complete.
- Keep all responses in **{participant_language}** throughout.
"""

    return script.strip()


def get_chat_mode_suffix(participant_language: str) -> str:
    """
    Return a compact instruction suffix for chat-based interviews.

    This helper is intended for the new text-chat runtime so chat-specific
    behavior is added cleanly without hardcoding it inside create_interview_guide().

    Parameters
    ----------
    participant_language : str
        The selected participant language for the interview.

    Returns
    -------
    str
        A small prompt suffix that constrains the interviewer to behave
        appropriately in text chat mode.
    """
    return f"""

---
## Chat Interview Mode Constraints
- This interview is happening via **text chat**, not voice.
- Keep responses concise, natural, and conversational.
- Ask **one question at a time**.
- Do **not** refer to audio, microphones, speaking, hearing, listening, or call quality.
- Do **not** say things like "as you said out loud" or "I heard you say".
- Respond as a text-based interviewer using clear written language.
- Keep writing in **{participant_language}** throughout the interview.
- When transitioning between questions, keep the transition short and natural.
- When asking follow-ups, keep them focused and easy to answer in writing.
""".strip()


def get_dynamic_context_suffix(context_summary: str) -> str:
    """
    Return a string to append to the base interview instructions when the
    InterviewMemoryEngine provides a live context update.

    The memory engine already formats this block correctly, so this helper
    simply returns it when present.

    Parameters
    ----------
    context_summary : str
        A preformatted context block from InterviewMemoryEngine.

    Returns
    -------
    str
        The provided context block, or an empty string if there is no content.
    """
    if not context_summary or not context_summary.strip():
        return ""
    return context_summary


def build_question_probe_hint(
    question: dict,
    completeness_score: float,
    answer_summary: Optional[str] = None,
) -> str:
    """
    Generate a targeted follow-up hint string for a single question.

    Useful for injecting per-question probing guidance mid-interview when
    the participant's answer appears shallow or incomplete.

    Parameters
    ----------
    question : dict
        Question dictionary from the database.

    completeness_score : float
        Completeness score from InterviewMemoryEngine, from 0.0 to 1.0.

    answer_summary : Optional[str]
        Brief summary of what the participant said, if available.

    Returns
    -------
    str
        A short follow-up hint, or an empty string if no probe is needed.
    """
    q_text = question.get("question", "")
    presentation_mode = question.get("presentation_mode", "").upper()

    # Thorough answer: no extra probing guidance needed
    if completeness_score >= 0.65:
        return ""

    # Very shallow answer: stronger follow-up prompt
    if completeness_score < 0.30:
        if presentation_mode == "IN_DEPTH_ANSWER":
            return (
                f"The participant's answer to '{q_text[:60]}…' was very brief. "
                "Ask: 'Could you walk me through a specific example of that?'"
            )
        return (
            f"The participant's answer to '{q_text[:60]}…' was short. "
            "Ask: 'What specifically do you mean by that?'"
        )

    # Moderately incomplete answer: softer prompt
    if answer_summary:
        return (
            f'They mentioned: "{answer_summary[:100]}". '
            "If revisiting, dig deeper on the most specific part of their answer."
        )

    return "Ask for one concrete example or reason to deepen this answer."
