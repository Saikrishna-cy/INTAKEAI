from __future__ import annotations
import time
import os
import logging
import asyncio
from dotenv import load_dotenv
from datetime import datetime
from livekit import api
from livekit import rtc 
from livekit.agents import (
    AutoSubscribe,
    JobContext,
    WorkerOptions,
    cli,
    llm,
)
from livekit.agents.multimodal import MultimodalAgent
from livekit.plugins import openai

from livekit import rtc
from livekit.agents import JobContext, WorkerOptions, cli, stt, transcription
from livekit.agents.worker import WorkerPermissions

from supabase import create_client

from storage.supabase.supabase_client import fetch_study_and_questions
from agent_runtime.agent.prompts import create_interview_guide

from typing import Annotated

load_dotenv(dotenv_path=".env.local")
logger = logging.getLogger("convo-agent-worker")
logger.setLevel(logging.INFO)


async def entrypoint(ctx: JobContext):
    logger.info(f"connecting to room {ctx.room.name}")
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

    async with api.LiveKitAPI(
            os.environ["LIVEKIT_URL"],
            os.environ["LIVEKIT_API_KEY"],
            os.environ["LIVEKIT_API_SECRET"],
    ) as lkapi:
        file_name = f"{ctx.room.name}"
        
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
        
        # egress_info = await lkapi.egress.start_room_composite_egress(egress_req)
        
        egress_info = None
        max_retries = 15
        retry_count = 0

        while retry_count < max_retries:
            try:
                egress_info = await lkapi.egress.start_room_composite_egress(egress_req)
                if egress_info is not None:
                    break
            except Exception as e:
                logger.warning(f"Room not found, retrying in 5 seconds: {e}")
                await asyncio.sleep(5)
                retry_count += 1
        else:
            logger.error("Max retries reached. Room not found.")
            return

        if egress_info is None:
            logger.error("Failed to obtain egress info.")
            return

        egress_start_time = egress_info.started_at
        logger.info("Started egress at: " + str(egress_start_time))
        logger.info(f"Started audio egress with egress ID: {egress_info}")
        logger.info(f"Started audio egress with egress ID: {egress_info.egress_id}")

        participant = await ctx.wait_for_participant()

        run_multimodal_agent(ctx, participant, egress_start_time)

    logger.info("agent started")


def run_multimodal_agent(ctx: JobContext, participant: rtc.RemoteParticipant, egress_start_ms: int):
    ### participant.identity is the id of the studies_participant_responses table
    participant_id = participant.identity
    
    logger.info("starting multimodal agent for " + participant_id)
    
    study, questions, agent, participant_language = fetch_study_and_questions(participant_id)
    
    logger.info(str(study))
    logger.info(str(questions))
    
    prompt = create_interview_guide(study, questions, agent, participant_language)

    model = openai.realtime.RealtimeModel(
        turn_detection=openai.realtime.ServerVadOptions(
            threshold=0.5,
            prefix_padding_ms=300,
            silence_duration_ms=2000
        ),
        instructions=(
            prompt
        ),
        modalities=["audio", "text"]
    )
    agent = MultimodalAgent(model=model)
    agent.start(ctx.room, participant)

    session = model.sessions[0]
    session.conversation.item.create(
        llm.ChatMessage(
            role="assistant",
            content="Please begin the interaction with the user in a manner consistent with your instructions.",
        ))
    session.response.create()



if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
        )
    )
