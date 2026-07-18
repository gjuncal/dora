# Release Audit

## When to use

Use when the user request matches this recurring capability gap: Workflow recorrente especializado para auditar releases antes de publicar

## Expected inputs

- User goal or recurring workflow description.
- Relevant files, constraints, examples, or acceptance criteria.

## Allowed tools

- `file_read`
- `git_diff`
- `run_tests` with approval when needed
- `apply_patch` with approval

## Output format

1. Scope understood.
2. Proposed steps.
3. Files or artifacts changed.
4. Validation performed.
5. Residual risks.

## Origin

- Role: `developer`
- Evidence: Teste manual da F9-06
- Status: draft, requires human approval before activation.
