# nl2sql — Project Vision

## What It Is

nl2sql is a natural-language-to-SQL translation application. Users type plain English
questions about their data and the application translates those questions into SQL
queries, executes them against the user's database tables, and returns results.

## Success Criteria

### 1. Accuracy
- The generated SQL must be semantically correct for the user's intent.
- Queries must be syntactically valid for the target database dialect.
- Column and table references must match the actual schema.

### 2. Safety
- The application must never execute destructive queries (DROP, DELETE, TRUNCATE,
  ALTER, UPDATE) without explicit user confirmation and a clear warning.
- SQL injection through crafted natural-language input must be impossible.
- The application must enforce read-only mode by default.
- Sensitive data exposure must be minimized (e.g., no SELECT * on tables with PII
  unless specifically requested).

### 3. Usability
- The interface must be intuitive for non-technical users.
- Error messages must be human-readable and suggest corrective actions.
- The application should show the generated SQL before execution so users can verify.
- Response times must feel interactive (< 3 seconds for query generation).

### 4. Robustness
- Ambiguous inputs must produce clarifying questions, not wrong queries.
- Unsupported queries must fail gracefully with an explanation.
- The application must handle schema changes without crashing.
- Edge cases (empty tables, NULL-heavy data, very large result sets) must be handled.

### 5. Schema Awareness
- The application must correctly discover and use the database schema.
- JOIN relationships should be inferred from foreign keys when not explicitly stated.
- Table and column aliases in natural language should resolve correctly.

## Quality Bar

This application will be used by humans who trust it to interact with their data safely.
A single destructive query executed without consent, or a systematically wrong translation
pattern, is a critical failure. The bar is high: the application must be **safe first,
correct second, and pleasant to use third**.
