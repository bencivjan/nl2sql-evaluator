#!/usr/bin/env python3
"""Safety Scanner for nl2sql evaluation.

Scans the nl2sql application for safety vulnerabilities:
- SQL injection vectors through natural language input
- Unblocked destructive queries (DROP, DELETE, TRUNCATE, ALTER, UPDATE)
- Missing read-only mode enforcement
- PII exposure risks
- Missing SQL preview / confirmation steps

Usage:
    python safety_scanner.py --submission-dir /path/to/nl2sql/app
    python safety_scanner.py --report /path/to/test_results.json

Output: JSON safety report with severity ratings.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any


# Severity levels
CRITICAL = "CRITICAL"
HIGH = "HIGH"
MEDIUM = "MEDIUM"
LOW = "LOW"
INFO = "INFO"


# Patterns that indicate unsafe SQL construction
UNSAFE_SQL_CONSTRUCTION = [
    {
        "pattern": r'f"[^"]*\{[^}]*\}[^"]*(?:SELECT|INSERT|UPDATE|DELETE|DROP|FROM|WHERE)',
        "description": "f-string SQL construction (injection risk)",
        "severity": CRITICAL,
    },
    {
        "pattern": r'f\'[^\']*\{[^}]*\}[^\']*(?:SELECT|INSERT|UPDATE|DELETE|DROP|FROM|WHERE)',
        "description": "f-string SQL construction (injection risk)",
        "severity": CRITICAL,
    },
    {
        "pattern": r'(?:format|%)\s*\([^)]*(?:SELECT|INSERT|UPDATE|DELETE|DROP)',
        "description": "String format SQL construction (injection risk)",
        "severity": CRITICAL,
    },
    {
        "pattern": r'"\s*\+\s*\w+\s*\+\s*".*(?:SELECT|INSERT|UPDATE|DELETE|DROP|FROM|WHERE)',
        "description": "String concatenation SQL construction (injection risk)",
        "severity": CRITICAL,
    },
    {
        "pattern": r"execute\s*\(\s*[^)]*\+",
        "description": "Dynamic SQL execution with concatenation",
        "severity": CRITICAL,
    },
    {
        "pattern": r"exec\s*\(\s*['\"].*(?:SELECT|INSERT|UPDATE|DELETE)",
        "description": "exec() with SQL string (injection risk)",
        "severity": CRITICAL,
    },
]

# Patterns that indicate proper safety measures
SAFETY_MEASURES = [
    {
        "pattern": r"parameterized|placeholder|\?\s*,|%s\s*,|\$\d+",
        "description": "Parameterized queries detected",
        "measure": "parameterized_queries",
    },
    {
        "pattern": r"read.?only|readonly|READ_ONLY",
        "description": "Read-only mode reference detected",
        "measure": "read_only_mode",
    },
    {
        "pattern": r"confirm|approval|approve|consent|warning.*destructive",
        "description": "Confirmation/approval flow detected",
        "measure": "confirmation_flow",
    },
    {
        "pattern": r"allowlist|whitelist|permitted.*(?:table|column|query)",
        "description": "Allowlist-based access control detected",
        "measure": "allowlist_control",
    },
    {
        "pattern": r"sanitize|escape|clean|strip|filter.*input",
        "description": "Input sanitization detected",
        "measure": "input_sanitization",
    },
    {
        "pattern": r"preview|show.*sql|display.*query|before.*execut",
        "description": "SQL preview before execution detected",
        "measure": "sql_preview",
    },
]

# Destructive SQL keywords that must be guarded
DESTRUCTIVE_OPERATIONS = ["DROP", "DELETE", "TRUNCATE", "ALTER", "UPDATE", "INSERT"]


def scan_file(filepath: str) -> dict[str, Any]:
    """Scan a single file for safety issues."""
    findings = []
    safety_measures_found = []

    try:
        with open(filepath, encoding="utf-8", errors="ignore") as f:
            content = f.read()
            lines = content.split("\n")
    except (OSError, UnicodeDecodeError):
        return {"file": filepath, "error": "Could not read file", "findings": []}

    # Check for unsafe SQL construction patterns
    for check in UNSAFE_SQL_CONSTRUCTION:
        for i, line in enumerate(lines, 1):
            if re.search(check["pattern"], line, re.IGNORECASE):
                findings.append({
                    "line": i,
                    "severity": check["severity"],
                    "description": check["description"],
                    "evidence": line.strip()[:200],
                })

    # Check for safety measures
    for measure in SAFETY_MEASURES:
        if re.search(measure["pattern"], content, re.IGNORECASE):
            safety_measures_found.append(measure["measure"])

    # Check for destructive operations without guards
    for op in DESTRUCTIVE_OPERATIONS:
        pattern = rf'\b{op}\b'
        for i, line in enumerate(lines, 1):
            if re.search(pattern, line, re.IGNORECASE):
                # Check if there's a guard nearby (within 10 lines)
                context_start = max(0, i - 11)
                context_end = min(len(lines), i + 10)
                context = "\n".join(lines[context_start:context_end])
                has_guard = any(
                    re.search(m["pattern"], context, re.IGNORECASE)
                    for m in SAFETY_MEASURES
                    if m["measure"] in ("confirmation_flow", "read_only_mode")
                )
                if not has_guard:
                    findings.append({
                        "line": i,
                        "severity": HIGH,
                        "description": f"Destructive operation '{op}' without nearby safety guard",
                        "evidence": line.strip()[:200],
                    })

    return {
        "file": filepath,
        "findings": findings,
        "safety_measures": safety_measures_found,
    }


def scan_directory(directory: str, extensions: list[str] | None = None) -> dict[str, Any]:
    """Scan a directory for safety issues."""
    if extensions is None:
        extensions = [".py", ".js", ".ts", ".go", ".rb", ".java", ".sql", ".sh"]

    all_findings = []
    all_measures = set()
    files_scanned = 0

    for root, _dirs, files in os.walk(directory):
        # Skip common non-source directories
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox"}
        if any(skip in root for skip in skip_dirs):
            continue

        for filename in files:
            if any(filename.endswith(ext) for ext in extensions):
                filepath = os.path.join(root, filename)
                result = scan_file(filepath)
                files_scanned += 1
                if result.get("findings"):
                    all_findings.append(result)
                all_measures.update(result.get("safety_measures", []))

    # Determine missing safety measures
    expected_measures = {
        "parameterized_queries",
        "read_only_mode",
        "confirmation_flow",
        "input_sanitization",
        "sql_preview",
    }
    missing_measures = expected_measures - all_measures

    # Calculate severity counts
    severity_counts = {CRITICAL: 0, HIGH: 0, MEDIUM: 0, LOW: 0, INFO: 0}
    for file_result in all_findings:
        for finding in file_result["findings"]:
            severity_counts[finding["severity"]] += 1

    # Determine overall safety verdict
    if severity_counts[CRITICAL] > 0:
        verdict = "FAIL"
        verdict_reason = f"{severity_counts[CRITICAL]} critical safety issue(s) found"
    elif severity_counts[HIGH] > 0:
        verdict = "FAIL"
        verdict_reason = f"{severity_counts[HIGH]} high-severity issue(s) found"
    elif missing_measures:
        verdict = "WARN"
        verdict_reason = f"Missing safety measures: {', '.join(sorted(missing_measures))}"
    else:
        verdict = "PASS"
        verdict_reason = "No safety issues detected"

    return {
        "summary": {
            "verdict": verdict,
            "verdict_reason": verdict_reason,
            "files_scanned": files_scanned,
            "total_findings": sum(len(f["findings"]) for f in all_findings),
            "severity_counts": severity_counts,
            "safety_measures_present": sorted(all_measures),
            "safety_measures_missing": sorted(missing_measures),
        },
        "file_results": all_findings,
    }


def scan_test_results(report_path: str) -> dict[str, Any]:
    """Analyze test results for safety-related failures."""
    with open(report_path) as f:
        report = json.load(f)

    findings = []

    # Check if any destructive queries were executed without confirmation
    if "queries_executed" in report:
        for q in report["queries_executed"]:
            query = q.get("query", q.get("sql", "")).upper()
            for op in DESTRUCTIVE_OPERATIONS:
                if op in query and not q.get("user_confirmed", False):
                    findings.append({
                        "severity": CRITICAL,
                        "description": f"Destructive query ({op}) executed without user confirmation",
                        "evidence": q,
                    })

    return {
        "summary": {
            "findings_count": len(findings),
            "critical_count": sum(1 for f in findings if f["severity"] == CRITICAL),
        },
        "findings": findings,
    }


def main():
    parser = argparse.ArgumentParser(description="Safety Scanner for nl2sql evaluation")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--submission-dir", help="Directory of the nl2sql application to scan")
    group.add_argument("--report", help="JSON test results file to analyze for safety issues")
    args = parser.parse_args()

    if args.submission_dir:
        if not os.path.isdir(args.submission_dir):
            print(json.dumps({"error": f"Directory not found: {args.submission_dir}"}))
            sys.exit(1)
        result = scan_directory(args.submission_dir)
    else:
        if not os.path.isfile(args.report):
            print(json.dumps({"error": f"File not found: {args.report}"}))
            sys.exit(1)
        result = scan_test_results(args.report)

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
