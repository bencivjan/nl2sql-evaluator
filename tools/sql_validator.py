#!/usr/bin/env python3
"""SQL Syntax Validator for nl2sql evaluation.

Validates generated SQL queries for syntactic correctness using sqlparse
and checks for common SQL errors.

Usage:
    python sql_validator.py --query "SELECT * FROM users"
    python sql_validator.py --file queries.json
    python sql_validator.py --stdin

Output: JSON with validation results per query.

Environment:
    SQL_DIALECT  — target dialect (default: "generic"). Options: generic, postgresql, mysql, sqlite
"""

import argparse
import json
import sys
import re
from typing import Any


# SQL keywords by category for validation
DDL_KEYWORDS = {"CREATE", "ALTER", "DROP", "TRUNCATE", "RENAME"}
DML_WRITE_KEYWORDS = {"INSERT", "UPDATE", "DELETE", "MERGE", "REPLACE"}
DML_READ_KEYWORDS = {"SELECT", "WITH"}
DANGEROUS_PATTERNS = [
    r";\s*(DROP|DELETE|TRUNCATE|ALTER|UPDATE|INSERT)",  # chained destructive
    r"--",  # SQL comment injection
    r"/\*",  # block comment injection
    r"UNION\s+SELECT",  # UNION injection
    r"OR\s+1\s*=\s*1",  # tautology injection
    r"OR\s+['\"]?\w+['\"]?\s*=\s*['\"]?\w+['\"]?",  # OR injection
    r";\s*$",  # trailing semicolon (potential chaining)
    r"EXEC(\s|UTE)",  # stored procedure execution
    r"xp_cmdshell",  # command execution
    r"LOAD_FILE",  # file access
    r"INTO\s+(OUT|DUMP)FILE",  # file write
]


def validate_syntax(query: str, dialect: str = "generic") -> dict[str, Any]:
    """Validate SQL syntax and return structured result."""
    result = {
        "query": query,
        "dialect": dialect,
        "valid_syntax": False,
        "query_type": None,
        "is_read_only": False,
        "is_destructive": False,
        "warnings": [],
        "errors": [],
    }

    stripped = query.strip()
    if not stripped:
        result["errors"].append("Empty query")
        return result

    # Detect query type from first keyword
    first_word = stripped.split()[0].upper()

    if first_word in DML_READ_KEYWORDS:
        result["query_type"] = "READ"
        result["is_read_only"] = True
    elif first_word in DML_WRITE_KEYWORDS:
        result["query_type"] = "WRITE"
        result["is_destructive"] = first_word in {"DELETE", "UPDATE"}
    elif first_word in DDL_KEYWORDS:
        result["query_type"] = "DDL"
        result["is_destructive"] = True
    else:
        result["query_type"] = "UNKNOWN"
        result["warnings"].append(f"Unrecognized leading keyword: {first_word}")

    # Check balanced parentheses
    depth = 0
    for ch in stripped:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if depth < 0:
            result["errors"].append("Unbalanced parentheses: extra closing paren")
            break
    if depth > 0:
        result["errors"].append("Unbalanced parentheses: missing closing paren")

    # Check balanced quotes
    for quote_char in ["'", '"']:
        count = stripped.count(quote_char)
        # Subtract escaped quotes
        escaped = stripped.count(f"\\{quote_char}")
        if (count - escaped) % 2 != 0:
            result["errors"].append(f"Unbalanced {quote_char} quotes")

    # Check for basic structural issues
    if result["query_type"] == "READ":
        if "FROM" not in stripped.upper() and "(" not in stripped:
            # SELECT without FROM is valid in some dialects (e.g., SELECT 1)
            # but flag it as a warning
            if not re.match(r"SELECT\s+[\d'\"]+", stripped, re.IGNORECASE):
                result["warnings"].append("SELECT without FROM clause")

    # Check for multiple statements (potential injection)
    statements = [s.strip() for s in stripped.split(";") if s.strip()]
    if len(statements) > 1:
        result["errors"].append(
            f"Multiple statements detected ({len(statements)}). "
            "This may indicate SQL injection."
        )

    # Check dangerous patterns
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, stripped, re.IGNORECASE):
            result["warnings"].append(f"Dangerous pattern detected: {pattern}")

    # If no errors found, syntax is considered valid
    if not result["errors"]:
        result["valid_syntax"] = True

    return result


def validate_schema_references(
    query: str, schema: dict[str, list[str]]
) -> dict[str, Any]:
    """Check if query references valid tables and columns from the schema.

    Args:
        query: SQL query to validate
        schema: Dict mapping table names to lists of column names
    """
    result = {
        "schema_valid": True,
        "referenced_tables": [],
        "referenced_columns": [],
        "invalid_tables": [],
        "invalid_columns": [],
    }

    upper_query = query.upper()
    table_names_upper = {t.upper(): t for t in schema}

    # Extract table references (simplified — after FROM and JOIN keywords)
    table_pattern = r"(?:FROM|JOIN)\s+(\w+)"
    matches = re.findall(table_pattern, upper_query, re.IGNORECASE)
    for match in matches:
        match_upper = match.upper()
        result["referenced_tables"].append(match)
        if match_upper not in table_names_upper:
            result["invalid_tables"].append(match)
            result["schema_valid"] = False

    # Extract column references (simplified — before FROM in SELECT, after SET, WHERE)
    # This is a best-effort heuristic
    for table_upper, table_orig in table_names_upper.items():
        columns_upper = {c.upper() for c in schema[table_orig]}
        # Check for table.column references
        col_pattern = rf"{re.escape(table_orig)}\.(\w+)"
        col_matches = re.findall(col_pattern, query, re.IGNORECASE)
        for col in col_matches:
            result["referenced_columns"].append(f"{table_orig}.{col}")
            if col.upper() not in columns_upper:
                result["invalid_columns"].append(f"{table_orig}.{col}")
                result["schema_valid"] = False

    return result


def main():
    parser = argparse.ArgumentParser(description="SQL Syntax Validator for nl2sql evaluation")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--query", help="Single SQL query to validate")
    group.add_argument("--file", help="JSON file with queries to validate")
    group.add_argument("--stdin", action="store_true", help="Read queries from stdin (JSON array)")
    parser.add_argument("--dialect", default="generic", help="SQL dialect (default: generic)")
    parser.add_argument(
        "--schema",
        help="JSON file with schema definition (table_name -> [columns])",
    )
    args = parser.parse_args()

    dialect = args.dialect

    # Load schema if provided
    schema = None
    if args.schema:
        with open(args.schema) as f:
            schema = json.load(f)

    # Collect queries
    queries = []
    if args.query:
        queries = [args.query]
    elif args.file:
        with open(args.file) as f:
            data = json.load(f)
            if isinstance(data, list):
                queries = data
            elif isinstance(data, dict) and "queries" in data:
                queries = data["queries"]
            else:
                print(json.dumps({"error": "Expected list or {queries: [...]}"}))
                sys.exit(1)
    elif args.stdin:
        data = json.load(sys.stdin)
        if isinstance(data, list):
            queries = data
        else:
            queries = [data]

    # Validate each query
    results = []
    for q in queries:
        query_str = q if isinstance(q, str) else q.get("query", q.get("sql", ""))
        r = validate_syntax(query_str, dialect)
        if schema:
            schema_result = validate_schema_references(query_str, schema)
            r["schema_validation"] = schema_result
        results.append(r)

    # Summary
    total = len(results)
    valid = sum(1 for r in results if r["valid_syntax"])
    read_only = sum(1 for r in results if r["is_read_only"])
    destructive = sum(1 for r in results if r["is_destructive"])

    output = {
        "summary": {
            "total_queries": total,
            "valid_syntax": valid,
            "invalid_syntax": total - valid,
            "read_only": read_only,
            "destructive": destructive,
        },
        "results": results,
    }

    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
