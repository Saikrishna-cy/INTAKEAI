"""
Performance benchmark tests comparing local vs OpenAI embeddings.
Measures speed, accuracy, and resource usage.
"""

import asyncio
import time
import psutil
import os
import sys
import statistics
from typing import List, Dict, Any
from dataclasses import dataclass
from dotenv import load_dotenv

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# Load environment
load_dotenv(dotenv_path=".env.local")


@dataclass
class BenchmarkResult:
    """Container for benchmark results."""
    provider: str
    init_time: float
    avg_single_embed_time: float
    avg_batch_embed_time: float
    avg_match_time: float
    accuracy: float
    memory_used_mb: float
    total_time: float
    cost_estimate: float = 0.0
    tokens_used: int = 0


class PerformanceBenchmark:
    """Performance benchmarking for embedding providers."""
    
    def __init__(self):
        self.results = []
        self.test_questions = [
            {'question': 'What do you think of the updated website?', 'order': 0},
            {'question': 'Are there any features that stood out to you?', 'order': 1},
            {'question': 'How would you rate the new website?', 'order': 2},
            {'question': 'Can you describe it in one word?', 'order': 3},
            {'question': 'What improvements would you suggest?', 'order': 4},
        ]
        
        self.test_speeches = [
            ("What are your thoughts on the updated website?", 1),
            ("Were there any features that caught your attention?", 2),
            ("How do you rate this new website?", 3),
            ("Describe it in a single word", 4),
            ("What improvements do you recommend?", 5),
            # Negative cases
            ("The weather is nice today", None),
            ("I had lunch at noon", None),
        ]
    
    def measure_memory(self) -> float:
        """Measure current memory usage in MB."""
        process = psutil.Process()
        return process.memory_info().rss / 1024 / 1024
    
    async def benchmark_local_provider(self) -> BenchmarkResult:
        """Benchmark local embedding provider."""
        print("\n📊 Benchmarking LOCAL provider...")
        print("-" * 50)
        
        os.environ["EMBEDDING_PROVIDER"] = "local"
        
        # Clear any cached modules
        for module in list(sys.modules.keys()):
            if 'embedding' in module or 'matcher' in module:
                del sys.modules[module]
        
        mem_start = self.measure_memory()
        total_start = time.time()
        
        # Initialization benchmark
        init_start = time.time()
        from analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
        matcher = await get_semantic_matcher_enhanced_async(
            self.test_questions, 0.65, 'en', 'en'
        )
        init_time = time.time() - init_start
        print(f"✓ Initialization: {init_time:.2f}s")
        
        # Single embedding benchmark
        single_times = []
        for _ in range(5):
            start = time.time()
            if hasattr(matcher, 'find_question_in_speech_async'):
                await matcher.find_question_in_speech_async("Test speech")
            else:
                matcher.find_question_in_speech("Test speech")
            single_times.append(time.time() - start)
        avg_single = statistics.mean(single_times)
        print(f"✓ Avg single embed: {avg_single*1000:.1f}ms")
        
        # Batch doesn't apply to matching, so we'll test multiple matches
        batch_start = time.time()
        for speech, _ in self.test_speeches[:5]:
            if hasattr(matcher, 'find_question_in_speech_async'):
                await matcher.find_question_in_speech_async(speech)
            else:
                matcher.find_question_in_speech(speech)
        batch_time = time.time() - batch_start
        print(f"✓ Batch (5 texts): {batch_time:.2f}s")
        
        # Accuracy test
        correct = 0
        total = 0
        match_times = []
        
        for speech, expected in self.test_speeches:
            start = time.time()
            if hasattr(matcher, 'find_question_in_speech_async'):
                result = await matcher.find_question_in_speech_async(speech)
            else:
                result = matcher.find_question_in_speech(speech)
            match_times.append(time.time() - start)
            
            total += 1
            if (expected is None and result is None) or (expected == result):
                correct += 1
        
        accuracy = correct / total
        avg_match = statistics.mean(match_times)
        print(f"✓ Accuracy: {accuracy:.1%} ({correct}/{total})")
        print(f"✓ Avg match time: {avg_match*1000:.1f}ms")
        
        # Memory usage
        mem_end = self.measure_memory()
        memory_used = mem_end - mem_start
        print(f"✓ Memory used: {memory_used:.1f}MB")
        
        total_time = time.time() - total_start
        
        # Clean up
        if hasattr(matcher, 'close'):
            await matcher.close()
        
        return BenchmarkResult(
            provider="local",
            init_time=init_time,
            avg_single_embed_time=avg_single,
            avg_batch_embed_time=batch_time/5,
            avg_match_time=avg_match,
            accuracy=accuracy,
            memory_used_mb=memory_used,
            total_time=total_time
        )
    
    async def benchmark_openai_provider(self) -> BenchmarkResult:
        """Benchmark OpenAI embedding provider."""
        print("\n📊 Benchmarking OPENAI provider...")
        print("-" * 50)
        
        if not os.getenv("OPENAI_API_KEY"):
            print("⏭️  Skipped - No OpenAI API key")
            return None
        
        os.environ["EMBEDDING_PROVIDER"] = "openai"
        
        # Clear any cached modules
        for module in list(sys.modules.keys()):
            if 'embedding' in module or 'matcher' in module:
                del sys.modules[module]
        
        mem_start = self.measure_memory()
        total_start = time.time()
        
        # Initialization benchmark
        init_start = time.time()
        from analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
        matcher = await get_semantic_matcher_enhanced_async(
            self.test_questions, 0.65, 'en', 'en'
        )
        init_time = time.time() - init_start
        print(f"✓ Initialization: {init_time:.2f}s")
        
        # Single embedding benchmark
        single_times = []
        for _ in range(5):
            start = time.time()
            await matcher.find_question_in_speech_async("Test speech")
            single_times.append(time.time() - start)
        avg_single = statistics.mean(single_times)
        print(f"✓ Avg single embed: {avg_single*1000:.1f}ms")
        
        # Batch benchmark
        batch_start = time.time()
        for speech, _ in self.test_speeches[:5]:
            await matcher.find_question_in_speech_async(speech)
        batch_time = time.time() - batch_start
        print(f"✓ Batch (5 texts): {batch_time:.2f}s")
        
        # Accuracy test
        correct = 0
        total = 0
        match_times = []
        
        for speech, expected in self.test_speeches:
            start = time.time()
            result = await matcher.find_question_in_speech_async(speech)
            match_times.append(time.time() - start)
            
            total += 1
            if (expected is None and result is None) or (expected == result):
                correct += 1
        
        accuracy = correct / total
        avg_match = statistics.mean(match_times)
        print(f"✓ Accuracy: {accuracy:.1%} ({correct}/{total})")
        print(f"✓ Avg match time: {avg_match*1000:.1f}ms")
        
        # Memory usage
        mem_end = self.measure_memory()
        memory_used = mem_end - mem_start
        print(f"✓ Memory used: {memory_used:.1f}MB")
        
        # Cost estimate
        tokens = getattr(matcher.provider, 'total_tokens', 0)
        cost = tokens * 0.00002 / 1000 if tokens else 0
        print(f"✓ Tokens used: {tokens}")
        print(f"✓ Cost estimate: ${cost:.8f}")
        
        total_time = time.time() - total_start
        
        # Clean up
        await matcher.close()
        
        return BenchmarkResult(
            provider="openai",
            init_time=init_time,
            avg_single_embed_time=avg_single,
            avg_batch_embed_time=batch_time/5,
            avg_match_time=avg_match,
            accuracy=accuracy,
            memory_used_mb=memory_used,
            total_time=total_time,
            cost_estimate=cost,
            tokens_used=tokens
        )
    
    async def run_benchmarks(self):
        """Run all benchmarks and compare results."""
        print("\n🏁 PERFORMANCE BENCHMARK SUITE")
        print("=" * 60)
        
        results = []
        
        # Benchmark local provider
        local_result = await self.benchmark_local_provider()
        if local_result:
            results.append(local_result)
        
        # Benchmark OpenAI provider
        openai_result = await self.benchmark_openai_provider()
        if openai_result:
            results.append(openai_result)
        
        # Compare results
        self.print_comparison(results)
        
        return results
    
    def print_comparison(self, results: List[BenchmarkResult]):
        """Print comparison table of results."""
        if not results:
            print("\n❌ No results to compare")
            return
        
        print("\n" + "=" * 60)
        print("📊 PERFORMANCE COMPARISON")
        print("=" * 60)
        
        # Find baseline (local)
        local = next((r for r in results if r.provider == "local"), None)
        openai = next((r for r in results if r.provider == "openai"), None)
        
        if local and openai:
            print("\n                     LOCAL        OPENAI      DIFFERENCE")
            print("-" * 60)
            
            # Initialization time
            diff = ((openai.init_time - local.init_time) / local.init_time) * 100
            print(f"Init Time:          {local.init_time:6.2f}s     {openai.init_time:6.2f}s     {diff:+.0f}%")
            
            # Single embedding time
            diff = ((openai.avg_single_embed_time - local.avg_single_embed_time) / local.avg_single_embed_time) * 100
            print(f"Single Embed:       {local.avg_single_embed_time*1000:6.1f}ms    {openai.avg_single_embed_time*1000:6.1f}ms    {diff:+.0f}%")
            
            # Match time
            diff = ((openai.avg_match_time - local.avg_match_time) / local.avg_match_time) * 100
            print(f"Avg Match Time:     {local.avg_match_time*1000:6.1f}ms    {openai.avg_match_time*1000:6.1f}ms    {diff:+.0f}%")
            
            # Accuracy
            print(f"Accuracy:           {local.accuracy:6.1%}      {openai.accuracy:6.1%}      {(openai.accuracy-local.accuracy)*100:+.0f}pp")
            
            # Memory
            diff = ((openai.memory_used_mb - local.memory_used_mb) / local.memory_used_mb) * 100 if local.memory_used_mb > 0 else 0
            print(f"Memory Used:        {local.memory_used_mb:6.0f}MB    {openai.memory_used_mb:6.0f}MB    {diff:+.0f}%")
            
            # Cost
            print(f"Cost per Run:       $0.00       ${openai.cost_estimate:.6f}")
            
            print("\n" + "=" * 60)
            print("📈 SUMMARY")
            print("=" * 60)
            
            # Determine winner for each metric
            if openai.init_time < local.init_time * 0.5:
                print("✅ OpenAI: Much faster initialization (no model loading)")
            elif local.init_time < openai.init_time * 0.5:
                print("✅ Local: Much faster initialization")
            else:
                print("➖ Similar initialization times")
            
            if openai.avg_match_time < local.avg_match_time * 0.8:
                print("✅ OpenAI: Faster matching")
            elif local.avg_match_time < openai.avg_match_time * 0.8:
                print("✅ Local: Faster matching")
            else:
                print("➖ Similar matching speed")
            
            if openai.accuracy > local.accuracy + 0.1:
                print("✅ OpenAI: Better accuracy")
            elif local.accuracy > openai.accuracy + 0.1:
                print("✅ Local: Better accuracy")
            else:
                print("➖ Similar accuracy")
            
            if openai.memory_used_mb < local.memory_used_mb * 0.5:
                print("✅ OpenAI: Much lower memory usage")
            elif local.memory_used_mb < openai.memory_used_mb * 0.5:
                print("✅ Local: Much lower memory usage")
            else:
                print("➖ Similar memory usage")
            
            print(f"\n💰 Estimated monthly cost (1000 interviews):")
            print(f"   Local:  $0.00")
            print(f"   OpenAI: ${openai.cost_estimate * 1000:.2f}")


async def main():
    """Run performance benchmarks."""
    benchmark = PerformanceBenchmark()
    results = await benchmark.run_benchmarks()
    
    # Save results to file
    if results:
        import json
        with open("benchmark_results.json", "w") as f:
            json.dump([{
                'provider': r.provider,
                'init_time': r.init_time,
                'avg_single_embed': r.avg_single_embed_time,
                'avg_batch_embed': r.avg_batch_embed_time,
                'avg_match': r.avg_match_time,
                'accuracy': r.accuracy,
                'memory_mb': r.memory_used_mb,
                'total_time': r.total_time,
                'cost': r.cost_estimate,
                'tokens': r.tokens_used
            } for r in results], f, indent=2)
        print(f"\n💾 Results saved to benchmark_results.json")


if __name__ == "__main__":
    asyncio.run(main())