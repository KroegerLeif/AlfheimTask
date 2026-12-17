# Subagent Usage & Guardrails

## Cost & Context Efficiency First

Subagents carry startup and coordination overhead. **Only spawn a subagent when doing so reduces total context/token usage compared to working directly in the main session** — for example:

- Isolated deep codebase/documentation searches whose intermediate tool output would bloat the main context.
- Independent read-only audits or reviews against `.ai/rules/`.
- Genuinely parallel implementation slices with **strictly disjoint file ownership** against a frozen contract.

**Never spawn subagents** for:
- Small sequential edits or 1–2 file changes.
- Edits to shared root/config files (`AGENTS.md`, `versions.toml`, `.env.example`, `compose.yaml`, `pyproject.toml`, `package.json`, lockfiles, `.gitignore`).
- Alembic migration chain heads or cross-cutting `core/` refactors.

## Scope & Ownership Contract

Before delegating any write-enabled subagent, prepare a brief using `.ai/templates/subagent-brief.md` specifying:

1. **Goal & Non-Goals**
2. **Owned Paths** (exclusive allowlist of paths the subagent may create/edit)
3. **Read-Only Paths** (context references the subagent must not modify)
4. **Verification Commands** the subagent must run before reporting back

### Hard Prohibitions for Subagents

- Never modify files outside `Owned Paths`.
- Never overlap write scopes with the coordinator or another subagent.
- Never run `git push`, switch the primary checkout branch, or commit directly to `main` or `dev`.
- Never leave background servers, watchers, or Docker containers running.

## Worktrees, Locks & Ports Hygiene

- **Serialized dependency updates:** Never run `uv lock`/`uv sync` or `pnpm install` concurrently across subagents in the same worktree; the coordinator owns dependency/lockfile changes sequentially.
- **Worktree isolation:** Parallel write subagents either operate on strictly disjoint paths within the task worktree (with frozen dependencies) or use separate short-lived worktrees branched from the task branch and merged back before teardown.
- **Port & Compose isolation:** Any local service launched for verification uses a unique `COMPOSE_PROJECT_NAME` and non-conflicting local overrides, and is stopped cleanly before the subagent exits.

## Coordinator Verification Gate

Before accepting or committing subagent output, the coordinator MUST:

1. Inspect `git status --ignored` and full `git diff` to verify owned-path compliance, absence of `.idea/` or secrets, English-only backend comments explaining "why", and adherence to `.ai/rules/`.
2. Run the relevant quality checks (`ruff`, `ty`, `unittest`, `pnpm` checks).
3. Ensure commits follow strict Conventional Commits with zero AI attribution.
4. Confirm zero orphaned processes and clean worktree state (`git worktree list`).
