# Git Workflow & Release Governance

## Branch Model

- `main`: Release-ready branch. **Only `dev` may merge into `main`**, via a **squash commit** after green GitHub Actions CI.
- `dev`: Integration branch. All feature, fix, refactor, chore, and docs branches fork from `dev`.
- Task branches: Use descriptive prefixed names (`feat/<slug>`, `fix/<slug>`, `chore/<slug>`, `refactor/<slug>`, `docs/<slug>`).
- Before merging a task branch into `dev`, **rebase onto the latest `dev`** so integration history stays linear and clean.

## Commit Standard

- Follow **Conventional Commits** (`<type>(<optional-scope>): <imperative summary>`).
  - Allowed types: `feat`, `fix`, `docs`, `refactor`, `test`, `chore`, `build`, `ci`, `perf`, `style`.
- **Zero AI attribution:** Never include AI/LLM/agent names, tool identifiers, or `Co-authored-by:` / `Generated-by:` trailers referencing any AI assistant in commit messages, PR descriptions, code, or changelogs.
- Keep commits atomic and scoped to a single logical change.

## Changelog & Releases

- `CHANGELOG.md` uses [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) format with `CHANGELOG.md merge=union` configured in `.gitattributes`.
- Update `## [Unreleased]` for user-visible or operationally relevant changes.
- `CHANGELOG.md` is the **single source of truth for GitHub Release notes** when `dev` squash-merges into `main` and container images are built and published.

### Post-Release Sync (`main` -> `dev`)

Because `dev` merges into `main` via a **squash commit**, `main` receives a new commit SHA outside `dev`'s history. Immediately after each release squash-merge into `main`:

1. Fetch remotes and update `dev`:
   ```sh
   git fetch origin
   git switch dev
   git pull --ff-only origin dev
   ```
2. Merge `origin/main` back into `dev` with a regular merge commit (never force-push `dev`, and never squash `main` back into `dev`):
   ```sh
   git merge --no-ff origin/main -m "chore(release): sync main into dev after vX.Y.Z"
   ```
3. Inspect `CHANGELOG.md` to confirm `merge=union` introduced no duplicate lines, then push `origin/dev`.

This keeps `dev` 0 commits behind `main`, preserves granular development history on `dev`, and prevents duplicate commits or conflicts on the next `dev -> main` release PR.

## Forbidden Files & Secret Hygiene

- Never commit or push IDE metadata (`.idea/`, `*.iml`, `.vscode/`), OS files (`.DS_Store`), real `.env` files, certificates, keys, or secrets.
- Always run `git status --ignored` before committing to verify `.gitignore` blocks local IDE files and secrets.
- Keep `.gitignore` and `.dockerignore` updated whenever new tooling introduces caches, build outputs, or local secrets.

## Continuous Integration

- CI runs on **GitHub Actions**.
- Required checks once application code exists: backend (`ruff check`, `ruff format --check`, `ty check`, `python -m unittest`), frontend (`pnpm` lint, typecheck, build), OpenAPI contract sync verification, and version baseline consistency against `versions.toml`.
