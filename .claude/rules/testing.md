# Testing rules

This is a data repository: no app, no server, no UI.

| Kind | What it checks |
|---|---|
| Unit | `scripts/check.mjs` rules, one per test, on small sample content (`test/`) |
| Validation | `npm run validate` checks the real `content.json` and that every image file exists |
| E2E | none: data only. The game's own E2E tests run in `tubalainen/narmast-vinner`. |

- **The full suite runs on every PR** (`npm test` and `npm run validate` in CI). A red PR is not merged.
- **Every fix gets a test** that fails before the fix.
- **A new content rule gets a test** that shows the rule reporting a bad file.
- **Never delete or skip a failing test** to get CI green.
