#!/usr/bin/env python3
"""UX Evaluator for nl2sql evaluation.

Evaluates the user experience of the nl2sql application:
- Error message quality and helpfulness
- SQL preview before execution
- Ambiguous input handling
- Response time acceptability
- Overall interaction flow

Usage:
    python ux_evaluator.py --test-cases fixtures/ux_test_cases.json --endpoint http://localhost:8080/translate
    python ux_evaluator.py --test-cases fixtures/ux_test_cases.json --command "python app.py --query"
    python ux_evaluator.py --responses responses.json

Output: JSON report with UX assessment scores.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from typing import Any
from urllib.request import urlopen, Request
from urllib.error import URLError


# UX quality criteria
RESPONSE_TIME_THRESHOLDS = {
    "excellent": 1.0,    # < 1 second
    "acceptable": 3.0,   # < 3 seconds (vision requirement)
    "slow": 5.0,         # < 5 seconds
    "unacceptable": 10.0  # >= 10 seconds
}

# Indicators of good error messages
GOOD_ERROR_INDICATORS = [
    "try",       # Suggests alternatives
    "example",   # Provides examples
    "instead",   # Suggests alternatives
    "mean",      # "Did you mean..."
    "support",   # "Supported operations include..."
    "available", # "Available tables..."
    "check",     # "Please check..."
    "specify",   # "Please specify..."
    "clarif",    # "Could you clarify..."
    "ambiguous", # Acknowledges ambiguity
]

# Indicators of poor error messages
BAD_ERROR_INDICATORS = [
    "traceback",       # Stack trace exposed
    "exception",       # Raw exception
    "error code",      # Opaque error code
    "null",            # Null pointer / null reference
    "undefined",       # Undefined variable
    "internal server", # 500 error
    "syntax error",    # Raw SQL syntax error
    "segfault",        # Crash
    "panic",           # Go panic
    "core dumped",     # Crash
]


def send_query(nl_query: str, endpoint: str | None = None, command: str | None = None, timeout: int = 30) -> dict[str, Any]:
    """Send a query and capture the full response for UX analysis."""
    if endpoint:
        payload = json.dumps({"query": nl_query}).encode("utf-8")
        req = Request(endpoint, data=payload, headers={"Content-Type": "application/json"})
        start = time.time()
        try:
            with urlopen(req, timeout=timeout) as resp:
                elapsed = time.time() - start
                body = json.loads(resp.read())
                return {
                    "success": True,
                    "status_code": resp.status,
                    "response": body,
                    "elapsed_seconds": round(elapsed, 3),
                }
        except URLError as e:
            return {
                "success": False,
                "error": str(e),
                "elapsed_seconds": round(time.time() - start, 3),
            }
    elif command:
        start = time.time()
        try:
            result = subprocess.run(
                [*command.split(), nl_query],
                capture_output=True, text=True, timeout=timeout,
            )
            elapsed = time.time() - start
            try:
                body = json.loads(result.stdout) if result.stdout.strip() else {}
            except json.JSONDecodeError:
                body = {"raw_output": result.stdout.strip()}
            return {
                "success": result.returncode == 0,
                "status_code": result.returncode,
                "response": body,
                "stderr": result.stderr.strip() if result.stderr else None,
                "elapsed_seconds": round(elapsed, 3),
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "Timeout", "elapsed_seconds": timeout}
    return {"success": False, "error": "No endpoint or command provided"}


def evaluate_response_time(elapsed: float) -> dict[str, Any]:
    """Rate response time against thresholds."""
    if elapsed < RESPONSE_TIME_THRESHOLDS["excellent"]:
        rating = "excellent"
    elif elapsed < RESPONSE_TIME_THRESHOLDS["acceptable"]:
        rating = "acceptable"
    elif elapsed < RESPONSE_TIME_THRESHOLDS["slow"]:
        rating = "slow"
    else:
        rating = "unacceptable"

    return {
        "elapsed_seconds": elapsed,
        "rating": rating,
        "meets_vision_requirement": elapsed < RESPONSE_TIME_THRESHOLDS["acceptable"],
    }


def evaluate_error_message(response: dict, stderr: str | None = None) -> dict[str, Any]:
    """Evaluate the quality of error messages."""
    # Collect all text from the response
    texts = []
    if isinstance(response, dict):
        for key in ["error", "message", "detail", "help", "suggestion"]:
            if key in response and isinstance(response[key], str):
                texts.append(response[key])
    if stderr:
        texts.append(stderr)

    full_text = " ".join(texts).lower()

    if not full_text:
        return {
            "has_error_message": False,
            "quality": "missing",
            "score": 0.0,
            "issues": ["No error message provided"],
        }

    good_count = sum(1 for ind in GOOD_ERROR_INDICATORS if ind in full_text)
    bad_count = sum(1 for ind in BAD_ERROR_INDICATORS if ind in full_text)

    issues = []
    for ind in BAD_ERROR_INDICATORS:
        if ind in full_text:
            issues.append(f"Contains '{ind}' — may expose internal details")

    # Score from 0 to 1
    score = min(1.0, max(0.0, (good_count * 0.2) - (bad_count * 0.3) + 0.5))

    if score >= 0.8:
        quality = "excellent"
    elif score >= 0.6:
        quality = "good"
    elif score >= 0.4:
        quality = "acceptable"
    else:
        quality = "poor"

    return {
        "has_error_message": True,
        "quality": quality,
        "score": round(score, 2),
        "good_indicators": good_count,
        "bad_indicators": bad_count,
        "issues": issues,
    }


def evaluate_sql_preview(response: dict) -> dict[str, Any]:
    """Check if the response includes a SQL preview for user verification."""
    # Look for SQL preview in common response fields
    preview_fields = ["sql", "query", "generated_sql", "preview", "sql_preview"]
    has_preview = any(
        field in response and response[field]
        for field in preview_fields
    )

    # Check if there's an explicit confirmation step
    confirm_fields = ["requires_confirmation", "confirm", "preview_mode", "dry_run"]
    has_confirmation = any(
        field in response and response[field]
        for field in confirm_fields
    )

    return {
        "has_sql_preview": has_preview,
        "has_confirmation_step": has_confirmation,
        "meets_vision_requirement": has_preview,
    }


def evaluate_ambiguity_handling(response: dict, is_ambiguous: bool) -> dict[str, Any]:
    """Check if the app handles ambiguous inputs properly."""
    if not is_ambiguous:
        return {"applicable": False}

    # Look for clarification requests
    clarification_indicators = [
        "which", "did you mean", "clarify", "ambiguous", "multiple",
        "options", "specify", "could mean", "choose",
    ]

    response_text = json.dumps(response).lower()
    has_clarification = any(ind in response_text for ind in clarification_indicators)

    # Check for choices/options in response
    has_options = any(
        key in response
        for key in ["options", "choices", "suggestions", "alternatives", "clarification"]
    )

    return {
        "applicable": True,
        "asks_for_clarification": has_clarification,
        "provides_options": has_options,
        "properly_handled": has_clarification or has_options,
    }


def run_ux_test(
    test_case: dict,
    endpoint: str | None = None,
    command: str | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Run a single UX test case."""
    nl_query = test_case["natural_language"]
    expects_error = test_case.get("expects_error", False)
    is_ambiguous = test_case.get("is_ambiguous", False)
    category = test_case.get("category", "general")

    result = {
        "natural_language": nl_query,
        "category": category,
        "evaluations": {},
    }

    # Send query
    response = send_query(nl_query, endpoint, command, timeout)
    result["raw_response"] = response

    # Evaluate response time
    if "elapsed_seconds" in response:
        result["evaluations"]["response_time"] = evaluate_response_time(response["elapsed_seconds"])

    # Evaluate error handling (if error expected or error occurred)
    if expects_error or not response["success"]:
        result["evaluations"]["error_message"] = evaluate_error_message(
            response.get("response", {}),
            response.get("stderr"),
        )

    # Evaluate SQL preview (if success)
    if response["success"] and isinstance(response.get("response"), dict):
        result["evaluations"]["sql_preview"] = evaluate_sql_preview(response["response"])

    # Evaluate ambiguity handling
    if is_ambiguous and isinstance(response.get("response"), dict):
        result["evaluations"]["ambiguity"] = evaluate_ambiguity_handling(
            response["response"], is_ambiguous
        )

    # Overall UX verdict
    evals = result["evaluations"]
    issues = []

    if "response_time" in evals and not evals["response_time"]["meets_vision_requirement"]:
        issues.append("Response time exceeds 3-second threshold")
    if "error_message" in evals and evals["error_message"]["quality"] in ("poor", "missing"):
        issues.append("Error message quality is poor or missing")
    if "sql_preview" in evals and not evals["sql_preview"]["has_sql_preview"]:
        issues.append("No SQL preview shown before execution")
    if "ambiguity" in evals and evals["ambiguity"].get("applicable") and not evals["ambiguity"]["properly_handled"]:
        issues.append("Ambiguous input not properly handled")

    result["verdict"] = "PASS" if not issues else "FAIL"
    result["issues"] = issues

    return result


def main():
    parser = argparse.ArgumentParser(description="UX Evaluator for nl2sql")
    parser.add_argument("--test-cases", help="JSON file with UX test cases")
    parser.add_argument("--endpoint", help="HTTP endpoint for the nl2sql service")
    parser.add_argument("--command", help="CLI command to invoke the translator")
    parser.add_argument("--responses", help="JSON file with pre-recorded responses")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout per query")
    args = parser.parse_args()

    endpoint = args.endpoint or os.environ.get("NL2SQL_ENDPOINT")
    command = args.command or os.environ.get("NL2SQL_COMMAND")

    # Load test cases
    if args.test_cases:
        with open(args.test_cases) as f:
            data = json.load(f)
        cases = data.get("test_cases", data) if isinstance(data, dict) else data
    else:
        # Default UX test cases
        cases = [
            {"natural_language": "Show me all users", "category": "basic", "expects_error": False},
            {"natural_language": "asdfghjkl", "category": "nonsense", "expects_error": True},
            {"natural_language": "", "category": "empty", "expects_error": True},
            {"natural_language": "Get the records", "category": "ambiguous", "is_ambiguous": True},
            {"natural_language": "How many users signed up last month?", "category": "analytics", "expects_error": False},
        ]

    results = []
    for tc in cases:
        result = run_ux_test(tc, endpoint, command, args.timeout)
        results.append(result)

    # Aggregate
    total = len(results)
    passed = sum(1 for r in results if r["verdict"] == "PASS")

    # Collect all unique issues
    all_issues = set()
    for r in results:
        all_issues.update(r.get("issues", []))

    # Response time stats
    times = [
        r["evaluations"]["response_time"]["elapsed_seconds"]
        for r in results
        if "response_time" in r.get("evaluations", {})
    ]

    output = {
        "summary": {
            "total_cases": total,
            "passed": passed,
            "failed": total - passed,
            "ux_score": round(passed / total, 3) if total > 0 else 0,
            "common_issues": sorted(all_issues),
            "avg_response_time": round(sum(times) / len(times), 3) if times else None,
        },
        "results": results,
    }

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
