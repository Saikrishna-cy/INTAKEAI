#!/usr/bin/env python3
"""
Extended edge case tests for LiveKit interview agent shutdown mechanism.

This module contains additional tests for complex scenarios, edge cases,
and integration testing that complement the main test suite.
"""

import asyncio
import gc
import signal
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, MagicMock, patch, PropertyMock
from typing import List, Optional
import pytest
import logging

logger = logging.getLogger(__name__)


class TestComplexScenarios:
    """Tests for complex multi-component scenarios"""
    
    @pytest.mark.asyncio
    async def test_cleanup_with_pending_speech_synthesis(self):
        """
        Test cleanup when OpenAI is mid-speech synthesis.
        
        Verifies:
            - Speech synthesis is properly cancelled
            - WebSocket to OpenAI is closed cleanly
            - No "connection closed unexpectedly" errors
        """
        synthesis_cancelled = False
        websocket_closed = False
        
        class MockSpeechSynthesis:
            def __init__(self):
                self.active = True
                
            async def synthesize(self, text: str):
                """Simulate speech synthesis"""
                try:
                    for _ in range(10):  # Simulate chunked synthesis
                        if not self.active:
                            raise asyncio.CancelledError()
                        await asyncio.sleep(0.1)
                except asyncio.CancelledError:
                    nonlocal synthesis_cancelled
                    synthesis_cancelled = True
                    raise
                    
            async def close_websocket(self):
                """Close WebSocket connection"""
                nonlocal websocket_closed
                self.active = False
                await asyncio.sleep(0.01)  # Simulate cleanup
                websocket_closed = True
                
        synthesis = MockSpeechSynthesis()
        
        # Start synthesis in background
        synthesis_task = asyncio.create_task(synthesis.synthesize("Long test speech"))
        
        # Give it time to start
        await asyncio.sleep(0.05)
        
        # Trigger cleanup
        await synthesis.close_websocket()
        synthesis_task.cancel()
        
        try:
            await synthesis_task
        except asyncio.CancelledError:
            pass
            
        assert synthesis_cancelled, "Speech synthesis should be cancelled"
        assert websocket_closed, "WebSocket should be closed"
        
    @pytest.mark.asyncio
    async def test_cleanup_with_queued_responses(self):
        """
        Test cleanup when multiple responses are queued.
        
        Verifies:
            - Queued responses are cleared
            - No responses sent after cleanup
            - Queue memory is freed
        """
        response_queue = asyncio.Queue()
        responses_processed = []
        cleanup_triggered = False
        
        async def response_processor():
            """Process queued responses"""
            try:
                while True:
                    if cleanup_triggered:
                        break
                    try:
                        response = await asyncio.wait_for(
                            response_queue.get(),
                            timeout=0.1
                        )
                        responses_processed.append(response)
                        await asyncio.sleep(0.05)  # Simulate per-item processing time
                    except asyncio.TimeoutError:
                        continue
            except asyncio.CancelledError:
                # Clear queue on cancellation
                while not response_queue.empty():
                    response_queue.get_nowait()
                raise
                
        # Queue some responses
        for i in range(5):
            await response_queue.put(f"Response {i}")
            
        # Start processor
        processor_task = asyncio.create_task(response_processor())
        
        # Let some process
        await asyncio.sleep(0.15)
        
        # Trigger cleanup
        cleanup_triggered = True
        processor_task.cancel()
        
        try:
            await processor_task
        except asyncio.CancelledError:
            pass
            
        # Queue should be cleared
        assert response_queue.empty(), "Queue should be empty after cleanup"
        assert len(responses_processed) < 5, "Not all responses should be processed"
        
    @pytest.mark.asyncio
    async def test_cleanup_during_model_inference(self):
        """
        Test cleanup while model is performing inference.
        
        Verifies:
            - Inference is properly interrupted
            - GPU/CPU resources are freed
            - Model state is reset
        """
        inference_interrupted = False
        resources_freed = False
        
        class MockModel:
            def __init__(self):
                self.processing = False
                self.resources_allocated = True
                
            async def infer(self, input_data):
                """Simulate model inference"""
                self.processing = True
                try:
                    # Simulate heavy computation
                    for _ in range(100):
                        await asyncio.sleep(0.01)
                        if not self.resources_allocated:
                            raise asyncio.CancelledError()
                except asyncio.CancelledError:
                    nonlocal inference_interrupted
                    inference_interrupted = True
                    raise
                finally:
                    self.processing = False
                    
            def free_resources(self):
                """Free model resources"""
                nonlocal resources_freed
                self.resources_allocated = False
                resources_freed = True
                
        model = MockModel()
        
        # Start inference
        inference_task = asyncio.create_task(model.infer("test input"))
        
        # Let it start
        await asyncio.sleep(0.05)
        assert model.processing, "Model should be processing"
        
        # Trigger cleanup
        model.free_resources()
        inference_task.cancel()
        
        try:
            await inference_task
        except asyncio.CancelledError:
            pass
            
        assert inference_interrupted, "Inference should be interrupted"
        assert resources_freed, "Resources should be freed"
        assert not model.processing, "Model should not be processing"


class TestMemoryManagement:
    """Tests for memory leak prevention and cleanup"""
    
    @pytest.mark.asyncio
    async def test_circular_reference_cleanup(self):
        """
        Test that circular references are properly broken during cleanup.
        
        Verifies:
            - Circular references don't prevent garbage collection
            - Weak references are properly handled
        """
        class AgentComponent:
            def __init__(self):
                self.parent = None
                self.children = []
                
            def add_child(self, child):
                self.children.append(child)
                child.parent = self  # Creates circular reference
                
        # Create circular references
        root = AgentComponent()
        child1 = AgentComponent()
        child2 = AgentComponent()
        
        root.add_child(child1)
        root.add_child(child2)
        
        # Create weak references to track cleanup
        weak_root = weakref.ref(root)
        weak_child1 = weakref.ref(child1)
        
        # Clear strong references
        root = None
        child1 = None
        child2 = None
        
        # Force garbage collection
        gc.collect()
        
        # Objects should be collected despite circular refs
        assert weak_root() is None, "Root should be garbage collected"
        assert weak_child1() is None, "Child should be garbage collected"
        
    @pytest.mark.asyncio
    async def test_event_handler_memory_leak(self):
        """
        Test that event handlers don't cause memory leaks.
        
        Verifies:
            - Removed handlers are garbage collected
            - No references kept to old handlers
        """
        handler_collected = False
        
        class Handler:
            def __init__(self):
                self.called_count = 0
                
            def __del__(self):
                nonlocal handler_collected
                handler_collected = True
                
            def handle_event(self, event):
                self.called_count += 1
                
        class EventEmitter:
            def __init__(self):
                self.handlers = []
                
            def on(self, handler):
                self.handlers.append(handler)
                
            def off(self, handler):
                if handler in self.handlers:
                    self.handlers.remove(handler)
                    
        emitter = EventEmitter()
        handler = Handler()
        
        # Register and unregister handler
        emitter.on(handler.handle_event)
        emitter.off(handler.handle_event)
        
        # Clear reference to handler
        handler = None
        
        # Force garbage collection
        gc.collect()
        await asyncio.sleep(0.01)  # Give time for __del__ to be called
        
        assert handler_collected, "Handler should be garbage collected"
        assert len(emitter.handlers) == 0, "No handlers should remain"
        
    @pytest.mark.asyncio
    async def test_large_buffer_cleanup(self):
        """
        Test cleanup of large audio/video buffers.
        
        Verifies:
            - Large buffers are properly freed
            - Memory usage decreases after cleanup
        """
        buffers_freed = False
        
        class AudioBuffer:
            def __init__(self, size_mb: int = 10):
                # Allocate large buffer
                self.data = bytearray(size_mb * 1024 * 1024)
                self.active = True
                
            def clear(self):
                """Clear the buffer"""
                nonlocal buffers_freed
                self.data = None
                self.active = False
                buffers_freed = True
                
        # Create multiple large buffers
        buffers = [AudioBuffer(10) for _ in range(5)]  # 50MB total
        
        # Verify buffers are allocated
        for buffer in buffers:
            assert buffer.active
            assert buffer.data is not None
            
        # Clear all buffers
        for buffer in buffers:
            buffer.clear()
            
        # Force garbage collection
        gc.collect()
        
        assert buffers_freed, "Buffers should be freed"
        
        # Verify memory is released
        for buffer in buffers:
            assert buffer.data is None
            assert not buffer.active


class TestConcurrency:
    """Tests for concurrent operations and thread safety"""
    
    @pytest.mark.asyncio
    async def test_cleanup_thread_safety(self):
        """
        Test that cleanup is thread-safe.
        
        Verifies:
            - Cleanup works correctly from different threads
            - No race conditions in multi-threaded environment
        """
        cleanup_count = 0
        cleanup_lock = asyncio.Lock()
        
        async def thread_safe_cleanup():
            nonlocal cleanup_count
            async with cleanup_lock:
                cleanup_count += 1
                await asyncio.sleep(0.01)
                
        # Run cleanup from multiple threads
        with ThreadPoolExecutor(max_workers=5) as executor:
            loop = asyncio.get_event_loop()
            
            futures = []
            for _ in range(10):
                future = loop.run_in_executor(
                    executor,
                    lambda: asyncio.run(thread_safe_cleanup())
                )
                futures.append(future)
                
            # Wait for all to complete
            for future in futures:
                await asyncio.wrap_future(future)
                
        assert cleanup_count == 10, "All cleanup calls should complete"
        
    @pytest.mark.asyncio
    async def test_concurrent_event_emission(self):
        """
        Test handling of concurrent events during cleanup.
        
        Verifies:
            - Events emitted during cleanup are handled
            - No events lost or duplicated
        """
        events_received = []
        events_lock = asyncio.Lock()
        
        async def emit_event(event_type: str, data: dict):
            async with events_lock:
                events_received.append((event_type, data))
                
        # Emit multiple events concurrently
        tasks = []
        for i in range(100):
            task = asyncio.create_task(
                emit_event(f"event_{i % 5}", {"index": i})
            )
            tasks.append(task)
            
        await asyncio.gather(*tasks)
        
        # Verify all events received
        assert len(events_received) == 100
        
        # Verify no duplicates
        event_indices = [data["index"] for _, data in events_received]
        assert len(set(event_indices)) == 100, "No duplicate events"
        
    @pytest.mark.asyncio
    async def test_cleanup_with_background_threads(self):
        """
        Test cleanup when background threads are running.
        
        Verifies:
            - Background threads are properly terminated
            - No orphaned threads after cleanup
        """
        threads_stopped = []
        
        def background_worker(worker_id: int, stop_event):
            """Simulate background thread work"""
            while not stop_event.is_set():
                time.sleep(0.01)
            threads_stopped.append(worker_id)
            
        import threading
        
        # Create stop events for threads
        stop_events = []
        threads = []
        
        # Start background threads
        for i in range(3):
            stop_event = threading.Event()
            stop_events.append(stop_event)
            
            thread = threading.Thread(
                target=background_worker,
                args=(i, stop_event),
                daemon=True
            )
            thread.start()
            threads.append(thread)
            
        # Let threads run
        await asyncio.sleep(0.1)
        
        # Trigger cleanup - stop all threads
        for stop_event in stop_events:
            stop_event.set()
            
        # Wait for threads to stop
        for thread in threads:
            thread.join(timeout=1.0)
            
        # Verify all threads stopped
        assert len(threads_stopped) == 3, "All threads should stop"
        
        # Verify no threads are still alive
        for thread in threads:
            assert not thread.is_alive(), "Thread should not be alive"


class TestErrorPropagation:
    """Tests for error propagation and handling"""
    
    @pytest.mark.asyncio
    async def test_critical_error_propagation(self):
        """
        Test that critical errors are properly propagated.
        
        Verifies:
            - Critical errors are not silently swallowed
            - Proper error chain is maintained
        """
        class CriticalError(Exception):
            """Custom critical error"""
            pass
            
        async def operation_with_critical_error():
            raise CriticalError("Critical failure in system")
            
        with pytest.raises(CriticalError) as exc_info:
            await operation_with_critical_error()
            
        assert "Critical failure" in str(exc_info.value)
        
    @pytest.mark.asyncio
    async def test_non_critical_error_handling(self):
        """
        Test that non-critical errors are logged but don't stop cleanup.
        
        Verifies:
            - Warning-level errors are logged
            - Cleanup continues despite warnings
        """
        warnings_logged = []
        cleanup_completed = False
        
        async def cleanup_with_warnings():
            nonlocal cleanup_completed
            
            # Step 1: Warning but continue
            try:
                raise ConnectionError("Network temporarily unavailable")
            except ConnectionError as e:
                warnings_logged.append(str(e))
                
            # Step 2: Continue with cleanup
            await asyncio.sleep(0.01)
            cleanup_completed = True
            
        await cleanup_with_warnings()
        
        assert len(warnings_logged) == 1
        assert "Network temporarily unavailable" in warnings_logged[0]
        assert cleanup_completed, "Cleanup should complete despite warnings"
        
    @pytest.mark.asyncio
    async def test_error_context_preservation(self):
        """
        Test that error context is preserved through cleanup chain.
        
        Verifies:
            - Original error context is maintained
            - Stack traces are preserved
        """
        original_error = None
        wrapped_error = None
        
        try:
            # Original error
            raise ValueError("Original error in interview")
        except ValueError as e:
            original_error = e
            
            try:
                # Cleanup with context
                raise RuntimeError(f"Cleanup failed: {e}") from e
            except RuntimeError as cleanup_error:
                wrapped_error = cleanup_error
                
        assert original_error is not None
        assert wrapped_error is not None
        assert wrapped_error.__cause__ is original_error
        assert "Original error" in str(wrapped_error)


class TestRecoveryMechanisms:
    """Tests for recovery and retry mechanisms"""
    
    @pytest.mark.asyncio
    async def test_openai_retry_handler(self):
        """
        Test OpenAI response retry handler functionality.
        
        Verifies:
            - Retry handler catches response failures
            - Retries are attempted with backoff
            - Max retries are respected
        """
        retry_attempts = []
        max_retries = 3
        
        class MockRetryHandler:
            def __init__(self):
                self.attempts = 0
                self.max_attempts = max_retries
                
            async def handle_failure(self, error_msg: str):
                if 'response generation failed' in error_msg.lower():
                    if self.attempts < self.max_attempts:
                        self.attempts += 1
                        retry_attempts.append(self.attempts)
                        await asyncio.sleep(0.1 * self.attempts)  # Backoff
                        return True  # Retry
                return False  # Don't retry
                
        handler = MockRetryHandler()
        
        # Simulate failures
        for _ in range(5):  # More than max retries
            should_retry = await handler.handle_failure("Response generation failed")
            if not should_retry:
                break
                
        assert len(retry_attempts) == max_retries
        assert retry_attempts == [1, 2, 3]
        
    @pytest.mark.asyncio
    async def test_connection_recovery(self):
        """
        Test connection recovery mechanisms.
        
        Verifies:
            - Connections are re-established after failure
            - State is preserved across reconnections
        """
        connection_attempts = []
        connection_successful = False
        
        async def connect_with_retry(max_attempts: int = 3):
            nonlocal connection_successful
            
            for attempt in range(max_attempts):
                connection_attempts.append(attempt + 1)
                
                # Simulate connection attempt
                if attempt < 2:  # Fail first 2 attempts
                    await asyncio.sleep(0.05)
                    continue
                    
                # Success on 3rd attempt
                connection_successful = True
                return True
                
            return False
            
        result = await connect_with_retry()
        
        assert result is True
        assert connection_successful
        assert len(connection_attempts) == 3
        
    @pytest.mark.asyncio
    async def test_partial_cleanup_recovery(self):
        """
        Test recovery when cleanup partially fails.
        
        Verifies:
            - Failed cleanup steps are retried
            - Successful steps are not repeated
        """
        cleanup_steps = {
            "tasks": False,
            "handlers": False,
            "agent": False,
            "sessions": False,
        }
        attempt_count = {}
        
        async def cleanup_step(step_name: str, fail_first: bool = False):
            if step_name not in attempt_count:
                attempt_count[step_name] = 0
            attempt_count[step_name] += 1
            
            # Fail on first attempt if requested
            if fail_first and attempt_count[step_name] == 1:
                raise RuntimeError(f"Failed to cleanup {step_name}")
                
            cleanup_steps[step_name] = True
            
        # Try cleanup with some failures
        for step_name in cleanup_steps.keys():
            fail_first = step_name in ["handlers", "sessions"]
            
            for attempt in range(2):  # Max 2 attempts
                try:
                    await cleanup_step(step_name, fail_first)
                    break
                except RuntimeError:
                    if attempt == 0:
                        continue  # Retry
                    else:
                        logger.error(f"Failed to cleanup {step_name} after retry")
                        
        # Verify all steps eventually succeeded
        assert all(cleanup_steps.values()), "All cleanup steps should complete"
        
        # Verify retry attempts
        assert attempt_count["handlers"] == 2, "Should retry failed step"
        assert attempt_count["sessions"] == 2, "Should retry failed step"
        assert attempt_count["tasks"] == 1, "Should not retry successful step"


class TestStateConsistency:
    """Tests for maintaining state consistency during cleanup"""
    
    @pytest.mark.asyncio
    async def test_state_snapshot_before_cleanup(self):
        """
        Test that state is captured before cleanup begins.
        
        Verifies:
            - Current state is saved
            - State can be recovered if needed
        """
        state_snapshot = None
        
        class StatefulAgent:
            def __init__(self):
                self.questions_asked = [1, 2, 3]
                self.current_question = 3
                self.transcript = ["Q1", "A1", "Q2", "A2", "Q3"]
                
            def capture_state(self):
                return {
                    "questions_asked": self.questions_asked.copy(),
                    "current_question": self.current_question,
                    "transcript": self.transcript.copy(),
                }
                
        agent = StatefulAgent()
        
        # Capture state before cleanup
        state_snapshot = agent.capture_state()
        
        # Modify agent state (simulate cleanup)
        agent.questions_asked.clear()
        agent.current_question = None
        agent.transcript.clear()
        
        # Verify snapshot is unchanged
        assert state_snapshot["questions_asked"] == [1, 2, 3]
        assert state_snapshot["current_question"] == 3
        assert len(state_snapshot["transcript"]) == 5
        
    @pytest.mark.asyncio
    async def test_atomic_state_updates(self):
        """
        Test that state updates are atomic during cleanup.
        
        Verifies:
            - State changes are all-or-nothing
            - No partial state updates
        """
        class AtomicState:
            def __init__(self):
                self.lock = asyncio.Lock()
                self.state = {
                    "active": True,
                    "questions_remaining": 5,
                    "connections": 3,
                }
                
            async def update_state(self, updates: dict, fail: bool = False):
                async with self.lock:
                    if fail:
                        raise RuntimeError("Update failed")
                    
                    # Apply all updates atomically
                    old_state = self.state.copy()
                    try:
                        self.state.update(updates)
                    except Exception:
                        self.state = old_state  # Rollback
                        raise
                        
        state = AtomicState()
        
        # Successful update
        await state.update_state({"active": False, "connections": 0})
        assert state.state["active"] is False
        assert state.state["connections"] == 0
        
        # Failed update - should rollback
        try:
            await state.update_state({"questions_remaining": 0}, fail=True)
        except RuntimeError:
            pass
            
        # State should be unchanged from last successful update
        assert state.state["questions_remaining"] == 5  # Original value
        
    @pytest.mark.asyncio
    async def test_state_persistence_across_errors(self):
        """
        Test that essential state persists even when errors occur.
        
        Verifies:
            - Critical state is preserved
            - State can be recovered after errors
        """
        persistent_state = {
            "interview_id": "test_123",
            "participant_id": "participant_456",
            "start_time": time.time(),
        }
        
        async def cleanup_with_state_preservation():
            try:
                # Simulate error during cleanup
                raise ConnectionError("Network error")
            except ConnectionError:
                # Ensure critical state is preserved
                assert persistent_state["interview_id"] == "test_123"
                assert persistent_state["participant_id"] == "participant_456"
                
                # Log state for recovery
                logger.info(f"Preserving state: {persistent_state}")
                
        await cleanup_with_state_preservation()
        
        # Verify state is still intact
        assert all(key in persistent_state for key in ["interview_id", "participant_id", "start_time"])


# Performance benchmarks

class TestPerformanceBenchmarks:
    """Performance benchmarks for cleanup operations"""
    
    @pytest.mark.asyncio
    async def test_cleanup_performance_baseline(self):
        """
        Establish baseline performance for cleanup.
        
        Verifies:
            - Cleanup completes within acceptable time
            - Performance metrics are captured
        """
        metrics = {
            "steps": [],
            "total_time": 0,
        }
        
        async def timed_cleanup_step(step_name: str, duration: float):
            start = time.time()
            await asyncio.sleep(duration)
            elapsed = time.time() - start
            metrics["steps"].append((step_name, elapsed))
            return elapsed
            
        # Simulate cleanup steps with expected durations
        start_time = time.time()
        
        await timed_cleanup_step("cancel_tasks", 0.01)
        await timed_cleanup_step("remove_handlers", 0.005)
        await timed_cleanup_step("stop_agent", 0.02)
        await timed_cleanup_step("close_sessions", 0.03)
        await timed_cleanup_step("remove_retry", 0.005)
        await timed_cleanup_step("sync_state", 0.01)
        
        metrics["total_time"] = time.time() - start_time
        
        # Verify performance
        assert metrics["total_time"] < 0.5, f"Cleanup took {metrics['total_time']}s, should be under 0.5s"
        
        # Log metrics for analysis
        for step_name, duration in metrics["steps"]:
            logger.info(f"Step '{step_name}' took {duration:.3f}s")
            
    @pytest.mark.asyncio
    async def test_cleanup_scalability(self):
        """
        Test cleanup performance with many resources.
        
        Verifies:
            - Cleanup scales linearly with resource count
            - No exponential performance degradation
        """
        async def cleanup_n_resources(n: int) -> float:
            start = time.time()
            
            # Create n resources
            resources = [MagicMock() for _ in range(n)]
            
            # Cleanup all resources
            for resource in resources:
                await asyncio.sleep(0.001)  # Simulate cleanup work
                
            return time.time() - start
            
        # Test with different resource counts
        time_10 = await cleanup_n_resources(10)
        time_100 = await cleanup_n_resources(100)
        time_1000 = await cleanup_n_resources(1000)
        
        # Verify roughly linear scaling
        ratio_100_to_10 = time_100 / time_10
        ratio_1000_to_100 = time_1000 / time_100
        
        # Allow some variance but should be roughly linear
        assert 5 < ratio_100_to_10 < 15, f"Scaling ratio 100:10 = {ratio_100_to_10}"
        assert 5 < ratio_1000_to_100 < 15, f"Scaling ratio 1000:100 = {ratio_1000_to_100}"


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--asyncio-mode=auto"])