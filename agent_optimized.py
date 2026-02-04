"""
Optimized agent implementation with improved performance and reduced resource usage.

Key optimizations:
- Singleton semantic matcher to avoid reloading models
- Batched event processing
- Reduced async task creation
- Efficient state management
- Memory-conscious caching
"""

from __future__ import annotations
import os
import logging
import asyncio
from dotenv import load_dotenv
from livekit import api
from livekit.agents import (
    AutoSubscribe,
    JobContext,
    WorkerOptions,
    cli,
    llm,
)
from livekit.agents.multimodal import MultimodalAgent
from livekit.plugins import openai

from supabase import create_client
from storage.supabase.supabase_client import fetch_study_and_questions
from agent_runtime.agent.prompts import create_interview_guide
from agent_runtime.agent.optimized_question_tracker import (
    OptimizedQuestionTracker,
    OptimizedSemanticMatcher,
    TrackerConfig,
    QuestionState,
    create_optimized_agent_handler,
    monitor_interview_completion
)

load_dotenv(dotenv_path=".env.local")
logger = logging.getLogger("convo-agent-worker")
logger.setLevel(logging.INFO)

# Global semantic matcher instance (singleton pattern)
_global_matcher = None
_global_matcher_lock = asyncio.Lock()


async def get_or_create_matcher(questions):
    """Get or create singleton semantic matcher instance."""
    global _global_matcher
    
    async with _global_matcher_lock:
        if _global_matcher is None:
            config = TrackerConfig(
                similarity_threshold=0.65,
                cache_size_limit=50,
                embedding_model='all-MiniLM-L6-v2'
            )
            _global_matcher = OptimizedSemanticMatcher(questions, config)
            logger.info("Created singleton semantic matcher")
        return _global_matcher


async def entrypoint(ctx: JobContext):
    """Optimized entrypoint with reduced overhead."""
    logger.info(f"Connecting to room {ctx.room.name}")
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    
    # Initialize API client
    async with api.LiveKitAPI(
        os.environ["LIVEKIT_URL"],
        os.environ["LIVEKIT_API_KEY"],
        os.environ["LIVEKIT_API_SECRET"],
    ) as lkapi:
        file_name = f"{ctx.room.name}"
        
        # Configure egress
        egress_req = api.RoomCompositeEgressRequest(
            room_name=ctx.room.name,
            audio_only=False,
            layout="speaker",
            preset=api.EncodingOptionsPreset.H264_720P_30,
            file_outputs=[
                api.EncodedFileOutput(
                    filepath=file_name,
                    azure=api.AzureBlobUpload(
                        account_name=os.environ["AZURE_ACCOUNT_NAME"],
                        account_key=os.environ["AZURE_KEY"],
                        container_name=os.environ["AZURE_CONTAINER_NAME"],
                    )
                ),
            ],
        )
        
        # Start egress with exponential backoff
        egress_info = None
        retry_delay = 2
        max_retries = 5
        
        for retry in range(max_retries):
            try:
                egress_info = await lkapi.egress.start_room_composite_egress(egress_req)
                if egress_info:
                    break
            except Exception as e:
                if retry < max_retries - 1:
                    logger.warning(f"Egress start failed, retry {retry + 1}/{max_retries}: {e}")
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, 30)  # Exponential backoff with cap
                else:
                    logger.error(f"Failed to start egress after {max_retries} retries")
                    return
        
        if not egress_info:
            logger.error("Failed to obtain egress info")
            return
        
        logger.info(f"Started egress with ID: {egress_info.egress_id}")
        
        # Wait for participant
        participant = await ctx.wait_for_participant()
        
        # Run optimized agent
        await run_optimized_multimodal_agent(ctx, participant, egress_info.started_at)


async def run_optimized_multimodal_agent(
    ctx: JobContext,
    participant,
    egress_start_ms: int
):
    """Run multimodal agent with optimized tracking."""
    participant_id = participant.identity
    logger.info(f"Starting optimized agent for participant {participant_id}")
    
    # Fetch configuration
    study, questions, agent, participant_language = fetch_study_and_questions(participant_id)
    
    # Create optimized tracker
    config = TrackerConfig()
    tracker = OptimizedQuestionTracker(ctx, participant_id, len(questions), config)
    
    # Get or create singleton matcher
    matcher = await get_or_create_matcher(questions)
    
    # Create interview prompt
    prompt = create_interview_guide(study, questions, agent, participant_language)
    
    # Initialize model with optimized settings
    model = openai.realtime.RealtimeModel(
        turn_detection=openai.realtime.ServerVadOptions(
            threshold=0.5,
            prefix_padding_ms=300,
            silence_duration_ms=2000
        ),
        instructions=prompt,
        modalities=["audio", "text"]
    )
    
    agent = MultimodalAgent(model=model)
    
    # Create optimized handlers
    questions_asked = set()
    questions_completed = set()
    
    on_speech_committed, on_speech_interrupted = await create_optimized_agent_handler(
        tracker, matcher, questions
    )
    
    # Register handlers
    agent.on("agent_speech_committed", on_speech_committed)
    agent.on("agent_speech_interrupted", on_speech_interrupted)
    
    # Start agent
    agent.start(ctx.room, participant)
    
    # Start single monitoring task (instead of multiple)
    monitor_task = asyncio.create_task(
        monitor_interview_completion(
            tracker, questions, questions_asked, questions_completed, config
        )
    )
    
    # Initial sync
    await tracker.sync_state()
    
    # Initialize conversation
    session = model.sessions[0]
    session.conversation.item.create(
        llm.ChatMessage(
            role="assistant",
            content="Please begin the interaction with the user in a manner consistent with your instructions.",
        )
    )
    session.response.create()
    
    logger.info("Optimized agent initialized and running")


if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
        )
    )