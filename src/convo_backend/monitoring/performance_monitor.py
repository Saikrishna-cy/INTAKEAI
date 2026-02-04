"""
Performance monitoring for the translation and matching system.
Tracks metrics like cache hit rates, translation times, and fallback usage.
"""

import time
import logging
from typing import Dict, Optional
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import asyncio
import json

logger = logging.getLogger("performance-monitor")

@dataclass
class PerformanceMetrics:
    """Container for performance metrics."""
    
    # Agent startup metrics
    agent_startup_times: list = field(default_factory=list)
    agent_startup_timeouts: int = 0
    
    # Matcher initialization metrics
    matcher_init_times: list = field(default_factory=list)
    matcher_init_failures: int = 0
    
    # Translation metrics
    translation_cache_hits: int = 0
    translation_cache_misses: int = 0
    translation_times: list = field(default_factory=list)
    translation_failures: int = 0
    
    # Fallback usage metrics
    fallback_matcher_used: int = 0
    semantic_matcher_used: int = 0
    
    # Question detection metrics
    questions_detected: int = 0
    questions_missed: int = 0
    false_positives: int = 0
    
    # Language distribution
    language_pairs: Dict[str, int] = field(default_factory=dict)
    
    # Timing by language
    language_timing: Dict[str, list] = field(default_factory=dict)
    
    def get_cache_hit_rate(self) -> float:
        """Calculate translation cache hit rate."""
        total = self.translation_cache_hits + self.translation_cache_misses
        if total == 0:
            return 0.0
        return self.translation_cache_hits / total
    
    def get_average_startup_time(self) -> float:
        """Calculate average agent startup time."""
        if not self.agent_startup_times:
            return 0.0
        return sum(self.agent_startup_times) / len(self.agent_startup_times)
    
    def get_average_translation_time(self) -> float:
        """Calculate average translation time."""
        if not self.translation_times:
            return 0.0
        return sum(self.translation_times) / len(self.translation_times)
    
    def get_fallback_rate(self) -> float:
        """Calculate fallback matcher usage rate."""
        total = self.fallback_matcher_used + self.semantic_matcher_used
        if total == 0:
            return 0.0
        return self.fallback_matcher_used / total
    
    def get_detection_accuracy(self) -> float:
        """Calculate question detection accuracy."""
        total = self.questions_detected + self.questions_missed
        if total == 0:
            return 0.0
        return self.questions_detected / total
    
    def to_dict(self) -> Dict:
        """Convert metrics to dictionary for logging/storage."""
        return {
            'cache_hit_rate': self.get_cache_hit_rate(),
            'avg_startup_time': self.get_average_startup_time(),
            'avg_translation_time': self.get_average_translation_time(),
            'fallback_rate': self.get_fallback_rate(),
            'detection_accuracy': self.get_detection_accuracy(),
            'agent_timeouts': self.agent_startup_timeouts,
            'translation_failures': self.translation_failures,
            'matcher_failures': self.matcher_init_failures,
            'language_pairs': self.language_pairs,
            'total_sessions': len(self.agent_startup_times)
        }


class PerformanceMonitor:
    """Monitor and track performance metrics for the system."""
    
    def __init__(self):
        """Initialize the performance monitor."""
        self.metrics = PerformanceMetrics()
        self._start_time = time.time()
        self._session_timers = {}
        
    def record_agent_startup(self, duration: float, success: bool = True):
        """Record agent startup time."""
        if success:
            self.metrics.agent_startup_times.append(duration)
            logger.info(f"Agent started in {duration:.3f}s")
        else:
            self.metrics.agent_startup_timeouts += 1
            logger.warning(f"Agent startup timeout after {duration:.3f}s")
        
        # Alert if startup is too slow
        if duration > 2.0:
            logger.warning(f"⚠️ Slow agent startup: {duration:.3f}s (threshold: 2.0s)")
    
    def record_matcher_init(self, duration: float, success: bool = True):
        """Record matcher initialization time."""
        if success:
            self.metrics.matcher_init_times.append(duration)
            logger.debug(f"Matcher initialized in {duration:.3f}s")
        else:
            self.metrics.matcher_init_failures += 1
            logger.error(f"Matcher initialization failed after {duration:.3f}s")
    
    def record_translation(self, duration: float, cached: bool, language_pair: str, success: bool = True):
        """Record translation metrics."""
        if cached:
            self.metrics.translation_cache_hits += 1
            logger.debug(f"Translation cache hit for {language_pair}")
        else:
            self.metrics.translation_cache_misses += 1
            if success:
                self.metrics.translation_times.append(duration)
                logger.debug(f"Translation completed in {duration:.3f}s for {language_pair}")
            else:
                self.metrics.translation_failures += 1
                logger.error(f"Translation failed for {language_pair}")
        
        # Track language pairs
        self.metrics.language_pairs[language_pair] = self.metrics.language_pairs.get(language_pair, 0) + 1
        
        # Track timing by language
        if language_pair not in self.metrics.language_timing:
            self.metrics.language_timing[language_pair] = []
        if not cached and success:
            self.metrics.language_timing[language_pair].append(duration)
    
    def record_matcher_usage(self, fallback: bool):
        """Record which matcher was used."""
        if fallback:
            self.metrics.fallback_matcher_used += 1
            logger.debug("Fallback matcher used")
        else:
            self.metrics.semantic_matcher_used += 1
    
    def record_question_detection(self, detected: bool, false_positive: bool = False):
        """Record question detection results."""
        if detected and not false_positive:
            self.metrics.questions_detected += 1
        elif false_positive:
            self.metrics.false_positives += 1
            logger.warning("False positive question detection")
        else:
            self.metrics.questions_missed += 1
            logger.warning("Question missed by detector")
    
    def start_timer(self, session_id: str):
        """Start a timing session."""
        self._session_timers[session_id] = time.time()
    
    def end_timer(self, session_id: str) -> Optional[float]:
        """End a timing session and return duration."""
        if session_id in self._session_timers:
            duration = time.time() - self._session_timers[session_id]
            del self._session_timers[session_id]
            return duration
        return None
    
    def get_metrics_summary(self) -> Dict:
        """Get a summary of all metrics."""
        uptime = time.time() - self._start_time
        summary = self.metrics.to_dict()
        summary['uptime_seconds'] = uptime
        summary['uptime_hours'] = uptime / 3600
        return summary
    
    def log_metrics_summary(self):
        """Log a summary of metrics."""
        summary = self.get_metrics_summary()
        logger.info("=== Performance Metrics Summary ===")
        logger.info(f"Uptime: {summary['uptime_hours']:.2f} hours")
        logger.info(f"Sessions: {summary['total_sessions']}")
        logger.info(f"Cache Hit Rate: {summary['cache_hit_rate']:.2%}")
        logger.info(f"Avg Startup Time: {summary['avg_startup_time']:.3f}s")
        logger.info(f"Avg Translation Time: {summary['avg_translation_time']:.3f}s")
        logger.info(f"Fallback Rate: {summary['fallback_rate']:.2%}")
        logger.info(f"Detection Accuracy: {summary['detection_accuracy']:.2%}")
        logger.info(f"Agent Timeouts: {summary['agent_timeouts']}")
        logger.info(f"Translation Failures: {summary['translation_failures']}")
        logger.info("===================================")
    
    async def periodic_reporting(self, interval: int = 3600):
        """Periodically report metrics (default: every hour)."""
        while True:
            await asyncio.sleep(interval)
            self.log_metrics_summary()
            
            # Alert on critical issues
            if self.metrics.agent_startup_timeouts > 5:
                logger.critical(f"⚠️ High timeout rate: {self.metrics.agent_startup_timeouts} timeouts!")
            
            if self.get_metrics_summary()['cache_hit_rate'] < 0.5:
                logger.warning("⚠️ Low cache hit rate - consider pre-translating more languages")
            
            if self.get_metrics_summary()['fallback_rate'] > 0.1:
                logger.warning("⚠️ High fallback usage - matcher initialization may be too slow")


# Singleton instance
_monitor_instance = None

def get_monitor() -> PerformanceMonitor:
    """Get or create singleton monitor instance."""
    global _monitor_instance
    if _monitor_instance is None:
        _monitor_instance = PerformanceMonitor()
    return _monitor_instance


# Helper decorators for easy monitoring
def monitor_timing(metric_type: str):
    """Decorator to monitor function execution time."""
    def decorator(func):
        async def async_wrapper(*args, **kwargs):
            monitor = get_monitor()
            start = time.time()
            success = True
            try:
                result = await func(*args, **kwargs)
                return result
            except Exception as e:
                success = False
                raise e
            finally:
                duration = time.time() - start
                if metric_type == 'agent_startup':
                    monitor.record_agent_startup(duration, success)
                elif metric_type == 'matcher_init':
                    monitor.record_matcher_init(duration, success)
                elif metric_type == 'translation':
                    # Extract language info from args/kwargs if available
                    lang_pair = kwargs.get('language_pair', 'unknown')
                    cached = kwargs.get('cached', False)
                    monitor.record_translation(duration, cached, lang_pair, success)
        
        def sync_wrapper(*args, **kwargs):
            monitor = get_monitor()
            start = time.time()
            success = True
            try:
                result = func(*args, **kwargs)
                return result
            except Exception as e:
                success = False
                raise e
            finally:
                duration = time.time() - start
                if metric_type == 'agent_startup':
                    monitor.record_agent_startup(duration, success)
                elif metric_type == 'matcher_init':
                    monitor.record_matcher_init(duration, success)
        
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        else:
            return sync_wrapper
    
    return decorator