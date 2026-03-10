"""
Advanced monitoring for MultimodalAgent speech using transcription events.
This module provides semantic question tracking for interview agents.
"""

import asyncio
import logging
from typing import Set, Optional, List, Dict
from datetime import datetime

logger = logging.getLogger("agent-monitor")


async def monitor_agent_speech_semantic(tracker, model, questions, ctx):
    """
    Monitor agent speech using semantic matching to track question progression.
    
    This implementation monitors the room's transcription events to detect
    when specific questions are being asked and answered.
    """
    from convo_backend.analyze.semantic_matching.semantic_matcher import SemanticQuestionMatcher
    
    logger.info("[QuestionTracker] Starting semantic question tracking")
    
    # Initialize semantic matcher
    matcher = SemanticQuestionMatcher(questions, similarity_threshold=0.5)
    
    # State tracking
    questions_asked = set()
    questions_completed = set()
    current_question = None
    last_agent_text = ""
    last_user_text = ""
    waiting_for_answer = False
    
    # Subscribe to transcription events from the room
    room = ctx.room
    
    def on_transcription_received(segments: List, participant, track):
        """Handle transcription segments from participants."""
        nonlocal last_agent_text, last_user_text, current_question, waiting_for_answer
        
        if not segments:
            return
            
        # Get the participant identity
        is_agent = "agent" in participant.identity.lower() or participant == room.local_participant
        
        # Combine all final segments
        text = " ".join([seg['text'] for seg in segments if seg.get('final', False)])
        
        if not text:
            return
        
        logger.debug(f"[QuestionTracker] {'Agent' if is_agent else 'User'} transcription: {text[:100]}...")
        
        if is_agent:
            # Agent is speaking
            if text != last_agent_text:
                last_agent_text = text
                
                # Check if this is a follow-up question
                is_follow_up = matcher.is_follow_up_question(text)
                
                # Try to identify which question is being asked
                detected_question = matcher.find_question_in_speech(text)
                
                if detected_question and not is_follow_up:
                    # New main question detected
                    if detected_question not in questions_asked:
                        logger.info(f"[QuestionTracker] Question {detected_question} started (semantic match)")
                        asyncio.create_task(tracker.mark_question_started(detected_question))
                        questions_asked.add(detected_question)
                        current_question = detected_question
                        waiting_for_answer = True
                    elif detected_question != current_question:
                        # Moving to a new question - mark previous as complete
                        if current_question and current_question not in questions_completed:
                            logger.info(f"[QuestionTracker] Question {current_question} completed (new question started)")
                            asyncio.create_task(tracker.mark_question_completed(current_question))
                            questions_completed.add(current_question)
                        
                        # Start the new question
                        if detected_question not in questions_asked:
                            asyncio.create_task(tracker.mark_question_started(detected_question))
                            questions_asked.add(detected_question)
                        current_question = detected_question
                        waiting_for_answer = True
                elif is_follow_up:
                    logger.debug("[QuestionTracker] Follow-up question detected, maintaining current question state")
        else:
            # User is speaking (answering)
            if text != last_user_text:
                last_user_text = text
                
                # User has provided an answer
                if waiting_for_answer and len(text.split()) > 3:  # Substantial answer
                    logger.debug(f"[QuestionTracker] User answered question {current_question}")
                    waiting_for_answer = False
    
    # Set up event listener
    room.on("transcription_received", on_transcription_received)
    
    try:
        # Initial delay for agent to start
        await asyncio.sleep(2)
        
        # Monitor until all questions are completed or timeout
        timeout = 60 * 30  # 30 minutes max
        start_time = asyncio.get_event_loop().time()
        
        while len(questions_completed) < len(questions):
            await asyncio.sleep(1)
            
            # Check for timeout
            if asyncio.get_event_loop().time() - start_time > timeout:
                logger.warning("[QuestionTracker] Monitoring timeout reached")
                break
            
            # Check if interview is ending (all questions asked but not all marked complete)
            if len(questions_asked) == len(questions) and not waiting_for_answer:
                # Mark current question as complete if needed
                if current_question and current_question not in questions_completed:
                    logger.info(f"[QuestionTracker] Question {current_question} completed (final)")
                    await tracker.mark_question_completed(current_question)
                    questions_completed.add(current_question)
        
        # Final sync
        await tracker.sync_state()
        logger.info(f"[QuestionTracker] Monitoring complete. Questions completed: {questions_completed}")
        
    except Exception as e:
        logger.error(f"[QuestionTracker] Error in semantic monitoring: {e}")
        import traceback
        logger.error(traceback.format_exc())
    finally:
        # Clean up event listener
        room.off("transcription_received", on_transcription_received)