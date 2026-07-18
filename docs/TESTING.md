# Testing

## Python

Use the workspace-local temp directory to avoid Windows permission issues in `AppData\Local\Temp`:

```powershell
npm run test:py
```

Equivalent direct command:

```powershell
pytest tests -q --basetemp tmp\pytest-all
```

Focused F9/F10 regression:

```powershell
npm run test:py:focused
```

## Frontend

```powershell
npm test -- --run
npm run typecheck
npm run lint
```

In sandboxed environments, Vitest may fail with `spawn EPERM`. Re-run with the approved npm test permission path when that happens.

## Support Bundle

```powershell
python scripts\support_bundle.py --output tmp\support-bundle
python scripts\support_bundle.py --output tmp\support-bundle --zip
```

The bundle includes redacted configs, recent telemetry, baseline/QA docs, and a `manifest.json`. Dataset files are not copied by default; `agent/datasets/` appears only as a manifest with path, size, and line count.

## Sanity

```powershell
npm run sanity
```

This runs typecheck, frontend unit tests, focused Python regressions, and refreshes the offline eval baseline.
