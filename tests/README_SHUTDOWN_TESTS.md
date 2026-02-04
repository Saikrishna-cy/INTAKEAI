# Agent Shutdown Mechanism Test Suite

## Overview

This comprehensive test suite validates the robust cleanup and shutdown functionality added to the LiveKit interview agent to fix "OpenAI S2S connection closed unexpectedly" errors.

## Test Coverage

### Main Test File: `test_agent_shutdown.py`

#### 1. **Normal Completion Tests** (`TestNormalCompletion`)
- ✅ All questions answered, interview ends normally
- ✅ Cleanup called exactly once
- ✅ Correct cleanup sequence order
- ✅ No errors in logs

#### 2. **Early Termination Tests** (`TestEarlyTermination`)
- ✅ Participant disconnects mid-interview
- ✅ Browser closed/refreshed
- ✅ Network interruption handling
- ✅ Immediate cleanup trigger

#### 3. **Timeout Tests** (`TestTimeoutHandling`)
- ✅ 30-minute timeout detection
- ✅ Questions pending at timeout
- ✅ Proper state marking

#### 4. **Signal Handling Tests** (`TestSignalHandling`)
- ✅ SIGTERM signal handling
- ✅ SIGINT signal handling
- ✅ Graceful shutdown

#### 5. **Error Resilience Tests** (`TestErrorResilience`)
- ✅ Exception during agent.stop()
- ✅ Exception during session.close()
- ✅ Network error during cleanup
- ✅ All steps attempted despite errors

#### 6. **Race Condition Tests** (`TestRaceConditions`)
- ✅ Multiple cleanup triggers simultaneously
- ✅ Participant reconnects during cleanup
- ✅ Cleanup while agent is speaking
- ✅ No deadlocks with multiple locks

#### 7. **Resource Leak Tests** (`TestResourceLeaks`)
- ✅ No dangling connections
- ✅ Event handlers removed
- ✅ Background tasks cancelled
- ✅ Memory freed after cleanup

#### 8. **Integration Tests** (`TestIntegration`)
- ✅ Full interview flow with normal end
- ✅ Full interview flow with early exit
- ✅ Multiple interviews in sequence
- ✅ Cleanup idempotency

### Edge Cases File: `test_agent_shutdown_edge_cases.py`

#### Additional Test Categories:
- **Complex Scenarios**: Speech synthesis, queued responses, model inference
- **Memory Management**: Circular references, event handler leaks, buffer cleanup
- **Concurrency**: Thread safety, concurrent events, background threads
- **Error Propagation**: Critical vs non-critical errors, context preservation
- **Recovery Mechanisms**: Retry handlers, connection recovery, partial cleanup
- **State Consistency**: State snapshots, atomic updates, persistence
- **Performance Benchmarks**: Baseline performance, scalability testing

## Installation

### 1. Install Test Dependencies

```bash
cd /Users/rennychan/HikaruV2/convo-backend
source venv_linux/bin/activate  # Activate virtual environment
pip install -r tests/requirements-test.txt
```

### 2. Verify Installation

```bash
pytest --version
python -c "import pytest_asyncio; print('pytest-asyncio installed')"
```

## Running Tests

### Quick Start - Run All Tests

```bash
cd /Users/rennychan/HikaruV2/convo-backend
source venv_linux/bin/activate
python tests/run_shutdown_tests.py
```

### Run Specific Test Categories

```bash
# Normal completion tests only
pytest tests/test_agent_shutdown.py::TestNormalCompletion -v

# Error resilience tests only
pytest tests/test_agent_shutdown.py::TestErrorResilience -v

# Race condition tests only
pytest tests/test_agent_shutdown.py::TestRaceConditions -v
```

### Run with Coverage Report

```bash
# Generate HTML coverage report
pytest tests/test_agent_shutdown.py --cov=agent --cov-report=html

# View report in browser
open htmlcov/index.html
```

### Run Performance Benchmarks

```bash
pytest tests/test_agent_shutdown_edge_cases.py::TestPerformanceBenchmarks -v
```

### Run with Different Verbosity Levels

```bash
# Quiet mode (minimal output)
pytest tests/test_agent_shutdown.py -q

# Verbose mode (detailed output)
pytest tests/test_agent_shutdown.py -v

# Super verbose (show all output)
pytest tests/test_agent_shutdown.py -vv
```

## Test Configuration

### Environment Variables

The tests respect the same environment variables as the main agent:

```bash
# OpenAI retry configuration
export OPENAI_RETRY_MAX_ATTEMPTS=3
export OPENAI_RETRY_RESET_WINDOW_SEC=30
export OPENAI_RETRY_DELAY_SEC=1.5

# Question matcher thresholds
export QUESTION_MATCHER_THRESHOLD=0.65
export QUESTION_MATCHER_THRESHOLD_NON_EN=0.56
```

### Pytest Configuration

Add to `pytest.ini` or `pyproject.toml`:

```ini
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
```

## Understanding Test Results

### Success Output Example

```
✅ All tests passed! The shutdown mechanism is working correctly.

Category Results:
  ✅ Normal Completion: PASSED
  ✅ Early Termination: PASSED
  ✅ Timeout Handling: PASSED
  ✅ Signal Handling: PASSED
  ✅ Error Resilience: PASSED
  ✅ Race Conditions: PASSED
  ✅ Resource Leaks: PASSED
  ✅ Integration: PASSED
```

### Failure Output Example

```
❌ Some tests failed. Please review the output above for details.

Category Results:
  ✅ Normal Completion: PASSED
  ❌ Early Termination: FAILED
    - test_participant_disconnect_triggers_cleanup: AssertionError
```

## Coverage Goals

The test suite aims for:
- **100%** coverage of `cleanup_agent_and_connections()`
- **100%** coverage of all event handlers
- **95%+** coverage of shutdown paths
- **90%+** coverage of error handling branches

## Debugging Failed Tests

### 1. Run Single Test with Debugging

```bash
pytest tests/test_agent_shutdown.py::TestNormalCompletion::test_all_questions_answered_cleanup_once -vv --tb=long
```

### 2. Use Python Debugger

```bash
pytest tests/test_agent_shutdown.py --pdb
```

### 3. Check Logs

```bash
pytest tests/test_agent_shutdown.py --log-cli-level=DEBUG
```

### 4. Run with Markers

```python
# Mark slow tests
@pytest.mark.slow
async def test_long_running():
    ...

# Run without slow tests
pytest -m "not slow"
```

## Continuous Integration

### GitHub Actions Example

```yaml
name: Shutdown Tests

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - uses: actions/setup-python@v2
        with:
          python-version: '3.10'
      - name: Install dependencies
        run: |
          pip install -r requirements.txt
          pip install -r tests/requirements-test.txt
      - name: Run shutdown tests
        run: |
          python tests/run_shutdown_tests.py
      - name: Upload coverage
        uses: codecov/codecov-action@v2
        with:
          file: ./coverage.xml
```

## Troubleshooting

### Issue: Tests hang or timeout

**Solution**: Check for deadlocks in async code. Use pytest timeout:
```bash
pytest tests/test_agent_shutdown.py --timeout=30
```

### Issue: Import errors

**Solution**: Ensure you're in the virtual environment:
```bash
source venv_linux/bin/activate
pip install -e .  # Install package in editable mode
```

### Issue: Flaky tests

**Solution**: Use pytest-rerunfailures:
```bash
pip install pytest-rerunfailures
pytest tests/test_agent_shutdown.py --reruns 3
```

### Issue: Coverage not generating

**Solution**: Install coverage tools:
```bash
pip install pytest-cov coverage
```

## Contributing

When adding new shutdown-related functionality:

1. Add corresponding tests to the appropriate test class
2. Ensure tests cover both success and failure paths
3. Update this README with new test descriptions
4. Run the full test suite before committing
5. Aim for 100% coverage of new code

## Performance Benchmarks

Expected cleanup times:
- Normal completion: < 500ms
- Early termination: < 200ms
- Error recovery: < 1s
- Full cleanup with retries: < 5s

## Contact

For questions about the test suite or shutdown mechanism, refer to the main project documentation or create an issue in the repository.