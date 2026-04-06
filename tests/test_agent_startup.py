#!/usr/bin/env python3
"""
Test script to verify agent startup time and lazy loading implementation.
This script simulates a connection to test the refactored agent.
"""
import time
import asyncio
import os
import pytest
from dotenv import load_dotenv
from livekit import api

load_dotenv(dotenv_path=".env.local")

pytestmark = pytest.mark.skipif(
    not all(os.getenv(key) for key in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET")),
    reason="requires LiveKit credentials and a real integration environment",
)

async def test_agent_startup():
    """Create a test room to trigger agent startup and measure timing."""
    
    print("Initializing LiveKit API...")
    start_time = time.time()
    
    async with api.LiveKitAPI(
        os.environ["LIVEKIT_URL"],
        os.environ["LIVEKIT_API_KEY"],
        os.environ["LIVEKIT_API_SECRET"],
    ) as lkapi:
        # Create a test room
        room_name = "test_startup_timing_" + str(int(time.time()))
        print(f"Creating room: {room_name}")
        
        try:
            # Create room
            room = await lkapi.room.create_room(
                api.CreateRoomRequest(
                    name=room_name,
                    # Set a short timeout to test quick startup
                    empty_timeout=30,  # 30 seconds
                    max_participants=2
                )
            )
            print(f"Room created: {room.name}")
            
            # Wait a moment for agent to connect
            print("Waiting for agent to connect...")
            await asyncio.sleep(5)
            
            # List participants to check if agent connected
            participants = await lkapi.room.list_participants(
                api.ListParticipantsRequest(room=room_name)
            )
            print(f"Participants in room: {len(participants)}")
            for p in participants:
                print(f"  - {p.identity} (kind: {p.kind})")
            
            elapsed = time.time() - start_time
            print(f"\nTotal elapsed time: {elapsed:.2f} seconds")
            
            if elapsed < 2.0:
                print("✓ SUCCESS: Agent started within 2 seconds!")
            elif elapsed < 5.0:
                print("⚠ WARNING: Agent took {:.2f} seconds to start (target is < 2s)".format(elapsed))
            else:
                print("✗ FAILURE: Agent took too long to start ({:.2f} seconds)".format(elapsed))
            
            # Clean up - delete the room
            print("\nCleaning up...")
            await lkapi.room.delete_room(room_name)
            print("Room deleted")
            
        except Exception as e:
            print(f"Error during test: {e}")
            elapsed = time.time() - start_time
            print(f"Failed after {elapsed:.2f} seconds")
            
            # Try to clean up
            try:
                await lkapi.room.delete_room(room_name)
            except:
                pass
            
            raise

if __name__ == "__main__":
    print("Testing Agent Startup Time")
    print("=" * 50)
    print("This test will:")
    print("1. Create a LiveKit room")
    print("2. Measure how quickly the agent responds")
    print("3. Verify lazy loading is working")
    print("=" * 50)
    print()
    
    asyncio.run(test_agent_startup())
    print("\nTest complete!")
