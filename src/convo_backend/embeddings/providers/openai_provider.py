"""
OpenAI embedding provider.

Role in architecture
--------------------
This module is an implementation of the generic embedding provider contract.

It should contain:
- OpenAI client construction
- OpenAI-specific request/response handling
- rate limiting
- cost tracking
- provider-specific dimensions and pricing

It should NOT contain:
- application-level provider selection
- matcher selection policy
- feature-level orchestration decisions

Those concerns belong in config, factory, and matcher wrapper layers.
"""

import asyncio
import logging
import os
import time
from typing import List, Optional, Dict, Any
import numpy as np
import hashlib
from datetime import datetime, timedelta

from .base import EmbeddingProvider

logger = logging.getLogger("openai-embedding-provider")

try:
    import openai
    from openai import AsyncOpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False
    logger.warning("OpenAI library not available. Install with: pip install openai")


class RateLimiter:
    """Simple rate limiter for API calls."""

    def __init__(self, max_per_minute: int = 3000):
        self.max_per_minute = max_per_minute
        self.calls = []
        self.lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait if necessary to respect rate limits."""
        async with self.lock:
            now = time.time()
            self.calls = [t for t in self.calls if now - t < 60]

            if len(self.calls) >= self.max_per_minute:
                sleep_time = 60 - (now - self.calls[0]) + 0.1
                if sleep_time > 0:
                    logger.debug(f"Rate limit reached, sleeping for {sleep_time:.2f}s")
                    await asyncio.sleep(sleep_time)

            self.calls.append(time.time())


class CostTracker:
    """Track API usage costs."""

    def __init__(self, max_daily_cost: float = 10.0):
        self.max_daily_cost = max_daily_cost
        self.daily_costs: Dict[str, float] = {}
        self.total_tokens = 0
        self.total_requests = 0
        self.lock = asyncio.Lock()

    async def add_usage(self, tokens: int, cost: float) -> bool:
        """
        Add usage and check if within budget.

        Returns
        -------
        bool
            True if within budget, False if exceeded.
        """
        async with self.lock:
            today = datetime.now().strftime("%Y-%m-%d")
            current_cost = self.daily_costs.get(today, 0.0)

            if current_cost + cost > self.max_daily_cost:
                logger.warning(
                    f"Daily cost limit would be exceeded: "
                    f"{current_cost + cost:.4f} > {self.max_daily_cost}"
                )
                return False

            self.daily_costs[today] = current_cost + cost
            self.total_tokens += tokens
            self.total_requests += 1

            cutoff = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
            self.daily_costs = {k: v for k, v in self.daily_costs.items() if k >= cutoff}

            return True

    def get_stats(self) -> Dict[str, Any]:
        """Get usage statistics."""
        today = datetime.now().strftime("%Y-%m-%d")
        return {
            "total_tokens": self.total_tokens,
            "total_requests": self.total_requests,
            "today_cost": self.daily_costs.get(today, 0.0),
            "daily_costs": self.daily_costs,
        }


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """
    OpenAI implementation of the generic embedding provider interface.
    """

    PRICING = {
        "text-embedding-3-small": 0.00002,
        "text-embedding-3-large": 0.00013,
        "text-embedding-ada-002": 0.0001,
    }

    DIMENSIONS = {
        "text-embedding-3-small": 1536,
        "text-embedding-3-large": 3072,
        "text-embedding-ada-002": 1536,
    }

    def __init__(
        self,
        model_name: Optional[str] = None,
        api_key: Optional[str] = None,
        max_retries: int = 3,
        max_daily_cost: float = 10.0,
    ):
        super().__init__(model_name or "text-embedding-3-small")

        if not OPENAI_AVAILABLE:
            raise ImportError("OpenAI library not available. Install with: pip install openai")

        self.api_key = api_key
        self.max_retries = max_retries
        self.client: Optional[AsyncOpenAI] = None
        self.rate_limiter = RateLimiter()
        self.cost_tracker = CostTracker(max_daily_cost)
        self.audit_log = []

    async def initialize(self) -> None:
        """Initialize the OpenAI client."""
        if self._initialized:
            return

        try:
            if not self.api_key:
                self.api_key = os.getenv("OPENAI_API_KEY")

            if not self.api_key:
                raise ValueError("OpenAI API key not provided and OPENAI_API_KEY env var not set")

            self.client = AsyncOpenAI(api_key=self.api_key)
            self._initialized = True
            logger.info(f"Initialized OpenAI embedding provider with model: {self.model_name}")
        except Exception as e:
            logger.error(f"Failed to initialize OpenAI embedding provider: {e}")
            # Close the client if it was partially created to avoid leaking the
            # underlying httpx connection pool.
            if self.client is not None:
                try:
                    asyncio.get_event_loop().run_until_complete(self.client.close())
                except Exception:
                    pass
                self.client = None
            raise

    async def embed_text(self, text: str) -> np.ndarray:
        """Generate embedding for a single text."""
        embeddings = await self.embed_batch([text])
        return embeddings[0]

    async def embed_batch(self, texts: List[str]) -> List[np.ndarray]:
        """Generate embeddings for multiple texts."""
        if not self._initialized:
            await self.initialize()

        total_tokens = sum(self.estimate_tokens(t) for t in texts)
        estimated_cost = (total_tokens / 1000) * self.PRICING.get(self.model_name, 0.0001)

        if not await self.cost_tracker.add_usage(0, 0):
            raise RuntimeError(
                f"Daily cost limit exceeded. Current stats: {self.cost_tracker.get_stats()}"
            )

        await self.rate_limiter.acquire()

        for attempt in range(self.max_retries):
            try:
                start_time = time.time()

                response = await self.client.embeddings.create(
                    model=self.model_name,
                    input=texts,
                    encoding_format="float",
                )

                actual_tokens = response.usage.total_tokens
                actual_cost = (actual_tokens / 1000) * self.PRICING.get(self.model_name, 0.0001)
                await self.cost_tracker.add_usage(actual_tokens, actual_cost)

                self._log_api_call(
                    texts=texts,
                    tokens=actual_tokens,
                    cost=actual_cost,
                    latency=time.time() - start_time,
                    success=True,
                )

                return [np.array(item.embedding) for item in response.data]

            except Exception as e:
                logger.warning(
                    f"OpenAI API error (attempt {attempt + 1}/{self.max_retries}): {e}"
                )

                if attempt < self.max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                else:
                    self._log_api_call(
                        texts=texts,
                        tokens=0,
                        cost=0,
                        latency=0,
                        success=False,
                        error=str(e),
                    )
                    raise

    def get_embedding_dimension(self) -> int:
        """Get embedding dimension for the configured model."""
        return self.DIMENSIONS.get(self.model_name, 1536)

    def get_provider_name(self) -> str:
        """Return provider identifier."""
        return "openai"

    def supports_language(self, language_code: str) -> bool:
        """OpenAI embeddings support most languages."""
        return True

    def estimate_tokens(self, text: str) -> int:
        """Estimate token count roughly for budgeting."""
        return len(text) // 3

    def _log_api_call(
        self,
        texts: List[str],
        tokens: int,
        cost: float,
        latency: float,
        success: bool,
        error: Optional[str] = None,
    ) -> None:
        """Log API call metadata for auditing."""
        text_hashes = [hashlib.sha256(t.encode()).hexdigest()[:8] for t in texts]

        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "model": self.model_name,
            "text_hashes": text_hashes,
            "num_texts": len(texts),
            "tokens": tokens,
            "cost": cost,
            "latency": latency,
            "success": success,
            "error": error,
        }

        self.audit_log.append(log_entry)

        if len(self.audit_log) > 1000:
            self.audit_log = self.audit_log[-1000:]

        if success:
            logger.info(
                f"OpenAI API call: {len(texts)} texts, {tokens} tokens, "
                f"${cost:.6f}, {latency:.2f}s"
            )
        else:
            logger.error(f"OpenAI API call failed: {error}")

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get provider usage statistics."""
        return {
            "cost_tracker": self.cost_tracker.get_stats(),
            "recent_calls": len(self.audit_log),
            "model": self.model_name,
        }

    async def close(self) -> None:
        """Clean up resources."""
        if self.client:
            await self.client.close()
        self.client = None
        self._initialized = False