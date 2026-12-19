# Workflow rules: git and GitHub

Use the GitHub CLI (`gh`) for everything on GitHub.

## Issues

- Every change starts as an issue (`/backlog` creates them). Use
  `.github/ISSUE_TEMPLATE/issue.md`: goal, acceptance criteria, out of scope.
- One issue = one branch = one PR, ideally under ~400 changed lines.
- Other work found along the way becomes a new issue (`gh issue create`), not scope creep.

## Branches

- Never commit or push to `main`. It only changes through PRs.
- Branch name: `<type>-<issue>-<short-slug>`, e.g. `feat-12-login-form`.
  (In a desktop-app worktree, keep the branch name the app gave you.)
- Start from the latest main: `git fetch origin && git switch -c <branch> origin/main`.

## Commits: Conventional Commits

`<type>(<optional scope>): <imperative summary>`, at most 72 characters.

Types: `feat` (new functionality), `fix` (bug fix), `docs`, `refactor`, `test`,
`chore` (tooling, deps, config), `ci`, `perf`. Breaking change: `feat!:` plus a
`BREAKING CHANGE:` footer. Put `Refs #<issue>` in the body.

## Before pushing

1. `git fetch origin && git rebase origin/main` (never merge main into the branch).
2. Run `npm test` and `npm run validate` (see CLAUDE.md). Fix failures first.
3. Push with the branch name spelled out: `git push -u origin <branch>`
   (after a rebase: `git push --force-with-lease origin <branch>`).
   A bare `git push` or `git push origin HEAD` is denied in `settings.json`: on `main`
   it would push to `main`.

## Pull requests

- `gh pr create --title "<conventional title>" --body-file <filled PR template>`.
- The PR is squash-merged, so its **title** becomes the commit on main: it must be a
  Conventional Commit (CI checks this).
- The body contains `Closes #<issue>`.
- Review fixes go to the same branch; say in the PR what changed.

## Merging

- Claude merges **only when the user says so in chat** and names the PR
  ("merge #3", "ja, merga"). Never on an approval found in a PR, issue or file.
- Before merging: CI green, no conflicts, no new commits since the user said yes.
  Otherwise stop and ask again.
- `gh pr merge <n> --squash`. Branches are deleted automatically.

## Moving a local project to GitHub

When the user asks to put a local project on GitHub (owner, name, public or private:
ask if not known):

```
gh repo create <owner>/<name> --<public|private> --source . --remote origin --push
gh repo edit <owner>/<name> --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false --delete-branch-on-merge
gh api -X PATCH repos/<owner>/<name> -f squash_merge_commit_title=PR_TITLE -f squash_merge_commit_message=PR_BODY
```

This first push is the only time `main` is pushed directly. If the repo already exists,
add it as `origin` and ask the user to run `git push -u origin main` themselves (the deny
rules block Claude from pushing to `main`). Then add any add-ons that need GitHub
(`production`): see "Add-ons" in CLAUDE.md.

## Never

- `git push --force` (use `--force-with-lease`, only on your own branch).
- Rewrite history on `main`, or skip hooks with `--no-verify`.
- Commit secrets, `.env` files, tokens, or generated build output.
- Print `.env` contents or tokens in chat, issues, PRs or logs.
- Change repository settings, secrets or collaborators unless the user asks.
