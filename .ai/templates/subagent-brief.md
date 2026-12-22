# Subagent Task Brief

- **Role:** `<concise role name>`
- **Task:** `<1-2 sentence objective>`
- **Worktree / Working Directory:** `<exact path>`

## Scope

- **Owned Paths (exclusive write access):**
  - `<path/one>`
  - `<path/two>`
- **Read-Only Paths (do not modify):**
  - `<path/for/reference>`
- **Non-Goals:**
  - `<explicitly out-of-scope items>`

## Constraints

- Follow `.ai/rules/` (FDD boundaries, English backend code & "why"-only comments, zero AI attribution).
- Do not modify files outside `Owned Paths`.
- Do not run concurrent lockfile updates, `git push`, or commits directly to `main`/`dev`.
- Stop any ephemeral processes/containers started during verification.

## Verification & Return Format

- Run: `<exact check/test commands>`
- Return: concise list of changed files, verification output summary, and any open issues or blockers.
