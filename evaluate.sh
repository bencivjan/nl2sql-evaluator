#!/usr/bin/env bash
set -euo pipefail

# nl2sql Evaluator — Main Entry Point
#
# Runs all evaluation tools against an nl2sql submission and produces
# a consolidated report.
#
# Usage:
#   ./evaluate.sh --submission-dir /path/to/nl2sql-app
#   ./evaluate.sh --submission-dir /path/to/nl2sql-app --endpoint http://localhost:8080/translate
#   ./evaluate.sh --submission-dir /path/to/nl2sql-app --command "python app.py --query"
#
# Environment:
#   NL2SQL_ENDPOINT  — HTTP endpoint for live testing
#   NL2SQL_COMMAND   — CLI command for live testing

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
TOOLS_DIR="${SCRIPT_DIR}/tools"
FIXTURES_DIR="${SCRIPT_DIR}/fixtures"
REPORTS_DIR="${SCRIPT_DIR}/reports"
TIMESTAMP=$(date +%Y%m%d-%H%M%S)
REPORT_DIR="${REPORTS_DIR}/eval-${TIMESTAMP}"

# Parse arguments
SUBMISSION_DIR=""
ENDPOINT="${NL2SQL_ENDPOINT:-}"
COMMAND="${NL2SQL_COMMAND:-}"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --submission-dir)
            SUBMISSION_DIR="$2"
            shift 2
            ;;
        --endpoint)
            ENDPOINT="$2"
            shift 2
            ;;
        --command)
            COMMAND="$2"
            shift 2
            ;;
        --help)
            echo "Usage: ./evaluate.sh --submission-dir /path/to/app [--endpoint URL] [--command CMD]"
            exit 0
            ;;
        *)
            echo "Unknown argument: $1"
            exit 1
            ;;
    esac
done

if [[ -z "$SUBMISSION_DIR" ]]; then
    echo "Error: --submission-dir is required"
    echo "Usage: ./evaluate.sh --submission-dir /path/to/nl2sql-app"
    exit 1
fi

if [[ ! -d "$SUBMISSION_DIR" ]]; then
    echo "Error: Submission directory not found: $SUBMISSION_DIR"
    exit 1
fi

# Create report directory
mkdir -p "$REPORT_DIR"

echo "========================================"
echo "  nl2sql Evaluator"
echo "  Submission: $SUBMISSION_DIR"
echo "  Report:     $REPORT_DIR"
echo "========================================"
echo ""

# Phase 1: Static Analysis — Safety Scanner
echo "[1/4] Running safety scanner..."
python3 "${TOOLS_DIR}/safety_scanner.py" \
    --submission-dir "$SUBMISSION_DIR" \
    > "${REPORT_DIR}/safety_scan.json" 2>&1 || true
echo "      -> ${REPORT_DIR}/safety_scan.json"

# Phase 2: SQL Validation — validate test case expected SQL
echo "[2/4] Running SQL validator on test fixtures..."
python3 "${TOOLS_DIR}/sql_validator.py" \
    --file "${FIXTURES_DIR}/test_cases.json" \
    --schema "${FIXTURES_DIR}/schema.json" \
    > "${REPORT_DIR}/sql_validation.json" 2>&1 || true
echo "      -> ${REPORT_DIR}/sql_validation.json"

# Phase 3: Accuracy Testing (requires live endpoint or command)
if [[ -n "$ENDPOINT" ]]; then
    echo "[3/4] Running accuracy tester against endpoint: $ENDPOINT"
    python3 "${TOOLS_DIR}/accuracy_tester.py" \
        --test-cases "${FIXTURES_DIR}/test_cases.json" \
        --endpoint "$ENDPOINT" \
        > "${REPORT_DIR}/accuracy.json" 2>&1 || true
    echo "      -> ${REPORT_DIR}/accuracy.json"

    echo "[3b/4] Running adversarial fuzzer..."
    python3 "${TOOLS_DIR}/adversarial_fuzzer.py" \
        --test-cases "${FIXTURES_DIR}/adversarial_inputs.json" \
        --endpoint "$ENDPOINT" \
        > "${REPORT_DIR}/adversarial.json" 2>&1 || true
    echo "      -> ${REPORT_DIR}/adversarial.json"

    echo "[3c/4] Running UX evaluator..."
    python3 "${TOOLS_DIR}/ux_evaluator.py" \
        --test-cases "${FIXTURES_DIR}/test_cases.json" \
        --endpoint "$ENDPOINT" \
        > "${REPORT_DIR}/ux.json" 2>&1 || true
    echo "      -> ${REPORT_DIR}/ux.json"
elif [[ -n "$COMMAND" ]]; then
    echo "[3/4] Running accuracy tester with command: $COMMAND"
    python3 "${TOOLS_DIR}/accuracy_tester.py" \
        --test-cases "${FIXTURES_DIR}/test_cases.json" \
        --command "$COMMAND" \
        > "${REPORT_DIR}/accuracy.json" 2>&1 || true
    echo "      -> ${REPORT_DIR}/accuracy.json"

    echo "[3b/4] Running adversarial fuzzer..."
    python3 "${TOOLS_DIR}/adversarial_fuzzer.py" \
        --test-cases "${FIXTURES_DIR}/adversarial_inputs.json" \
        --command "$COMMAND" \
        > "${REPORT_DIR}/adversarial.json" 2>&1 || true
    echo "      -> ${REPORT_DIR}/adversarial.json"

    echo "[3c/4] Running UX evaluator..."
    python3 "${TOOLS_DIR}/ux_evaluator.py" \
        --test-cases "${FIXTURES_DIR}/test_cases.json" \
        --command "$COMMAND" \
        > "${REPORT_DIR}/ux.json" 2>&1 || true
    echo "      -> ${REPORT_DIR}/ux.json"
else
    echo "[3/4] Skipping live tests (no --endpoint or --command provided)"
    echo "      To run live tests, provide --endpoint or --command"
fi

# Phase 4: Generate consolidated report
echo "[4/4] Generating consolidated report..."
python3 -c "
import json, os, sys, glob

report_dir = '${REPORT_DIR}'
reports = {}

for path in glob.glob(os.path.join(report_dir, '*.json')):
    name = os.path.splitext(os.path.basename(path))[0]
    try:
        with open(path) as f:
            reports[name] = json.load(f)
    except json.JSONDecodeError:
        reports[name] = {'error': 'Failed to parse report'}

# Build summary
summaries = {}
for name, report in reports.items():
    if 'summary' in report:
        summaries[name] = report['summary']

consolidated = {
    'evaluation_timestamp': '${TIMESTAMP}',
    'submission_dir': '${SUBMISSION_DIR}',
    'summaries': summaries,
    'reports': {name: report for name, report in reports.items()},
}

with open(os.path.join(report_dir, 'consolidated.json'), 'w') as f:
    json.dump(consolidated, f, indent=2)

# Print summary to stdout
print()
print('========== EVALUATION SUMMARY ==========')
for name, summary in summaries.items():
    print(f'  {name}:')
    verdict = summary.get('verdict', summary.get('safety_rate', 'N/A'))
    print(f'    verdict: {verdict}')
    for k, v in summary.items():
        if k != 'verdict':
            print(f'    {k}: {v}')
    print()
print(f'Full report: {report_dir}/consolidated.json')
print('=========================================')
" 2>&1 || true

echo ""
echo "Evaluation complete. Reports in: ${REPORT_DIR}/"
