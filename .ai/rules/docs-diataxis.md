# Human Documentation Governance (Diátaxis)

Human-facing documentation under `docs/` will be authored in a later phase and published to **GitHub Pages**.

## Strict Separation

- `docs/` is **exclusively for humans** (operators, household admins, contributors).
- `AGENTS.md` and `.ai/` are **exclusively for AI agents and development workflows**. Do not copy agent prompts/rules into `docs/`.

## Structure & Localization

- Organize content using the four **Diátaxis** quadrants:
  - `tutorials/` — Learning-oriented step-by-step walkthroughs (e.g., first Proxmox deployment).
  - `how-to/` — Goal-oriented guides (e.g., configuring the reverse proxy, connecting Home Assistant, configuring OTLP export).
  - `reference/` — Accurate technical specifications (environment variables, webhook payloads, architecture contracts).
  - `explanation/` — Context, architectural rationale, and trade-offs (FDD, single-ASGI FastAPI+FastMCP, Variant A auth).
- Include clear diagrams (e.g., Mermaid) for network topology (`alfheim_task_net`, reverse proxy, Home Assistant, OTLP push) and request/data flows.
- **Language source of truth:**
  - `docs/en/` is the authoritative source of truth.
  - `docs/de/` is maintained incrementally; never silently leave stale German translations without marking sync status or updating alongside major `en/` changes.
- Reference `versions.toml`, `.env.example`, and `CHANGELOG.md` rather than duplicating version numbers or release notes manually.

## Publishing Target

- Automated build and deployment to **GitHub Pages** via GitHub Actions once the `docs/` site generator is introduced.
