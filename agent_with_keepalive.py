import asyncio
import logging
import os
import sys
from typing import Annotated

from livekit import agents, rtc
from livekit.agents import AutoSubscribe, JobContext, WorkerOptions, cli, llm
from livekit.agents.voice_assistant import VoiceAssistant

from livekit.plugins import openai, azure, silero

from dotenv import load_dotenv
load_dotenv()

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize Azure TTS and STT plugins
azure_tts = azure.TTS(
    deployment_name="tts-eus",
    azure_endpoint="https://hikaru-v2-openai.openai.azure.com/",
    api_key=os.getenv("AZURE_OPENAI_API_KEY"),
    api_version="2024-08-01-preview",
)

azure_stt = azure.STT(
    speech_region="eastus",
    speech_key=os.getenv("AZURE_SPEECH_API_KEY"),
    sample_rate=24000,
    num_channels=1,
)


async def entrypoint(ctx: JobContext):
    logger.info(f"Starting agent for room {ctx.room.name}")
    
    # Keep-alive task to maintain WebSocket connection
    async def send_keep_alive():
        """Send periodic keep-alive messages to maintain connection"""
        while True:
            try:
                # Send a data packet every 30 seconds
                local_participant = ctx.room.local_participant
                if local_participant and ctx.room.connection_state == rtc.ConnectionState.CONN_CONNECTED:
                    await local_participant.publish_data(
                        payload=b"keep-alive",
                        kind=rtc.DataPacketKind.KIND_RELIABLE,
                        topic="system"
                    )
                    logger.debug("Sent keep-alive packet")
            except Exception as e:
                logger.warning(f"Keep-alive error: {e}")
            
            await asyncio.sleep(30)  # Send every 30 seconds
    
    # Start keep-alive task
    keep_alive_task = asyncio.create_task(send_keep_alive())
    
    try:
        await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
        logger.info(f"Connected to room {ctx.room.name}")
        
        participant = await ctx.wait_for_participant()
        logger.info(f"Participant joined: {participant.identity}")
        
        # Configure the agent with retry logic
        openai_realtime_model = openai.realtime.RealtimeModel(
            voice="ballad",
            api_key=os.getenv("OPENAI_API_KEY"),
            base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            temperature=0.8,
            instructions=os.getenv("SYSTEM_PROMPT", "You are a helpful assistant."),
            turn_detection=openai.realtime.ServerVadOptions(
                threshold=0.8,
                prefix_padding_ms=1000,
                silence_duration_ms=700,
            ),
        )
        
        # Rest of your agent code...
        assistant = VoiceAssistant(
            vad=silero.VAD.load(),
            stt=azure_stt,
            llm=openai_realtime_model,
            tts=azure_tts,
        )
        
        assistant.start(ctx.room)
        
        # Wait for the assistant to finish
        await assistant.wait_for_completion()
        
    except Exception as e:
        logger.error(f"Error in agent: {e}")
        raise
    finally:
        # Clean up keep-alive task
        keep_alive_task.cancel()
        try:
            await keep_alive_task
        except asyncio.CancelledError:
            pass


if __name__ == "__main__":
    # Configure worker with idle handling
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            # Add idle configuration to prevent premature stops
            num_idle_processes=1,  # Keep 1 process running even when idle
            shutdown_process_after_idle_duration=300,  # 5 minutes idle before shutdown
        )
    )