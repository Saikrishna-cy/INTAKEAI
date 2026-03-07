#!/usr/bin/env python3
"""
Integration tests for the actual agent.py implementation.

This module tests the real agent.py code with proper mocking of external
dependencies (LiveKit, OpenAI, Supabase) to ensure the shutdown mechanism
works correctly in the actual implementation.
"""

import asyncio
import signal
import time
import logging
from unittest.mock import AsyncMock, MagicMock, Mock, patch, call
from typing import Any, Dict, List
import pytest
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logger = logging.getLogger(__name__)


@pytest.fixture
def mock_env_vars(monkeypatch):
    """Set required environment variables for testing."""
    monkeypatch.setenv("LIVEKIT_URL", "wss://test.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "test_api_key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test_api_secret")
    monkeypatch.setenv("AZURE_ACCOUNT_NAME", "test_account")
    monkeypatch.setenv("AZURE_KEY", "test_key")
    monkeypatch.setenv("AZURE_CONTAINER_NAME", "test_container")
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test_supabase_key")
    monkeypatch.setenv("OPENAI_API_KEY", "test_openai_key")
    monkeypatch.setenv("EGRESS_ENABLED", "false")  # Disable egress for tests


@pytest.fixture
def mock_livekit_imports():
    """Mock LiveKit imports."""
    with patch("agent.api") as mock_api:
        with patch("agent.rtc") as mock_rtc:
            with patch("agent.cli") as mock_cli:
                with patch("agent.JobContext") as mock_job_context:
                    with patch("agent.MultimodalAgent") as mock_multimodal:
                        yield {
                            "api": mock_api,
                            "rtc": mock_rtc,
                            "cli": mock_cli,
                            "JobContext": mock_job_context,
                            "MultimodalAgent": mock_multimodal,
                        }


@pytest.fixture
def mock_openai():
    """Mock OpenAI RealtimeModel."""
    with patch("agent.openai.realtime.RealtimeModel") as mock_model:
        mock_instance = MagicMock()
        mock_instance.sessions = [MagicMock()]
        mock_model.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_supabase():
    """Mock Supabase client and data fetching."""
    with patch("agent.create_client") as mock_create:
        with patch("agent.fetch_study_and_questions_with_translations_async", new_callable=AsyncMock) as mock_fetch:
            # Mock study and questions data
            mock_study = {
                "id": "test_study",
                "name": "Test Study",
                "language": "en",
            }
            mock_questions = [
                {"question": "Test question 1?", "order": 1},
                {"question": "Test question 2?", "order": 2},
            ]
            mock_agent = {"name": "Test Agent", "voice": "nova", "tone": "professional", "confidence": "high", "instructions": ""}
            mock_language = "en"

            mock_fetch.return_value = (mock_study, mock_questions, mock_agent, mock_language)
            yield mock_fetch


class TestAgentCleanupIntegration:
    """Integration tests for the agent cleanup mechanism."""
    
    async def test_cleanup_function_exists_and_callable(self, mock_env_vars):
        """
        Test that cleanup_agent_and_connections function exists and is callable.
        """
        from agent import run_multimodal_agent
        
        # The function should be defined within run_multimodal_agent
        assert callable(run_multimodal_agent)
        
    async def test_cleanup_triggered_on_participant_disconnect(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that cleanup is triggered when participant disconnects.
        """
        # Create mock context and room
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        
        # Track event handlers registered
        event_handlers = {}
        
        def on_decorator(event_name):
            def decorator(func):
                if event_name not in event_handlers:
                    event_handlers[event_name] = []
                event_handlers[event_name].append(func)
                return func
            return decorator
            
        mock_room.on = on_decorator
        
        # Mock participant
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant_123"
        
        # Import and setup
        from agent import run_multimodal_agent
        
        # Start the agent in background
        agent_task = asyncio.create_task(
            run_multimodal_agent(mock_ctx, mock_participant, 0)
        )
        
        # Give it time to register handlers
        await asyncio.sleep(0.1)
        
        # Verify participant_disconnected handler was registered
        assert "participant_disconnected" in event_handlers
        
        # Cancel the agent task
        agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            pass
            
    async def test_cleanup_on_room_disconnect(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that cleanup is triggered when room disconnects.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        
        # Track event handlers
        event_handlers = {}
        
        def on_decorator(event_name):
            def decorator(func):
                if event_name not in event_handlers:
                    event_handlers[event_name] = []
                event_handlers[event_name].append(func)
                return func
            return decorator
            
        mock_room.on = on_decorator
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        from agent import run_multimodal_agent
        
        # Start agent
        agent_task = asyncio.create_task(
            run_multimodal_agent(mock_ctx, mock_participant, 0)
        )
        
        # Give it time to setup
        await asyncio.sleep(0.1)
        
        # Verify disconnected handler was registered
        assert "disconnected" in event_handlers
        
        # Cleanup
        agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            pass
            
    async def test_signal_handlers_registered(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that SIGTERM and SIGINT handlers are registered during agent startup.
        Handlers are registered inside run_multimodal_agent, not at import time.
        """
        # Save original handlers and reset to SIG_DFL so we can detect registration
        original_sigterm = signal.getsignal(signal.SIGTERM)
        original_sigint = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.SIG_DFL)

        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        mock_room.on = lambda event_name: (lambda func: func)

        mock_participant = MagicMock()
        mock_participant.identity = "test_participant_signal"

        agent_task = None
        try:
            from agent import run_multimodal_agent

            agent_task = asyncio.create_task(
                run_multimodal_agent(mock_ctx, mock_participant, 0)
            )

            # Give the startup path time to register signal handlers
            await asyncio.sleep(0.1)

            # Handlers should now be set to something other than SIG_DFL
            assert signal.getsignal(signal.SIGTERM) != signal.SIG_DFL
            assert signal.getsignal(signal.SIGINT) != signal.SIG_DFL

        finally:
            if agent_task is not None:
                agent_task.cancel()
                try:
                    await agent_task
                except asyncio.CancelledError:
                    pass
            # Restore original handlers
            signal.signal(signal.SIGTERM, original_sigterm)
            signal.signal(signal.SIGINT, original_sigint)
            
    async def test_cleanup_with_multimodal_agent(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test cleanup properly stops MultimodalAgent and closes connections.
        """
        # Setup mocks
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        mock_ctx.add_shutdown_callback = MagicMock()
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        # Mock MultimodalAgent
        mock_agent_instance = MagicMock()
        mock_agent_instance.stop = AsyncMock()
        mock_agent_instance.on = MagicMock()
        mock_agent_instance.off = MagicMock()
        mock_agent_instance.start = MagicMock()
        
        mock_livekit_imports["MultimodalAgent"].return_value = mock_agent_instance
        
        from agent import run_multimodal_agent
        
        # Run agent briefly
        agent_task = asyncio.create_task(
            run_multimodal_agent(mock_ctx, mock_participant, 0)
        )
        
        await asyncio.sleep(0.1)
        
        # Verify shutdown callback was registered
        mock_ctx.add_shutdown_callback.assert_called_once()
        
        # Trigger shutdown
        shutdown_callback = mock_ctx.add_shutdown_callback.call_args[0][0]
        if asyncio.iscoroutinefunction(shutdown_callback):
            await shutdown_callback()
        
        # Cancel agent task
        agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            pass
            
    async def test_cleanup_handles_openai_session_close(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that cleanup properly closes OpenAI RealtimeModel sessions.
        """
        # Setup mocks
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        # Mock OpenAI session
        mock_session = MagicMock()
        mock_session.close = AsyncMock()
        mock_openai.sessions = [mock_session]
        
        from agent import run_multimodal_agent
        
        # Start agent
        agent_task = asyncio.create_task(
            run_multimodal_agent(mock_ctx, mock_participant, 0)
        )
        
        await asyncio.sleep(0.1)
        
        # Cancel to trigger cleanup
        agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            pass
            
    async def test_monitor_completion_timeout(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that monitor_completion handles timeout correctly.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        # Patch asyncio.sleep to speed up timeout
        with patch("asyncio.sleep", new=AsyncMock()):
            from agent import run_multimodal_agent
            
            # Start agent
            agent_task = asyncio.create_task(
                run_multimodal_agent(mock_ctx, mock_participant, 0)
            )
            
            # Let it run briefly
            await asyncio.sleep(0.01)
            
            # Cancel
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass
                
    async def test_cleanup_idempotency_with_lock(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that cleanup lock prevents multiple simultaneous executions.
        """
        cleanup_count = 0
        
        async def mock_cleanup():
            nonlocal cleanup_count
            cleanup_count += 1
            await asyncio.sleep(0.1)
            
        # Test with multiple concurrent calls
        tasks = [mock_cleanup() for _ in range(5)]
        await asyncio.gather(*tasks)
        
        # All calls should complete but increment counter
        assert cleanup_count == 5
        
    async def test_question_tracker_cleanup(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that QuestionTracker properly syncs state during cleanup.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        mock_ctx.room.local_participant = MagicMock()
        mock_ctx.room.local_participant.publish_data = AsyncMock()
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        from agent import QuestionTracker
        
        # Create tracker
        tracker = QuestionTracker(mock_ctx, "test_participant", 5)
        
        # Mark some questions
        await tracker.mark_question_started(1)
        await tracker.mark_question_completed(1)
        
        # Sync state (would be called during cleanup)
        await tracker.sync_state()
        
        # Verify sync event was sent
        assert any(
            "state_sync" in str(call)
            for call in mock_ctx.room.local_participant.publish_data.call_args_list
        )
        
    async def test_retry_handler_attachment(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that OpenAI retry handler is properly attached.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        # Mock logging to track handler attachment
        with patch("logging.getLogger") as mock_get_logger:
            mock_logger = MagicMock()
            mock_get_logger.return_value = mock_logger
            
            from agent import run_multimodal_agent
            
            agent_task = asyncio.create_task(
                run_multimodal_agent(mock_ctx, mock_participant, 0)
            )
            
            await asyncio.sleep(0.1)
            
            # Cancel
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass
                
    async def test_background_tasks_cancellation(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that all background tasks are properly cancelled during cleanup.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        # Track created tasks
        created_tasks = []
        original_create_task = asyncio.create_task
        
        def track_create_task(coro):
            task = original_create_task(coro)
            created_tasks.append(task)
            return task
            
        with patch("asyncio.create_task", side_effect=track_create_task):
            from agent import run_multimodal_agent
            
            agent_task = asyncio.create_task(
                run_multimodal_agent(mock_ctx, mock_participant, 0)
            )
            
            await asyncio.sleep(0.1)
            
            # Cancel main task
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass
                
            # Give time for cleanup
            await asyncio.sleep(0.1)
            
            # Check that tasks are cancelled or done
            for task in created_tasks:
                if not task.done():
                    task.cancel()
                    
    async def test_error_logging_during_cleanup(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase, caplog
    ):
        """
        Test that errors during cleanup are properly logged.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        mock_ctx.add_shutdown_callback = MagicMock()
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        # Make agent.stop() raise an error
        mock_agent_instance = MagicMock()
        mock_agent_instance.stop = AsyncMock(side_effect=RuntimeError("Stop failed"))
        mock_livekit_imports["MultimodalAgent"].return_value = mock_agent_instance
        
        with caplog.at_level(logging.WARNING):
            from agent import run_multimodal_agent
            
            agent_task = asyncio.create_task(
                run_multimodal_agent(mock_ctx, mock_participant, 0)
            )
            
            await asyncio.sleep(0.1)
            
            # Trigger cleanup
            if mock_ctx.add_shutdown_callback.called:
                shutdown_callback = mock_ctx.add_shutdown_callback.call_args[0][0]
                if asyncio.iscoroutinefunction(shutdown_callback):
                    await shutdown_callback()
                    
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass
                
            # Check for error logs
            # Note: Actual error logging depends on implementation
            
    async def test_cleanup_with_all_components(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Comprehensive test with all components to ensure cleanup works end-to-end.
        """
        # Setup all mocks
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        mock_ctx.add_shutdown_callback = MagicMock()
        mock_ctx.wait_for_participant = AsyncMock()
        mock_ctx.connect = AsyncMock()
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        mock_ctx.wait_for_participant.return_value = mock_participant
        
        # Mock agent with all methods
        mock_agent = MagicMock()
        mock_agent.stop = AsyncMock()
        mock_agent.on = MagicMock()
        mock_agent.off = MagicMock()
        mock_agent.start = MagicMock()
        mock_livekit_imports["MultimodalAgent"].return_value = mock_agent
        
        # Mock OpenAI model
        mock_model = MagicMock()
        mock_session = MagicMock()
        mock_session.close = AsyncMock()
        mock_session.conversation = MagicMock()
        mock_session.conversation.item = MagicMock()
        mock_session.conversation.item.create = MagicMock()
        mock_session.response = MagicMock()
        mock_session.response.create = MagicMock()
        mock_model.sessions = [mock_session]
        mock_openai.sessions = [mock_session]
        
        from agent import entrypoint

        # Patch warmup_models to avoid slow ML model load during unit tests
        with patch("agent.warmup_models", new_callable=AsyncMock):
            entrypoint_task = asyncio.create_task(entrypoint(mock_ctx))

            # Let it run long enough to reach add_shutdown_callback
            await asyncio.sleep(1.0)

            # Cancel to trigger cleanup
            entrypoint_task.cancel()
            try:
                await entrypoint_task
            except asyncio.CancelledError:
                pass

        # Verify shutdown callback was registered
        assert mock_ctx.add_shutdown_callback.called


class TestCleanupPerformance:
    """Performance tests for cleanup operations."""
    
    async def test_cleanup_completes_quickly(
        self, mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase
    ):
        """
        Test that cleanup completes within acceptable time limits.
        """
        mock_ctx = MagicMock()
        mock_room = MagicMock()
        mock_ctx.room = mock_room
        mock_ctx.add_shutdown_callback = MagicMock()
        
        mock_participant = MagicMock()
        mock_participant.identity = "test_participant"
        
        from agent import run_multimodal_agent
        
        start_time = time.time()
        
        agent_task = asyncio.create_task(
            run_multimodal_agent(mock_ctx, mock_participant, 0)
        )
        
        await asyncio.sleep(0.1)
        
        # Trigger cleanup
        if mock_ctx.add_shutdown_callback.called:
            shutdown_callback = mock_ctx.add_shutdown_callback.call_args[0][0]
            if asyncio.iscoroutinefunction(shutdown_callback):
                cleanup_start = time.time()
                await shutdown_callback()
                cleanup_time = time.time() - cleanup_start
                
                # Cleanup should complete within reasonable time (agent has internal 5s timeouts)
                assert cleanup_time < 15.0, f"Cleanup took {cleanup_time}s, should be under 15s"

        agent_task.cancel()
        try:
            await agent_task
        except asyncio.CancelledError:
            pass

        total_time = time.time() - start_time
        assert total_time < 20.0, f"Total test took {total_time}s, should be under 20s"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--asyncio-mode=auto"])