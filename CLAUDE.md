# Närmast Vinner – content

The topics and questions for the Närmast Vinner party game (`tubalainen/narmast-vinner`):
each question is a place with a photo from Wikimedia Commons, and players guess where it is.
The game, the Docker version and the TV app (APK), fetch this content.

Kind: **data/content repo**. No app code. Public repository.

## Layout

| Path | What |
|---|---|
| `content.json` | Topics and places. Format: `schema/content.schema.json` |
| `images/` | One photo per place, max 1920×1080, with its licence and author in `content.json` |
| `scripts/check.mjs` | Content rules (pure functions) |
| `scripts/validate.mjs` | Runs the rules on `content.json` and the image files |
| `test/` | Unit tests for the rules |

## Commands

| Purpose | Command |
|---|---|
| Install dependencies | none (Node 22, no packages) |
| Test | `npm test` |
| Validate content | `npm run validate` |
| E2E | none: data only, the game repo tests the game |

Run both before every push.

## Rules

- **Versions**: `schemaVersion` changes only for breaking format changes, and then the
  game must be updated to accept it first. `contentVersion` is the date of the change
  (`YYYY.MM.DD`, `.2` for a second change that day). Bump it in every PR that changes content.
- **Licences**: only CC0, public domain, CC BY and CC BY-SA photos, always with author,
  licence and the Commons page. No NC/ND, no logos, no photos that show the answer
  (a sign with the name).
- **Language**: Swedish for titles and topic names, the other game languages in `names`
  (see CONTRIBUTING.md); English for code,
  docs, commits, issues and PRs. Reply to the user in the language they write in.
- **Workflow**: GitHub issues are the backlog, every change is a PR to `main`, squash
  merge, Conventional Commit titles. See `.claude/rules/workflow.md` and
  `.claude/rules/testing.md`. Claude merges only when the user says so in chat.
- CI runs on GitHub-hosted runners only (public repo: never a self-hosted runner).
- How to add a topic or a question: `CONTRIBUTING.md`.
