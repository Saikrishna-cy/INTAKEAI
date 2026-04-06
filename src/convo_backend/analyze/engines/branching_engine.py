"""
BranchingEngine — Conditional question flow based on participant responses.

Evaluates branching rules after each user utterance. Rules can be defined
per-study in the database or configured via the Convo frontend. The engine
modifies the question order in InterviewContext so the orchestrator picks
up the changes automatically.

Branching decisions can depend on:
  - Sentiment scores (from SentimentEngine)
  - Keyword presence/absence in participant answers
  - Answer length (short vs. detailed responses)
  - Custom evaluators (extensible)
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Dict, List, Optional, Set

from convo_backend.analyze.engines.base import (
    BaseEngine,
    BranchCondition,
    BranchConditionType,
    BranchRule,
    EngineResult,
    InterviewContext,
)

logger = logging.getLogger("convo-engine-branching")


class BranchingEngine(BaseEngine):
    """Evaluates branching rules and modifies question flow in real-time."""

    def __init__(self):
        super().__init__("branching")
        self._prompt_update_callback = None  # async (instruction_update: str) -> None

    def set_prompt_update_callback(self, callback) -> None:
        """
        Register an async callback invoked when a rule fires and modifies the flow.
        Signature: async def callback(instruction_update: str) -> None
        """
        self._prompt_update_callback = callback

    async def initialize(self, context: InterviewContext) -> None:
        """Load branching rules from study configuration."""
        if not context.question_order:
            context.question_order = list(range(1, context.total_questions + 1))

        rules = self._load_rules_from_study(context)
        context.branch_rules = rules

        self._initialized = True
        self.logger.info(
            f"[Branching] Initialized with {len(rules)} rules, {context.total_questions} questions"
        )

    def _load_rules_from_study(self, context: InterviewContext) -> List[BranchRule]:
        """
        Load branching rules from the study's question configuration.

        Fix #13: Each rule and condition is now parsed inside a try/except so a
        single malformed DB record cannot crash the entire engine.
        """
        rules = []
        for idx, q in enumerate(context.questions, start=1):
            q_rules = q.get("branching_rules", [])
            if not q_rules:
                continue

            for r in q_rules:
                try:
                    conditions = []
                    for c in r.get("conditions", []):
                        try:
                            cond_type = BranchConditionType(c.get("type", "custom"))
                        except ValueError:
                            cond_type = BranchConditionType.CUSTOM

                        # Fix #13: guard type conversions that would raise on bad DB data
                        try:
                            threshold = float(c.get("threshold", 0.0))
                        except (TypeError, ValueError):
                            self.logger.warning(
                                f"[Branching] Invalid threshold '{c.get('threshold')}' "
                                f"in Q{idx} rule — defaulting to 0.0"
                            )
                            threshold = 0.0

                        conditions.append(BranchCondition(
                            condition_type=cond_type,
                            threshold=threshold,
                            keywords=[str(k).lower() for k in c.get("keywords", [])],
                            custom_evaluator=c.get("custom_evaluator"),
                        ))

                    # Fix #13: guard int conversion on skip_questions list
                    skip_list: List[int] = []
                    for sq in r.get("skip_questions", []):
                        try:
                            skip_list.append(int(sq))
                        except (TypeError, ValueError):
                            self.logger.warning(
                                f"[Branching] Invalid skip_question value '{sq}' in Q{idx} — ignored"
                            )

                    # Fix #13: guard priority conversion
                    try:
                        priority = int(r.get("priority", 0))
                    except (TypeError, ValueError):
                        priority = 0

                    # Fix #13: ensure add_questions is a list
                    add_questions = r.get("add_questions", [])
                    if not isinstance(add_questions, list):
                        self.logger.warning(
                            f"[Branching] add_questions for Q{idx} is not a list — ignored"
                        )
                        add_questions = []

                    rule = BranchRule(
                        rule_id=r.get("rule_id", f"rule_{idx}_{len(rules)}"),
                        source_question_index=idx,
                        conditions=conditions,
                        condition_logic=r.get("condition_logic", "AND"),
                        skip_questions=skip_list,
                        add_questions=add_questions,
                        goto_question=r.get("goto_question"),
                        priority=priority,
                    )
                    rules.append(rule)

                except Exception as exc:
                    self.logger.warning(
                        f"[Branching] Skipping malformed rule at Q{idx}: {exc}"
                    )
                    continue

        rules.sort(key=lambda r: r.priority, reverse=True)
        return rules

    async def process_agent_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Agent speech doesn't trigger branching — pass through."""
        return EngineResult(engine_name=self.name, success=True, data={"skipped": True})

    async def process_user_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Evaluate branching rules after participant responds."""
        if not context.branch_rules:
            return EngineResult(
                engine_name=self.name,
                success=True,
                data={
                    "no_rules": True,
                    "reason": "study_has_no_branching_rules",
                },
            )

        current_q = context.current_question_index
        if current_q is None:
            return EngineResult(engine_name=self.name, success=True, data={"no_current_question": True})

        applicable_rules = [r for r in context.branch_rules if r.source_question_index == current_q]
        if not applicable_rules:
            return EngineResult(engine_name=self.name, success=True, data={"no_applicable_rules": True})

        triggered = []
        for rule in applicable_rules:
            # Check-and-mark under lock atomically to prevent double-fire if two
            # utterance tasks run concurrently and both pass the check before either
            # appends to triggered_rules inside _apply_rule.
            async with context._lock:
                if rule.rule_id in context.triggered_rules:
                    continue
                if not self._evaluate_rule(rule, text, context):
                    continue
                context.triggered_rules.append(rule.rule_id)
                triggered.append(rule)
            # Apply outside the lock so the async prompt callback doesn't hold it.
            await self._apply_rule(rule, context, skip_triggered_append=True)

        return EngineResult(
            engine_name=self.name,
            success=True,
            data={
                "rules_evaluated": len(applicable_rules),
                "rules_triggered": [r.rule_id for r in triggered],
                "question_order": context.question_order[:],
                "skipped_by_branch": sorted(context.questions_skipped_by_branch),
                # Include dynamic questions so the frontend can display newly added follow-ups
                "dynamic_questions": [
                    {
                        "index": dq.get("_dynamic_index"),
                        "question": dq.get("question", "")[:80],
                        "inserted_by": dq.get("_inserted_by_rule", ""),
                    }
                    for dq in context.dynamic_questions
                ],
            },
        )

    def _evaluate_rule(self, rule: BranchRule, user_text: str, context: InterviewContext) -> bool:
        """Evaluate whether a rule's conditions are met."""
        results = []
        for condition in rule.conditions:
            met = self._evaluate_condition(condition, user_text, context)
            results.append(met)

        if rule.condition_logic == "OR":
            return any(results)
        return all(results)  # Default: AND

    def _evaluate_condition(self, condition: BranchCondition, user_text: str, context: InterviewContext) -> bool:
        """Evaluate a single condition."""
        ct = condition.condition_type
        text_lower = user_text.lower()
        current_q = context.current_question_index

        latest_question_sentiment = None
        if current_q is not None:
            latest_for_question = context.question_sentiments.get(current_q, [])
            if latest_for_question:
                latest_question_sentiment = latest_for_question[-1]

        if ct == BranchConditionType.SENTIMENT_BELOW:
            if latest_question_sentiment:
                return latest_question_sentiment.score < condition.threshold
            return False

        elif ct == BranchConditionType.SENTIMENT_ABOVE:
            if latest_question_sentiment:
                return latest_question_sentiment.score > condition.threshold
            return False

        elif ct == BranchConditionType.KEYWORD_PRESENT:
            return any(kw in text_lower for kw in condition.keywords)

        elif ct == BranchConditionType.KEYWORD_ABSENT:
            return not any(kw in text_lower for kw in condition.keywords)

        elif ct == BranchConditionType.ANSWER_LENGTH_SHORT:
            word_count = len(user_text.split())
            return word_count < int(condition.threshold) if condition.threshold > 0 else word_count < 15

        elif ct == BranchConditionType.ANSWER_LENGTH_LONG:
            word_count = len(user_text.split())
            return word_count > int(condition.threshold) if condition.threshold > 0 else word_count > 50

        elif ct == BranchConditionType.ANSWER_COMPLETENESS_BELOW:
            if current_q is None:
                return False
            completeness = context.answer_completeness_scores.get(current_q, 0.0)
            return completeness < condition.threshold

        elif ct == BranchConditionType.ANSWER_COMPLETENESS_ABOVE:
            if current_q is None:
                return False
            completeness = context.answer_completeness_scores.get(current_q, 0.0)
            return completeness > condition.threshold

        elif ct == BranchConditionType.SMART_SKIP_DETECTED:
            if current_q is None:
                return False
            if condition.keywords:
                return any(str(idx) in condition.keywords for idx in context.questions_skipped_by_user)
            return bool(context.questions_skipped_by_user)

        elif ct == BranchConditionType.CUSTOM:
            self.logger.warning(
                f"[Branching] Custom condition '{condition.custom_evaluator}' is not implemented "
                f"— evaluating to False. Rules using this condition will never fire."
            )
            return False

        return False

    def _build_branch_instruction(
        self,
        applied_skips: List[int],
        applied_add_questions: List[dict],
        applied_goto: Optional[int],
    ) -> str:
        """Build a plain-text instruction block from the actions that were actually applied.

        Uses the post-apply state rather than the raw rule so the LLM prompt
        never reflects actions that were rejected (e.g. self-skips, invalid
        goto targets).
        """
        lines = [
            "\n\n---",
            "## Interview Flow Update (applied by conditional branching rule)",
            "",
        ]

        if applied_skips:
            skipped_labels = ", ".join(f"Q{q}" for q in sorted(applied_skips))
            lines.append(
                f"Questions {skipped_labels} have been removed from the interview "
                f"based on the participant's response."
            )
            lines.append("Do NOT ask these questions — they are no longer relevant.")

        if applied_add_questions:
            lines.append("")
            lines.append("You must now ask the following follow-up question(s) before moving on:")
            for dq in applied_add_questions:
                q_text = dq.get("question", "").strip()
                if q_text:
                    lines.append(f'  - "{q_text}"')

        if applied_goto is not None:
            lines.append(f"\nContinue directly with question {applied_goto} next.")

        lines.append("---\n")
        return "\n".join(lines)

    async def _apply_rule(self, rule: BranchRule, context: InterviewContext, skip_triggered_append: bool = False) -> None:
        """Apply a triggered rule to modify the question flow."""
        # Track what is actually applied so the prompt reflects reality, not the raw rule.
        applied_skips: List[int] = []
        applied_add_questions: List[dict] = []
        applied_goto: Optional[int] = None

        async with context._lock:
            if not skip_triggered_append:
                context.triggered_rules.append(rule.rule_id)

            if rule.skip_questions:
                # Guard: a rule cannot skip the question that triggered it
                valid_skips = [q for q in rule.skip_questions if q != rule.source_question_index]
                if len(valid_skips) < len(rule.skip_questions):
                    self.logger.warning(
                        f"[Branching] Rule '{rule.rule_id}' tried to skip its own source "
                        f"Q{rule.source_question_index} — ignored"
                    )
                context.questions_skipped_by_branch.update(valid_skips)
                applied_skips = valid_skips
                self.logger.info(
                    f"[Branching] Rule '{rule.rule_id}' skipping questions: {valid_skips}"
                )

            if rule.add_questions:
                insert_after = rule.source_question_index
                for i, dq in enumerate(rule.add_questions):
                    dynamic_idx = context.total_questions + len(context.dynamic_questions) + 1
                    dq["_dynamic_index"] = dynamic_idx
                    dq["_inserted_by_rule"] = rule.rule_id
                    dq["_insert_after"] = insert_after
                    context.dynamic_questions.append(dq)
                    applied_add_questions.append(dq)

                    try:
                        pos = context.question_order.index(insert_after) + 1 + i
                        context.question_order.insert(pos, dynamic_idx)
                    except ValueError:
                        context.question_order.append(dynamic_idx)

                self.logger.info(
                    f"[Branching] Rule '{rule.rule_id}' added {len(rule.add_questions)} dynamic questions"
                )

            if rule.goto_question is not None:
                target = rule.goto_question
                if target in context.questions_asked or target in context.questions_completed:
                    self.logger.warning(
                        f"[Branching] Rule '{rule.rule_id}' cannot goto Q{target} "
                        f"— already asked/completed"
                    )
                elif target in context.question_order:
                    context.question_order.remove(target)
                    current_pos = (
                        context.question_order.index(rule.source_question_index)
                        if rule.source_question_index in context.question_order
                        else 0
                    )
                    context.question_order.insert(current_pos + 1, target)
                    applied_goto = target
                    self.logger.info(
                        f"[Branching] Rule '{rule.rule_id}' jumping to question {target}"
                    )

        if self._prompt_update_callback:
            instruction = self._build_branch_instruction(applied_skips, applied_add_questions, applied_goto)
            try:
                await self._prompt_update_callback(instruction)
            except Exception as exc:
                self.logger.warning(f"[Branching] Prompt update callback failed: {exc}")

    async def shutdown(self) -> None:
        """Clean up resources."""
        self.logger.info("[Branching] Shutdown complete")
