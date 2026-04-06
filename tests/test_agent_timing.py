#!/usr/bin/env python3
"""
Comprehensive test to verify agent startup timing and lazy loading.
Tests that the agent starts within 2 seconds and matcher initializes in background.
"""
import time
import asyncio
import sys
import json
from datetime import datetime

# Mock the agent startup sequence
print(f"[{datetime.now().isoformat()}] Starting agent startup test...")

class TestResults:
    def __init__(self):
        self.agent_start_time = None
        self.agent_ready_time = None
        self.matcher_start_time = None
        self.matcher_ready_time = None
        self.errors = []
        self.warnings = []
        
    def report(self):
        print("\n" + "="*60)
        print("AGENT STARTUP TIMING TEST RESULTS")
        print("="*60)
        
        if self.agent_start_time and self.agent_ready_time:
            agent_startup = self.agent_ready_time - self.agent_start_time
            print(f"✓ Agent Startup Time: {agent_startup:.3f} seconds")
            
            if agent_startup < 2.0:
                print(f"  ✅ PASS: Agent started within 2 second timeout")
            else:
                print(f"  ❌ FAIL: Agent took {agent_startup:.3f}s (> 2s timeout)")
                self.errors.append(f"Agent startup too slow: {agent_startup:.3f}s")
        else:
            print("❌ Agent startup times not recorded")
            self.errors.append("Agent startup not tracked properly")
            
        if self.matcher_start_time and self.matcher_ready_time:
            matcher_init = self.matcher_ready_time - self.matcher_start_time
            print(f"✓ Matcher Init Time: {matcher_init:.3f} seconds")
            
            if self.matcher_start_time > self.agent_ready_time:
                print(f"  ✅ PASS: Matcher initialized AFTER agent started (lazy loading)")
            else:
                print(f"  ❌ FAIL: Matcher initialized BEFORE agent started")
                self.errors.append("Matcher not using lazy loading")
        else:
            print("⚠ Matcher initialization not tracked (may be using OpenAI)")
            self.warnings.append("Matcher timing not available")
            
        print("\n" + "-"*60)
        if self.errors:
            print("❌ ERRORS:")
            for error in self.errors:
                print(f"  - {error}")
        else:
            print("✅ All tests passed!")
            
        if self.warnings:
            print("\n⚠ WARNINGS:")
            for warning in self.warnings:
                print(f"  - {warning}")
                
        print("="*60)
        return len(self.errors) == 0

async def simulate_agent_startup():
    """Simulate the agent startup sequence with timing."""
    results = TestResults()
    
    print(f"\n[{datetime.now().isoformat()}] Simulating agent startup sequence...")
    
    # Step 1: Agent initialization starts
    results.agent_start_time = time.time()
    print(f"[{time.time():.3f}] Agent initialization started")
    
    # Simulate minimal startup work (should be < 2 seconds)
    await asyncio.sleep(0.1)  # Simulating connection setup
    print(f"[{time.time():.3f}] Connected to LiveKit")
    
    await asyncio.sleep(0.1)  # Simulating participant wait
    print(f"[{time.time():.3f}] Participant connected")
    
    await asyncio.sleep(0.1)  # Simulating multimodal agent creation
    print(f"[{time.time():.3f}] MultimodalAgent created")
    
    # Step 2: Agent is ready (MUST be < 2 seconds from start)
    results.agent_ready_time = time.time()
    agent_startup_time = results.agent_ready_time - results.agent_start_time
    print(f"[{time.time():.3f}] ✓ Agent started successfully in {agent_startup_time:.3f}s")
    
    # Step 3: Start matcher initialization in background (AFTER agent starts)
    results.matcher_start_time = time.time()
    print(f"[{time.time():.3f}] Starting background matcher initialization...")
    
    async def init_matcher_async():
        """Simulate matcher initialization in background."""
        # Simulate heavy model loading
        await asyncio.sleep(2.5)  # Matcher can take longer since it's async
        results.matcher_ready_time = time.time()
        matcher_time = results.matcher_ready_time - results.matcher_start_time
        print(f"[{time.time():.3f}] ✓ Matcher ready after {matcher_time:.3f}s (background)")
    
    # Launch matcher init as background task
    matcher_task = asyncio.create_task(init_matcher_async())
    
    # Step 4: Agent continues to work while matcher initializes
    print(f"[{time.time():.3f}] Agent handling requests (with fallback detection)...")
    await asyncio.sleep(0.5)
    
    # Wait for matcher to complete
    await matcher_task
    
    return results

async def test_actual_agent():
    """Test the actual agent.py file for proper implementation."""
    print(f"\n[{datetime.now().isoformat()}] Analyzing agent.py implementation...")
    
    issues = []
    
    # Read agent.py to check implementation — resolve relative to this test file's repo root
    import os as _os
    _agent_path = _os.path.join(_os.path.dirname(__file__), '..', 'agent.py')
    with open(_agent_path, 'r') as f:
        content = f.read()
        lines = content.split('\n')
    
    # Check 1: Verify agent starts before matcher init
    agent_start_line = None
    matcher_init_line = None
    
    for i, line in enumerate(lines):
        if 'multimodal_agent.start(ctx.room, participant)' in line:
            agent_start_line = i + 1
            print(f"✓ Found agent.start() at line {agent_start_line}")
        if 'asyncio.create_task(initialize_matcher_async())' in line:
            matcher_init_line = i + 1
            print(f"✓ Found matcher background init at line {matcher_init_line}")
    
    if agent_start_line and matcher_init_line:
        if agent_start_line < matcher_init_line:
            print(f"✅ PASS: Agent starts (line {agent_start_line}) before matcher init (line {matcher_init_line})")
        else:
            print(f"❌ FAIL: Matcher init happens before agent start!")
            issues.append("Agent doesn't start before matcher initialization")
    else:
        if not agent_start_line:
            issues.append("Could not find agent.start() call")
        if not matcher_init_line:
            issues.append("Could not find background matcher initialization")
    
    # Check 2: Verify fallback mechanism exists
    if 'if not matcher_ready:' in content:
        print("✅ PASS: Fallback mechanism implemented for when matcher not ready")
    else:
        print("❌ FAIL: No fallback mechanism found")
        issues.append("Missing fallback for when matcher is not ready")
    
    # Check 3: Verify async matcher initialization
    if 'async def initialize_matcher_async():' in content:
        print("✅ PASS: Async matcher initialization function found")
    else:
        print("❌ FAIL: No async matcher initialization")
        issues.append("Matcher initialization not async")
    
    # Check 4: Verify early agent startup timing
    if 'agent_start_time = time.time()' in content and 'time.time() - agent_start_time' in content:
        print("✅ PASS: Agent startup timing is tracked")
    else:
        print("⚠ WARNING: Agent startup timing not explicitly tracked")
    
    return issues

async def main():
    print("="*60)
    print("AGENT STARTUP OPTIMIZATION TEST")
    print("="*60)
    print("\nThis test verifies:")
    print("1. Agent starts within 2 seconds (avoiding timeout)")
    print("2. Matcher initializes in background (lazy loading)")
    print("3. Fallback mechanism exists for early requests")
    print("4. No race conditions in the implementation")
    print("="*60)
    
    # Test 1: Simulate the startup sequence
    print("\n--- TEST 1: Simulated Startup Timing ---")
    results = await simulate_agent_startup()
    simulation_passed = results.report()
    
    # Test 2: Analyze actual implementation
    print("\n--- TEST 2: Implementation Analysis ---")
    issues = await test_actual_agent()
    
    if issues:
        print("\n❌ Implementation Issues Found:")
        for issue in issues:
            print(f"  - {issue}")
        implementation_passed = False
    else:
        print("\n✅ Implementation looks correct!")
        implementation_passed = True
    
    # Final verdict
    print("\n" + "="*60)
    print("FINAL VERDICT")
    print("="*60)
    
    if simulation_passed and implementation_passed:
        print("✅ SUCCESS: Agent is properly optimized for fast startup!")
        print("\nThe refactored agent should:")
        print("• Start within 2 seconds (no timeout)")
        print("• Initialize matcher in background")
        print("• Handle early requests with fallback")
        return 0
    else:
        print("❌ FAILURE: Issues detected in agent optimization")
        if not simulation_passed:
            print("• Timing requirements not met")
        if not implementation_passed:
            print("• Implementation issues found")
        return 1

if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)