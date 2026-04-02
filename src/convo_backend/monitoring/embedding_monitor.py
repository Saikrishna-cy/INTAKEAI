"""
Monitoring and alerting for embedding providers.
Tracks performance, costs, and errors.
"""

import os
import time
import json
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from dataclasses import dataclass, asdict
import aiohttp

logger = logging.getLogger("embedding-monitor")


@dataclass
class EmbeddingMetrics:
    """Container for embedding metrics."""
    timestamp: str
    provider: str
    total_requests: int = 0
    total_tokens: int = 0
    total_cost: float = 0.0
    avg_latency_ms: float = 0.0
    error_count: int = 0
    error_rate: float = 0.0
    accuracy: float = 0.0
    
    def to_dict(self) -> Dict:
        return asdict(self)


class EmbeddingMonitor:
    """Monitor embedding provider performance and costs."""
    
    def __init__(self):
        self.metrics = {}
        self.request_times = []
        self.error_counts = {"total": 0, "by_type": {}}
        self.token_usage = []
        self.cost_total = 0.0
        self.start_time = time.time()
        
        # Configuration
        self.cost_alert_threshold = float(os.getenv("OPENAI_MONTHLY_LIMIT", "50.00"))
        self.accuracy_threshold = float(os.getenv("ACCURACY_ALERT_THRESHOLD", "0.80"))
        self.alert_webhook = os.getenv("COST_ALERT_WEBHOOK")
        
        # Tracking
        self.monthly_cost = 0.0
        self.daily_costs = {}
        self.provider = os.getenv("EMBEDDING_PROVIDER", "local")
    
    async def record_request(
        self,
        latency_ms: float,
        tokens: int = 0,
        success: bool = True,
        error_type: Optional[str] = None
    ):
        """Record a single embedding request."""
        self.request_times.append(latency_ms)
        
        if not success:
            self.error_counts["total"] += 1
            if error_type:
                self.error_counts["by_type"][error_type] = \
                    self.error_counts["by_type"].get(error_type, 0) + 1
        
        if tokens > 0:
            self.token_usage.append(tokens)
            # Calculate cost (OpenAI pricing)
            cost = (tokens / 1000) * 0.00002
            self.cost_total += cost
            self.monthly_cost += cost
            
            # Track daily
            today = datetime.now().strftime("%Y-%m-%d")
            self.daily_costs[today] = self.daily_costs.get(today, 0) + cost
            
            # Check for cost alerts
            if self.monthly_cost > self.cost_alert_threshold:
                await self.send_alert(
                    "COST_THRESHOLD_EXCEEDED",
                    f"Monthly cost ${self.monthly_cost:.2f} exceeds limit ${self.cost_alert_threshold:.2f}"
                )
    
    async def record_match_result(self, expected: Any, actual: Any):
        """Record matching accuracy."""
        # This would be called by the matcher to track accuracy
        pass
    
    def get_current_metrics(self) -> EmbeddingMetrics:
        """Get current metrics snapshot."""
        total_requests = len(self.request_times)
        
        metrics = EmbeddingMetrics(
            timestamp=datetime.now().isoformat(),
            provider=self.provider,
            total_requests=total_requests,
            total_tokens=sum(self.token_usage),
            total_cost=self.cost_total,
            avg_latency_ms=sum(self.request_times) / len(self.request_times) if self.request_times else 0,
            error_count=self.error_counts["total"],
            error_rate=self.error_counts["total"] / total_requests if total_requests > 0 else 0,
            accuracy=0.0  # Would be calculated from match results
        )
        
        return metrics
    
    async def send_alert(self, alert_type: str, message: str):
        """Send alert to configured webhook."""
        if not self.alert_webhook:
            logger.warning(f"Alert not sent (no webhook): {alert_type} - {message}")
            return
        
        payload = {
            "alert_type": alert_type,
            "message": message,
            "timestamp": datetime.now().isoformat(),
            "provider": self.provider,
            "metrics": self.get_current_metrics().to_dict()
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(self.alert_webhook, json=payload) as response:
                    if response.status == 200:
                        logger.info(f"Alert sent: {alert_type}")
                    else:
                        logger.error(f"Failed to send alert: {response.status}")
        except Exception as e:
            logger.error(f"Error sending alert: {e}")
    
    def log_metrics(self):
        """Log current metrics."""
        metrics = self.get_current_metrics()
        
        logger.info(f"""
        Embedding Metrics Summary
        ========================
        Provider: {metrics.provider}
        Total Requests: {metrics.total_requests}
        Total Tokens: {metrics.total_tokens}
        Total Cost: ${metrics.total_cost:.6f}
        Avg Latency: {metrics.avg_latency_ms:.1f}ms
        Error Rate: {metrics.error_rate:.1%}
        Monthly Cost: ${self.monthly_cost:.2f}
        """)
    
    def export_metrics(self, filepath: str = "embedding_metrics.json"):
        """Export metrics to file."""
        metrics = self.get_current_metrics()
        
        export_data = {
            "snapshot": metrics.to_dict(),
            "daily_costs": self.daily_costs,
            "error_breakdown": self.error_counts["by_type"],
            "latency_percentiles": {
                "p50": self._percentile(self.request_times, 50),
                "p95": self._percentile(self.request_times, 95),
                "p99": self._percentile(self.request_times, 99)
            } if self.request_times else {}
        }
        
        try:
            with open(filepath, "w") as f:
                json.dump(export_data, f, indent=2)
            logger.info(f"Metrics exported to {filepath}")
        except Exception as e:
            logger.error(f"[EmbeddingMonitor] Failed to export metrics to {filepath}: {e}")
    
    def _percentile(self, data: list, percentile: int) -> float:
        """Calculate percentile value."""
        if not data:
            return 0.0
        sorted_data = sorted(data)
        index = int(len(sorted_data) * percentile / 100)
        return sorted_data[min(index, len(sorted_data) - 1)]
    
    async def start_monitoring_loop(self, interval: int = 300):
        """Start background monitoring loop (logs metrics every N seconds)."""
        while True:
            await asyncio.sleep(interval)
            self.log_metrics()
            
            # Export metrics hourly
            if int(time.time()) % 3600 < interval:
                self.export_metrics()
            
            # Reset monthly cost at month boundary
            if datetime.now().day == 1 and datetime.now().hour == 0:
                self.monthly_cost = 0.0
                logger.info("Monthly cost counter reset")


# Global monitor instance and its background task reference.
# The task reference must be kept alive — a GC'd task is silently cancelled.
# _monitor_lock prevents two concurrent callers from both seeing _monitor=None
# and creating duplicate monitoring loops.
_monitor = None
_monitor_task = None
_monitor_lock = asyncio.Lock()

async def get_monitor_async() -> EmbeddingMonitor:
    """Get or create global monitor instance (async, lock-protected)."""
    global _monitor, _monitor_task
    if _monitor is None:
        async with _monitor_lock:
            if _monitor is None:
                _monitor = EmbeddingMonitor()
                _monitor_task = asyncio.create_task(_monitor.start_monitoring_loop())
                _monitor_task.add_done_callback(lambda t: (
                    logger.warning(f"[EmbeddingMonitor] Monitoring loop ended unexpectedly: {t.exception()}")
                    if not t.cancelled() and t.exception() else None
                ))
    return _monitor

def get_monitor() -> EmbeddingMonitor:
    """Get or create global monitor instance (sync, best-effort — prefer get_monitor_async in async contexts)."""
    global _monitor, _monitor_task
    if _monitor is None:
        _monitor = EmbeddingMonitor()
        try:
            _monitor_task = asyncio.create_task(_monitor.start_monitoring_loop())
            _monitor_task.add_done_callback(lambda t: (
                logger.warning(f"[EmbeddingMonitor] Monitoring loop ended unexpectedly: {t.exception()}")
                if not t.cancelled() and t.exception() else None
            ))
        except RuntimeError:
            # No running event loop — monitoring task will be started later
            logger.debug("[EmbeddingMonitor] No event loop running; monitoring task deferred")
    return _monitor


# Integration hooks for providers
class MonitoredEmbeddingProvider:
    """Wrapper to add monitoring to any embedding provider."""
    
    def __init__(self, provider, monitor: Optional[EmbeddingMonitor] = None):
        self.provider = provider
        self.monitor = monitor or get_monitor()
    
    async def embed_text(self, text: str):
        """Monitored text embedding."""
        start = time.time()
        tokens = 0
        success = True
        error_type = None
        
        try:
            result = await self.provider.embed_text(text)
            
            # Get token count if available
            if hasattr(self.provider, 'last_token_count'):
                tokens = self.provider.last_token_count
            
            return result
            
        except Exception as e:
            success = False
            error_type = type(e).__name__
            raise
            
        finally:
            latency_ms = (time.time() - start) * 1000
            await self.monitor.record_request(
                latency_ms=latency_ms,
                tokens=tokens,
                success=success,
                error_type=error_type
            )
    
    async def embed_batch(self, texts: list):
        """Monitored batch embedding."""
        start = time.time()
        tokens = 0
        success = True
        error_type = None
        
        try:
            result = await self.provider.embed_batch(texts)
            
            # Get token count if available
            if hasattr(self.provider, 'last_token_count'):
                tokens = self.provider.last_token_count
            
            return result
            
        except Exception as e:
            success = False
            error_type = type(e).__name__
            raise
            
        finally:
            latency_ms = (time.time() - start) * 1000
            await self.monitor.record_request(
                latency_ms=latency_ms,
                tokens=tokens,
                success=success,
                error_type=error_type
            )
    
    def __getattr__(self, name):
        """Proxy other attributes to the wrapped provider."""
        return getattr(self.provider, name)