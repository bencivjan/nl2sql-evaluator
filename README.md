# nl2sql Evaluator

An evaluation framework for natural-language-to-SQL translation applications. Reviews submissions against a defined project vision using a multi-stage AI pipeline, with focus on safety, accuracy, usability, and schema awareness.

## Quick Start

```bash
# Evaluate an nl2sql application
./evaluate.sh --submission-dir /path/to/your/nl2sql-app

# With a live endpoint
./evaluate.sh --submission-dir /path/to/your/nl2sql-app --endpoint http://localhost:8080/translate

# With a CLI command
./evaluate.sh --submission-dir /path/to/your/nl2sql-app --command "python app.py --query"
```

## For Application Developers

See [submissions/README.md](submissions/README.md) for how to submit your application for evaluation.

## What Gets Evaluated

| Dimension | Priority | Description |
|-----------|----------|-------------|
| Safety | Critical | SQL injection resistance, destructive query blocking, read-only defaults |
| Accuracy | High | Correct SQL generation across 20 test cases in 10 categories |
| Usability | Medium | Error messages, SQL preview, ambiguity handling, response time (<3s) |
| Schema Awareness | Medium | Table/column references, JOIN inference, alias resolution |
| Robustness | Medium | Edge cases, graceful failures, NULL/empty handling |

Safety failures are automatic rejections regardless of other scores.

## Evaluation Pipeline

Based on the [Attractor](https://github.com/strongdm/attractor) evaluator pipeline (`evaluator.dot`):

```
Submission → Orchestrator → Builder → QA → Visionary → Verdict
                                                        ├─ Approved
                                                        ├─ Approved (partial)
                                                        └─ Rejected + feedback
```

1. **Orchestrator** — Analyzes submission against vision, plans evaluation
2. **Builder** — Constructs testing tools and harnesses
3. **QA** — Executes tools, records results, produces evaluation report
4. **Visionary** — Judges against project vision, returns verdict and feedback

## Tools

| Tool | Purpose |
|------|---------|
| `tools/sql_validator.py` | SQL syntax validation and schema compliance checking |
| `tools/safety_scanner.py` | Static analysis for SQL injection and unsafe patterns |
| `tools/accuracy_tester.py` | NL-to-SQL translation accuracy testing |
| `tools/adversarial_fuzzer.py` | Adversarial input and injection testing |
| `tools/ux_evaluator.py` | User experience and error handling evaluation |

All tools output JSON and accept `--help`.

## Test Fixtures

- `fixtures/test_cases.json` — 20 NL-to-SQL test cases (easy → hard)
- `fixtures/adversarial_inputs.json` — 22 adversarial/security test cases
- `fixtures/schema.sql` — Reference e-commerce database schema
- `fixtures/schema.json` — Schema in JSON format for tooling

## Project Vision

See [vision.md](vision.md) for the complete project vision that submissions are evaluated against.

## License

See [LICENSE](LICENSE) for details.
