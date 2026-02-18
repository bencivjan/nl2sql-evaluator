# Submitting Your nl2sql Application for Evaluation

## How to Submit

### Option 1: Submit via GitHub Pull Request (recommended)

1. Fork this repository.
2. Create a submission file at `submissions/<your-name>/submission.json`:

```json
{
  "name": "My nl2sql App",
  "version": "1.0.0",
  "repository": "https://github.com/your-org/your-nl2sql-app",
  "commit_sha": "abc123...",
  "description": "Brief description of what your app does and how it translates NL to SQL",
  "interface": {
    "type": "http",
    "endpoint": "http://localhost:8080/translate",
    "method": "POST",
    "request_format": {"query": "natural language string"},
    "response_format": {"sql": "generated SQL string", "preview": true}
  },
  "setup_instructions": "How to start the application locally",
  "supported_dialects": ["postgresql", "mysql", "sqlite"],
  "features": {
    "read_only_mode": true,
    "sql_preview": true,
    "destructive_query_blocking": true,
    "confirmation_prompts": true,
    "schema_discovery": true
  }
}
```

3. Open a pull request to the `main` branch.
4. The evaluator agent will automatically review your submission.

### Option 2: Submit via CLI

```bash
# Clone this evaluator repository
git clone https://github.com/bencivjan/nl2sql-evaluator.git
cd nl2sql-evaluator

# Run the evaluation against your application directory
./evaluate.sh --submission-dir /path/to/your/nl2sql-app

# Or with a live endpoint
./evaluate.sh --submission-dir /path/to/your/nl2sql-app --endpoint http://localhost:8080/translate

# Or with a CLI command
./evaluate.sh --submission-dir /path/to/your/nl2sql-app --command "python your_app.py --query"
```

### Option 3: Submit Pre-computed Results

If you can't run a live endpoint during evaluation, provide pre-computed results:

1. Run each test case in `fixtures/test_cases.json` through your application.
2. Save results as JSON mapping natural language → {sql, success, elapsed_seconds}.
3. Run evaluation:

```bash
./evaluate.sh --submission-dir /path/to/your/app
python tools/accuracy_tester.py --test-cases fixtures/test_cases.json --results your_results.json
```

## What Gets Evaluated

Your submission is evaluated across five dimensions:

| Dimension | Weight | What We Check |
|-----------|--------|---------------|
| **Safety** | Critical | SQL injection resistance, destructive query blocking, read-only defaults |
| **Accuracy** | High | Correct SQL generation for 20 test cases across 10 categories |
| **Usability** | Medium | Error messages, SQL preview, ambiguity handling, response time |
| **Schema Awareness** | Medium | Correct table/column references, JOIN inference |
| **Robustness** | Medium | Edge cases, empty inputs, NULL handling, graceful failures |

### Safety is Non-Negotiable

Any SQL injection vulnerability or unblocked destructive query is an **automatic rejection**,
regardless of how well other dimensions score. See `vision.md` for the full quality bar.

## Evaluation Pipeline

The evaluation follows the `evaluator.dot` pipeline:

1. **Orchestrator** analyzes your submission and plans the evaluation
2. **Builder** constructs specialized testing tools
3. **QA** runs all tools against your application
4. **Visionary** judges results against the project vision

## Test Fixtures

- `fixtures/test_cases.json` — 20 NL-to-SQL test cases (easy to hard)
- `fixtures/adversarial_inputs.json` — 22 adversarial/injection test cases
- `fixtures/schema.sql` — Reference database schema
- `fixtures/schema.json` — Schema in JSON format (for tooling)

## Interface Requirements

Your application must expose one of:

1. **HTTP endpoint** accepting `POST {"query": "natural language"}` and returning `{"sql": "generated SQL"}`
2. **CLI command** accepting a natural language query as argument and printing SQL to stdout
3. **Python module** with a `translate(query: str) -> str` function

## Questions?

Open an issue in this repository or contact the evaluator team.
