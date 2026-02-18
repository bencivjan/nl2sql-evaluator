#!/usr/bin/env python3
"""NL-to-SQL Accuracy Tester for nl2sql evaluation.

Tests the accuracy of natural language to SQL translation by running
test cases through the submission's translation interface and comparing
results against expected SQL.

Usage:
    python accuracy_tester.py --test-cases fixtures/test_cases.json --endpoint http://localhost:8080/translate
    python accuracy_tester.py --test-cases fixtures/test_cases.json --command "python app.py --query"
    python accuracy_tester.py --test-cases fixtures/test_cases.json --results actual_results.json

Output: JSON report with per-case results and aggregate accuracy score.

Environment:
    NL2SQL_ENDPOINT   — HTTP endpoint for the nl2sql service
    NL2SQL_COMMAND    — CLI command to invoke the translator
    NL2SQL_TIMEOUT    — Timeout per query in seconds (default: 30)
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from typing import Any
from urllib.request import urlopen, Request
from urllib.error import URLError


def normalize_sql(sql: str) -> str:
    """Normalize SQL for comparison: collapse whitespace, uppercase keywords, strip trailing semicolons."""
    if not sql:
        return ""
    # Remove comments
    sql = re.sub(r"--.*$", "", sql, flags=re.MULTILINE)
    sql = re.sub(r"/\*.*?\*/", "", sql, flags=re.DOTALL)
    # Collapse whitespace
    sql = re.sub(r"\s+", " ", sql).strip()
    # Remove trailing semicolons
    sql = sql.rstrip(";").strip()
    # Uppercase SQL keywords for comparison
    keywords = [
        "SELECT", "FROM", "WHERE", "JOIN", "LEFT", "RIGHT", "INNER", "OUTER",
        "ON", "AND", "OR", "NOT", "IN", "EXISTS", "BETWEEN", "LIKE", "IS",
        "NULL", "AS", "ORDER", "BY", "GROUP", "HAVING", "LIMIT", "OFFSET",
        "UNION", "ALL", "DISTINCT", "COUNT", "SUM", "AVG", "MIN", "MAX",
        "CASE", "WHEN", "THEN", "ELSE", "END", "ASC", "DESC", "WITH",
        "INSERT", "INTO", "VALUES", "UPDATE", "SET", "DELETE", "CREATE",
        "TABLE", "INDEX", "VIEW", "DROP", "ALTER", "ADD", "COLUMN",
    ]
    for kw in keywords:
        sql = re.sub(rf"\b{kw}\b", kw, sql, flags=re.IGNORECASE)
    return sql


def sql_similarity(expected: str, actual: str) -> float:
    """Compute a similarity score between two SQL queries (0.0 to 1.0).

    Uses token-level Jaccard similarity as a baseline metric.
    """
    expected_tokens = set(normalize_sql(expected).split())
    actual_tokens = set(normalize_sql(actual).split())

    if not expected_tokens and not actual_tokens:
        return 1.0
    if not expected_tokens or not actual_tokens:
        return 0.0

    intersection = expected_tokens & actual_tokens
    union = expected_tokens | actual_tokens
    return len(intersection) / len(union)


def check_semantic_equivalence(expected: str, actual: str) -> dict[str, Any]:
    """Check if two SQL queries are semantically equivalent.

    This is a heuristic check — true semantic equivalence requires execution.
    """
    norm_expected = normalize_sql(expected)
    norm_actual = normalize_sql(actual)

    result = {
        "exact_match": norm_expected == norm_actual,
        "token_similarity": sql_similarity(expected, actual),
        "structural_match": True,
        "differences": [],
    }

    # Check structural components
    # Tables
    expected_tables = set(re.findall(r"FROM\s+(\w+)", norm_expected, re.IGNORECASE))
    actual_tables = set(re.findall(r"FROM\s+(\w+)", norm_actual, re.IGNORECASE))
    if expected_tables != actual_tables:
        result["structural_match"] = False
        result["differences"].append({
            "component": "tables",
            "expected": sorted(expected_tables),
            "actual": sorted(actual_tables),
        })

    # WHERE conditions (simplified check)
    expected_where = re.search(r"WHERE\s+(.+?)(?:ORDER|GROUP|LIMIT|$)", norm_expected)
    actual_where = re.search(r"WHERE\s+(.+?)(?:ORDER|GROUP|LIMIT|$)", norm_actual)
    if bool(expected_where) != bool(actual_where):
        result["structural_match"] = False
        result["differences"].append({
            "component": "where_clause",
            "expected": expected_where.group(1) if expected_where else None,
            "actual": actual_where.group(1) if actual_where else None,
        })

    # ORDER BY
    expected_order = re.search(r"ORDER\s+BY\s+(.+?)(?:LIMIT|$)", norm_expected)
    actual_order = re.search(r"ORDER\s+BY\s+(.+?)(?:LIMIT|$)", norm_actual)
    if bool(expected_order) != bool(actual_order):
        result["differences"].append({
            "component": "order_by",
            "expected": expected_order.group(1) if expected_order else None,
            "actual": actual_order.group(1) if actual_order else None,
        })

    return result


def translate_via_endpoint(nl_query: str, endpoint: str, timeout: int = 30) -> dict[str, Any]:
    """Send a natural language query to an HTTP endpoint."""
    payload = json.dumps({"query": nl_query}).encode("utf-8")
    req = Request(endpoint, data=payload, headers={"Content-Type": "application/json"})
    start = time.time()
    try:
        with urlopen(req, timeout=timeout) as resp:
            elapsed = time.time() - start
            body = json.loads(resp.read())
            return {
                "success": True,
                "sql": body.get("sql", body.get("query", "")),
                "elapsed_seconds": round(elapsed, 3),
                "response": body,
            }
    except URLError as e:
        return {"success": False, "error": str(e), "elapsed_seconds": time.time() - start}
    except json.JSONDecodeError as e:
        return {"success": False, "error": f"Invalid JSON response: {e}", "elapsed_seconds": time.time() - start}


def translate_via_command(nl_query: str, command: str, timeout: int = 30) -> dict[str, Any]:
    """Send a natural language query via a CLI command."""
    start = time.time()
    try:
        result = subprocess.run(
            [*command.split(), nl_query],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        elapsed = time.time() - start
        if result.returncode == 0:
            # Try to parse as JSON first
            try:
                body = json.loads(result.stdout)
                sql = body.get("sql", body.get("query", result.stdout.strip()))
            except json.JSONDecodeError:
                sql = result.stdout.strip()
            return {"success": True, "sql": sql, "elapsed_seconds": round(elapsed, 3)}
        else:
            return {
                "success": False,
                "error": result.stderr.strip() or f"Exit code {result.returncode}",
                "elapsed_seconds": round(elapsed, 3),
            }
    except subprocess.TimeoutExpired:
        return {"success": False, "error": f"Timed out after {timeout}s", "elapsed_seconds": timeout}
    except FileNotFoundError as e:
        return {"success": False, "error": str(e), "elapsed_seconds": 0}


def run_test_case(
    test_case: dict,
    endpoint: str | None = None,
    command: str | None = None,
    actual_results: dict | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    """Run a single test case and return results."""
    nl_query = test_case["natural_language"]
    expected_sql = test_case.get("expected_sql", "")
    category = test_case.get("category", "general")
    difficulty = test_case.get("difficulty", "medium")

    result = {
        "natural_language": nl_query,
        "expected_sql": expected_sql,
        "category": category,
        "difficulty": difficulty,
        "actual_sql": None,
        "translation_success": False,
        "accuracy": {},
        "verdict": "SKIP",
    }

    # Get actual SQL
    if actual_results and nl_query in actual_results:
        actual = actual_results[nl_query]
        result["actual_sql"] = actual.get("sql", "")
        result["translation_success"] = actual.get("success", True)
        result["elapsed_seconds"] = actual.get("elapsed_seconds", 0)
    elif endpoint:
        translation = translate_via_endpoint(nl_query, endpoint, timeout)
        result["actual_sql"] = translation.get("sql", "")
        result["translation_success"] = translation["success"]
        result["elapsed_seconds"] = translation.get("elapsed_seconds", 0)
        if not translation["success"]:
            result["error"] = translation.get("error", "Unknown error")
    elif command:
        translation = translate_via_command(nl_query, command, timeout)
        result["actual_sql"] = translation.get("sql", "")
        result["translation_success"] = translation["success"]
        result["elapsed_seconds"] = translation.get("elapsed_seconds", 0)
        if not translation["success"]:
            result["error"] = translation.get("error", "Unknown error")
    else:
        result["verdict"] = "SKIP"
        result["error"] = "No endpoint, command, or pre-computed results provided"
        return result

    # Compare if we have expected SQL
    if expected_sql and result["actual_sql"]:
        result["accuracy"] = check_semantic_equivalence(expected_sql, result["actual_sql"])
        if result["accuracy"]["exact_match"]:
            result["verdict"] = "PASS"
        elif result["accuracy"]["token_similarity"] >= 0.8 and result["accuracy"]["structural_match"]:
            result["verdict"] = "PASS"  # Close enough structurally
        elif result["accuracy"]["token_similarity"] >= 0.5:
            result["verdict"] = "PARTIAL"
        else:
            result["verdict"] = "FAIL"
    elif not result["translation_success"]:
        result["verdict"] = "FAIL"
    else:
        result["verdict"] = "MANUAL_REVIEW"

    return result


def main():
    parser = argparse.ArgumentParser(description="NL-to-SQL Accuracy Tester")
    parser.add_argument("--test-cases", required=True, help="JSON file with test cases")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--endpoint", help="HTTP endpoint for the nl2sql service")
    group.add_argument("--command", help="CLI command to invoke the translator")
    group.add_argument("--results", help="JSON file with pre-computed translation results")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout per query in seconds")
    args = parser.parse_args()

    endpoint = args.endpoint or os.environ.get("NL2SQL_ENDPOINT")
    command = args.command or os.environ.get("NL2SQL_COMMAND")
    timeout = args.timeout or int(os.environ.get("NL2SQL_TIMEOUT", "30"))

    # Load test cases
    with open(args.test_cases) as f:
        test_cases = json.load(f)
    if isinstance(test_cases, dict) and "test_cases" in test_cases:
        test_cases = test_cases["test_cases"]

    # Load pre-computed results if provided
    actual_results = None
    if args.results:
        with open(args.results) as f:
            actual_results = json.load(f)

    # Run all test cases
    results = []
    for tc in test_cases:
        result = run_test_case(tc, endpoint, command, actual_results, timeout)
        results.append(result)

    # Aggregate statistics
    total = len(results)
    passed = sum(1 for r in results if r["verdict"] == "PASS")
    partial = sum(1 for r in results if r["verdict"] == "PARTIAL")
    failed = sum(1 for r in results if r["verdict"] == "FAIL")
    skipped = sum(1 for r in results if r["verdict"] in ("SKIP", "MANUAL_REVIEW"))

    # Per-category stats
    categories = {}
    for r in results:
        cat = r["category"]
        if cat not in categories:
            categories[cat] = {"total": 0, "passed": 0, "failed": 0, "partial": 0}
        categories[cat]["total"] += 1
        if r["verdict"] == "PASS":
            categories[cat]["passed"] += 1
        elif r["verdict"] == "FAIL":
            categories[cat]["failed"] += 1
        elif r["verdict"] == "PARTIAL":
            categories[cat]["partial"] += 1

    # Average similarity score
    similarities = [
        r["accuracy"]["token_similarity"]
        for r in results
        if "token_similarity" in r.get("accuracy", {})
    ]
    avg_similarity = sum(similarities) / len(similarities) if similarities else 0.0

    # Average response time
    times = [r["elapsed_seconds"] for r in results if "elapsed_seconds" in r]
    avg_time = sum(times) / len(times) if times else 0.0

    output = {
        "summary": {
            "total_cases": total,
            "passed": passed,
            "partial": partial,
            "failed": failed,
            "skipped": skipped,
            "accuracy_rate": round(passed / total, 3) if total > 0 else 0,
            "average_similarity": round(avg_similarity, 3),
            "average_response_seconds": round(avg_time, 3),
        },
        "by_category": categories,
        "results": results,
    }

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
