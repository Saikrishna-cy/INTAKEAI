#!/usr/bin/env python3
"""
Local development wrapper for the agent with smart routing.

This wrapper:
1. Prioritizes local frontend connections (localhost)
2. Can still accept production requests if needed
3. Logs the source of connections for debugging
4. Uses a special metadata tag to identify local vs production traffic
"""

import os
import sys
import logging
from typing import Optional

# Configure local development environment
os.environ["AGENT_ENV"] = "local"
os.environ["LOCAL_AGENT_PRIORITY"] = "true"

# Set up logging before LiveKit can intercept the root logger.
# force=True removes any handlers LiveKit may have already attached.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)

# Optional: Use local embeddings during development to save API costs
# Uncomment the following line to force local embeddings:
# os.environ["EMBEDDING_PROVIDER"] = "local"

logger = logging.getLogger("agent-local-wrapper")

# Import the main agent module
from agent import *
from livekit.agents import JobContext, JobRequest

# Store the original entrypoint
original_entrypoint = entrypoint

async def local_aware_entrypoint(ctx: JobContext):
    """
    Enhanced entrypoint that's aware of local vs production traffic.
    """
    # Log connection details
    room_name = ctx.room.name if ctx.room else "unknown"
    
    # Check if this is a local connection
    # The frontend can pass metadata to identify local connections
    is_local_request = False
    
    try:
        # Check room metadata for local flag
        if ctx.room and ctx.room.metadata:
            import json
            try:
                metadata = json.loads(ctx.room.metadata)
                is_local_request = metadata.get("local_agent", False)
                source = metadata.get("source", "unknown")
                
                if is_local_request:
                    logger.info(f"🏠 LOCAL request from {source} - Room: {room_name}")
                else:
                    logger.info(f"🌍 PRODUCTION request - Room: {room_name}")
                    
            except json.JSONDecodeError:
                pass
    except Exception as e:
        logger.debug(f"Could not parse room metadata: {e}")
    
    # Add development helpers
    if is_local_request or os.getenv("FORCE_LOCAL_MODE") == "true":
        logger.info("Running in LOCAL DEVELOPMENT mode with enhanced debugging")
        # Could add additional debug logging here
    
    # Call the original entrypoint
    await original_entrypoint(ctx)

async def request_handler(req: JobRequest) -> bool:
    """
    Custom request handler that can filter requests based on source.
    Returns True to accept the job, False to reject it.
    """
    logger.info(f"Received job request for room: {req.room.name}")
    
    # Parse room metadata to check source
    try:
        if req.room.metadata:
            import json
            metadata = json.loads(req.room.metadata)
            is_local = metadata.get("local_agent", False)
            
            # In strict local mode, only accept local requests
            if os.getenv("STRICT_LOCAL_MODE") == "true" and not is_local:
                logger.warning(f"Rejecting non-local request in STRICT_LOCAL_MODE")
                return False
                
            # Log the source
            if is_local:
                logger.info(f"✅ Accepting LOCAL request")
            else:
                logger.info(f"✅ Accepting PRODUCTION request (local agent available)")
                
    except Exception as e:
        logger.debug(f"Could not parse metadata: {e}")
    
    # By default, accept all requests (flexible mode)
    return True

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Local development agent with smart routing")
    parser.add_argument("--strict", action="store_true", 
                       help="Only accept local requests (reject production)")
    parser.add_argument("--port", type=int, default=8080,
                       help="Port to listen on (default: 8080)")
    parser.add_argument("--embeddings", choices=["local", "openai", "hybrid"],
                       default=None, help="Override embedding provider")
    
    args, remaining = parser.parse_known_args()
    
    # Apply command line arguments
    if args.strict:
        os.environ["STRICT_LOCAL_MODE"] = "true"
        print("🔒 STRICT MODE: Only accepting local requests")
    else:
        print("🔓 FLEXIBLE MODE: Accepting both local and production requests")
    
    if args.embeddings:
        os.environ["EMBEDDING_PROVIDER"] = args.embeddings
        print(f"📊 Using {args.embeddings} embeddings")
    
    print(f"🚀 Starting local development agent on port {args.port}")
    print("💡 TIP: Your frontend should set room metadata with {\"local_agent\": true} to identify local requests")
    
    # Pass remaining arguments to the CLI
    sys.argv = [sys.argv[0]] + remaining
    
    # Run the agent with our enhanced entrypoint
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=local_aware_entrypoint,
            request_fnc=request_handler,
            port=args.port,
            host="0.0.0.0",  # Accept from any source (flexible)
        )
    )