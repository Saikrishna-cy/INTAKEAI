#!/usr/bin/env python3
"""
Monitor the startup timing of the LiveKit agent to identify the 45-second delay.
"""

import time
import sys
import os
from datetime import datetime
from livekit.agents import JobContext, WorkerOptions, cli
import logging
import asyncio

# Configure detailed logging
logging.basicConfig(
    level=logging.DEBUG,
    format='%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)s | %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)

# Track timing
startup_time = time.time()
timing_events = []

def log_event(event_name: str):
    """Log a timing event."""
    elapsed = time.time() - startup_time
    timing_events.append((elapsed, event_name))
    logger.info(f"⏱️  [{elapsed:6.2f}s] {event_name}")

# Log immediately
log_event("Script started")

# Import agent module
log_event("Importing agent module...")
from agent import warmup_models
log_event("Agent module imported")

async def test_entrypoint(ctx: JobContext):
    """Test entrypoint that logs timing information."""
    log_event(f"Entrypoint called - Room: {ctx.room.name}")
    
    # Test warmup
    log_event("Starting warmup_models()...")
    await warmup_models()
    log_event("Warmup completed")
    
    # Test connection
    log_event("Attempting to connect to room...")
    from livekit.agents import AutoSubscribe
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    log_event("Connected to room")
    
    # Log participant info
    participants = list(ctx.room.remote_participants.values())
    log_event(f"Found {len(participants)} participants")
    
    # Wait a bit to see if there are more delays
    log_event("Waiting 5 seconds to observe any additional delays...")
    await asyncio.sleep(5)
    log_event("Test complete")
    
    # Print summary
    print("\n" + "="*60)
    print("TIMING SUMMARY")
    print("="*60)
    
    last_time = 0
    for elapsed, event in timing_events:
        delta = elapsed - last_time
        print(f"{elapsed:6.2f}s (+{delta:5.2f}s) | {event}")
        last_time = elapsed
    
    # Identify slow segments
    print("\n" + "="*60)
    print("SLOW SEGMENTS (>5 seconds)")
    print("="*60)
    
    last_time = 0
    found_slow = False
    for elapsed, event in timing_events:
        delta = elapsed - last_time
        if delta > 5:
            print(f"⚠️  {delta:5.2f}s delay before: {event}")
            found_slow = True
        last_time = elapsed
    
    if not found_slow:
        print("✓ No slow segments detected")
    
    print("\n" + "="*60)
    print(f"Total time: {elapsed:.2f} seconds")
    print("="*60)

if __name__ == "__main__":
    log_event("Starting worker...")
    
    # Load environment variables
    if os.path.exists('.env.local'):
        from dotenv import load_dotenv
        load_dotenv('.env.local')
        log_event("Loaded .env.local")
    
    # Configure worker
    log_event("Configuring WorkerOptions...")
    options = WorkerOptions(
        entrypoint_fnc=test_entrypoint,
        job_memory_warn_mb=2000,
        job_memory_limit_mb=4000,
    )
    log_event("WorkerOptions configured")
    
    # Run the worker
    log_event("Starting CLI app...")
    cli.run_app(options)