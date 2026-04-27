#!/usr/bin/env python3
"""
Standalone API validation script for app-qa.ruh.ai
"""

import sys
import os
import json
from pathlib import Path

# Ensure core/ is on path
sys.path.insert(0, str(Path(__file__).parent / "core"))
sys.path.insert(0, str(Path(__file__).parent))

from core.api_validator import APIValidator, DEFAULT_ENDPOINTS
from core.config import config

def main():
    print(f"\n{'='*60}")
    print("🔌 API Health Check — app-qa.ruh.ai")
    print(f"{'='*60}")

    # Create validator with explicit base URL
    validator = APIValidator(base_url="https://app-qa.ruh.ai")

    print(f"\nTarget: {validator.base_url}")
    print(f"Endpoints to test: {len(DEFAULT_ENDPOINTS)}\n")

    # Run validation suite
    results = validator.run_suite(DEFAULT_ENDPOINTS)

    # Get summary
    summary = validator.get_summary()

    # Print summary
    print(f"\n{'='*60}")
    print("📊 Summary")
    print(f"{'='*60}")
    print(f"Total endpoints: {summary['total']}")
    print(f"Healthy (passed): {summary['passed']}")
    print(f"Unhealthy (failed): {summary['failed']}")
    print(f"Pass rate: {summary['pass_rate']}%")

    # Detailed results
    print(f"\n{'='*60}")
    print("📋 Detailed Results")
    print(f"{'='*60}\n")

    for result in results:
        status_icon = "✅" if result["status"] == "passed" else "❌"
        print(f"{status_icon} {result['method']} {result['url']}")
        print(f"   Status: {result['actual_status']} (expected: {result['expected_status']})")
        print(f"   Response time: {result['response_ms']}ms")
        if result["errors"]:
            print(f"   Errors:")
            for err in result["errors"]:
                print(f"     - {err}")
        print()

    # Save results to JSON
    output_data = {
        "timestamp": results[0]["tested_at"] if results else None,
        "base_url": validator.base_url,
        "summary": summary,
        "results": results,
    }

    return output_data

if __name__ == "__main__":
    data = main()

    # Save to output file
    output_file = Path("/sessions/sweet-laughing-turing/ruh-qa-agent-workspace/iteration-1/eval-3-api-validation/without_skill/outputs/api_validation_results.json")
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with open(output_file, "w") as f:
        json.dump(data, f, indent=2)

    print(f"\n📁 Results saved to: {output_file}")
