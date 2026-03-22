"""
Session-level test infrastructure fixtures.
"""
import asyncio

import pytest
import pytest_asyncio
import concurrent.futures.thread as _cft


@pytest_asyncio.fixture(autouse=True)
async def _cancel_orphaned_tasks():
    """
    Cancel any asyncio tasks still pending after each test completes.

    run_multimodal_agent creates fire-and-forget tasks (tracker calls,
    cleanup_agent_and_connections) that are not tracked in background_tasks
    and are not cancelled when agent_task is cancelled. pytest-asyncio 1.3.0
    blocks closing the per-test event loop while these tasks are pending,
    causing the broad test suite to hang in late teardown.
    """
    yield
    current = asyncio.current_task()
    tasks = [t for t in asyncio.all_tasks() if t is not current and not t.done()]
    if tasks:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.fixture(scope="session", autouse=True)
def _force_nonblocking_pool_shutdown():
    """
    Mark all ThreadPoolExecutors as shutdown(wait=False) before session ends,
    so Python's _python_exit atexit finds nothing to join and doesn't hang.

    Three module-level pools exist in this project (_THREAD_POOL in agent.py,
    _LOCAL_THREAD_POOL in local_provider.py, _MATCHER_THREAD_POOL in
    matcher_singleton_universal.py). Python's concurrent.futures._python_exit
    atexit calls shutdown(wait=True) on every live executor via _threads_queues.
    Any running warmup or embedding thread blocks the interpreter from exiting.

    By draining _threads_queues here — before _python_exit fires — we ensure
    all executors are already marked done. Daemon worker threads are killed by
    the OS at process exit without further blocking.
    """
    yield
    for executor in list(_cft._threads_queues.keys()):
        try:
            executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
