# Next Tauri Debug

## When to use

Use for ToneClaw frontend, Next.js, Tauri sidecar, chat streaming, and desktop integration issues.

## Expected inputs

- Component, hook, or sidecar wrapper involved.
- Error message or failing UI behavior.
- Related tests or reproduction steps.

## Allowed tools

- `file_read`
- `git_diff`
- `run_tests`
- `apply_patch` with approval
- `shell` with approval for `npm test`, `npm run typecheck`, and build checks

## Output format

1. Root cause.
2. Minimal patch.
3. Validation commands.
4. Compatibility notes.

## Guidance

- Read local Next docs before changing Next.js code.
- Preserve static export and Tauri sidecar boundaries.
- Do not introduce API routes or server runtime.
- Keep UI controls compact and accessible.
