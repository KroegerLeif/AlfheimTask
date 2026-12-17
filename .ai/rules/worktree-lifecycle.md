# Git Worktree Lifecycle

Every code, config, or documentation task MUST execute inside a dedicated Git worktree so the primary checkout remains clean and branch switches never disturb IDE state.

## Path Convention

- Store all worktrees in the sibling directory outside the repository root:
  `../AlfheimTask-wt/<branch-slug>`
- Never create worktrees inside the repository folder (prevents IntelliJ indexing noise, Docker context leakage, and accidental staging).

## Standard Lifecycle

1. **Create worktree from `dev`:**
   ```sh
   git worktree add -b <type>/<slug> ../AlfheimTask-wt/<slug> dev
   ```
2. **Isolate runtime state inside the worktree:**
   - Use a worktree-specific `COMPOSE_PROJECT_NAME` (e.g., `alfheim_task_<slug>`) and non-conflicting local overrides if running local services.
   - Stop any temporary processes or containers started inside the worktree before finishing.
3. **Commit and rebase onto `dev`:**
   - Verify `git status --ignored` and run all applicable checks inside the worktree.
   - Commit using strict Conventional Commits with zero AI attribution.
   - Rebase onto `dev`: `git rebase dev`.
4. **Integrate into `dev`:**
   - From the primary checkout (on `dev`), integrate the rebased branch (`git merge --ff-only <type>/<slug>`).

## Mandatory Teardown (End of Every Task)

Worktree cleanup is **mandatory** before reporting a task complete or handing off:

```sh
git worktree remove ../AlfheimTask-wt/<slug>
git branch -d <type>/<slug>
git worktree prune
```

### Required Teardown Verification

Confirm both commands succeed and report a clean state:

- `git worktree list` — lists **only** the primary repository checkout (no lingering task worktrees).
- `git status` — working tree clean on the primary checkout, with `.idea/` ignored and no untracked artifacts.
