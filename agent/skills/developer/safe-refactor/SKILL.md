# Safe Refactor

## When to use

Use for bounded code refactors, bug fixes, cleanup, and behavior-preserving implementation work.

## Expected inputs

- User goal or failing behavior.
- Relevant file paths or module names.
- Existing tests, if known.

## Allowed tools

- `file_read`
- `git_diff`
- `run_tests`
- `apply_patch` with approval
- `shell` with approval for test/build commands only

## Output format

1. Brief implementation summary.
2. Files changed.
3. Tests run.
4. Residual risks.

## Guidance

- Preserve public contracts unless the user explicitly asks for a breaking change.
- Keep edits narrowly scoped.
- Prefer existing local patterns over new abstractions.
- Add focused tests when behavior changes.
