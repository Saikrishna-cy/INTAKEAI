#!/usr/bin/env python3
"""
Test runner for agent shutdown mechanism tests.

This script runs all shutdown-related tests with coverage reporting
and provides detailed output for debugging and verification.
"""

import sys
import os
import subprocess
import json
from pathlib import Path
from typing import List, Dict, Any

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_tests_with_coverage(test_files: List[str], verbose: bool = True) -> Dict[str, Any]:
    """
    Run tests with coverage reporting.
    
    Args:
        test_files: List of test files to run
        verbose: Whether to show verbose output
        
    Returns:
        Dict with test results and coverage information
    """
    results = {
        "tests_run": 0,
        "tests_passed": 0,
        "tests_failed": 0,
        "coverage": {},
        "errors": [],
    }
    
    # Prepare pytest command
    cmd = [
        "pytest",
        "--cov=agent",
        "--cov-report=term-missing",
        "--cov-report=json",
        "--tb=short",
        "--asyncio-mode=auto",
    ]
    
    if verbose:
        cmd.append("-v")
    else:
        cmd.append("-q")
        
    cmd.extend(test_files)
    
    print(f"Running command: {' '.join(cmd)}")
    print("-" * 80)
    
    try:
        # Run tests
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        
        # Parse output
        output = result.stdout + result.stderr
        print(output)
        
        # Extract test results from output
        if "passed" in output:
            import re
            match = re.search(r"(\d+) passed", output)
            if match:
                results["tests_passed"] = int(match.group(1))
                
        if "failed" in output:
            import re
            match = re.search(r"(\d+) failed", output)
            if match:
                results["tests_failed"] = int(match.group(1))
                
        results["tests_run"] = results["tests_passed"] + results["tests_failed"]
        
        # Load coverage report if generated
        coverage_file = Path("coverage.json")
        if coverage_file.exists():
            with open(coverage_file, "r") as f:
                coverage_data = json.load(f)
                results["coverage"] = coverage_data.get("totals", {})
                
    except subprocess.CalledProcessError as e:
        results["errors"].append(f"Test execution failed: {e}")
        print(f"Error running tests: {e}")
        
    except Exception as e:
        results["errors"].append(f"Unexpected error: {e}")
        print(f"Unexpected error: {e}")
        
    return results


def run_specific_test_categories():
    """Run tests by category for detailed analysis."""
    categories = {
        "Normal Completion": ["TestNormalCompletion"],
        "Early Termination": ["TestEarlyTermination"],
        "Timeout Handling": ["TestTimeoutHandling"],
        "Signal Handling": ["TestSignalHandling"],
        "Error Resilience": ["TestErrorResilience"],
        "Race Conditions": ["TestRaceConditions"],
        "Resource Leaks": ["TestResourceLeaks"],
        "Integration": ["TestIntegration"],
    }
    
    print("\n" + "=" * 80)
    print("RUNNING TESTS BY CATEGORY")
    print("=" * 80)
    
    category_results = {}
    
    for category, test_classes in categories.items():
        print(f"\n{category}")
        print("-" * 40)
        
        # Build pytest filter
        test_filter = " or ".join(test_classes)
        cmd = [
            "pytest",
            "tests/test_agent_shutdown.py",
            "-k", test_filter,
            "-v",
            "--tb=short",
            "--asyncio-mode=auto",
        ]
        
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            )
            
            output = result.stdout + result.stderr
            
            # Extract summary
            if "passed" in output:
                print(f"✅ {category}: Tests passed")
                category_results[category] = "PASSED"
            elif "failed" in output:
                print(f"❌ {category}: Tests failed")
                category_results[category] = "FAILED"
                # Show failure details
                lines = output.split("\n")
                for i, line in enumerate(lines):
                    if "FAILED" in line:
                        print(f"  - {line}")
                        # Show next few lines for context
                        for j in range(1, min(4, len(lines) - i)):
                            if lines[i + j].strip():
                                print(f"    {lines[i + j]}")
            else:
                print(f"⚠️  {category}: No tests found or error occurred")
                category_results[category] = "ERROR"
                
        except Exception as e:
            print(f"❌ {category}: Error running tests - {e}")
            category_results[category] = "ERROR"
            
    return category_results


def check_coverage_goals():
    """Check if coverage goals are met."""
    print("\n" + "=" * 80)
    print("COVERAGE ANALYSIS")
    print("=" * 80)
    
    goals = {
        "cleanup_agent_and_connections": 100,
        "event_handlers": 100,
        "shutdown_paths": 95,
        "error_handling": 90,
    }
    
    # This would normally parse actual coverage data
    # For now, we'll provide a template
    print("\nCoverage Goals:")
    for component, target in goals.items():
        print(f"  {component}: Target {target}%")
        
    print("\nTo get detailed coverage:")
    print("  pytest tests/test_agent_shutdown.py --cov=agent --cov-report=html")
    print("  Then open htmlcov/index.html in a browser")


def run_performance_tests():
    """Run performance benchmarks."""
    print("\n" + "=" * 80)
    print("PERFORMANCE BENCHMARKS")
    print("=" * 80)
    
    cmd = [
        "pytest",
        "tests/test_agent_shutdown_edge_cases.py::TestPerformanceBenchmarks",
        "-v",
        "--tb=short",
        "--asyncio-mode=auto",
    ]
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        
        output = result.stdout + result.stderr
        
        # Extract timing information
        lines = output.split("\n")
        for line in lines:
            if "took" in line.lower() and "s" in line:
                print(f"  {line.strip()}")
                
    except Exception as e:
        print(f"Error running performance tests: {e}")


def main():
    """Main test runner."""
    print("=" * 80)
    print("LIVEKIT AGENT SHUTDOWN MECHANISM TEST SUITE")
    print("=" * 80)
    
    # Check if running in virtual environment
    if not hasattr(sys, 'real_prefix') and not (hasattr(sys, 'base_prefix') and sys.base_prefix != sys.prefix):
        print("\n⚠️  WARNING: Not running in a virtual environment")
        print("   Activate venv_linux before running tests:")
        print("   source venv_linux/bin/activate")
        print()
    
    # List test files
    test_files = [
        "tests/test_agent_shutdown.py",
        "tests/test_agent_shutdown_edge_cases.py",
    ]
    
    print("\nTest files to run:")
    for file in test_files:
        print(f"  - {file}")
        
    print("\n" + "=" * 80)
    print("RUNNING ALL TESTS")
    print("=" * 80)
    
    # Run all tests with coverage
    results = run_tests_with_coverage(test_files)
    
    print("\n" + "=" * 80)
    print("TEST SUMMARY")
    print("=" * 80)
    
    print(f"\nTests run: {results['tests_run']}")
    print(f"Tests passed: {results['tests_passed']}")
    print(f"Tests failed: {results['tests_failed']}")
    
    if results["coverage"]:
        print(f"\nCode coverage: {results['coverage'].get('percent_covered', 'N/A')}%")
        
    if results["errors"]:
        print("\nErrors encountered:")
        for error in results["errors"]:
            print(f"  - {error}")
            
    # Run category-specific tests for detailed analysis
    category_results = run_specific_test_categories()
    
    # Check coverage goals
    check_coverage_goals()
    
    # Run performance benchmarks
    run_performance_tests()
    
    # Final summary
    print("\n" + "=" * 80)
    print("FINAL RESULTS")
    print("=" * 80)
    
    all_passed = results["tests_failed"] == 0 and not results["errors"]
    
    if all_passed:
        print("\n✅ All tests passed! The shutdown mechanism is working correctly.")
    else:
        print("\n❌ Some tests failed. Please review the output above for details.")
        
    print("\nCategory Results:")
    for category, status in category_results.items():
        emoji = "✅" if status == "PASSED" else "❌" if status == "FAILED" else "⚠️"
        print(f"  {emoji} {category}: {status}")
        
    print("\n" + "=" * 80)
    
    return 0 if all_passed else 1


if __name__ == "__main__":
    sys.exit(main())