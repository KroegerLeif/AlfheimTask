# Google Stitch Visual Design Workflow (Future UI Phase)

Google Stitch MCP will be configured once UI implementation begins. Until then, keep UI planning aligned with these guardrails:

## Target Surfaces

- **Wall Tablet:** Always-on household overview, glanceable hierarchy, large touch targets, low visual clutter.
- **Mobile:** Quick chore check-offs, creation/editing, thumb-friendly navigation.

## Design-to-Code Rules

1. **Design in Stitch, implement in FDD:** Translate Stitch outputs into reusable tokens/primitives under `frontend/src/shared/` and feature-specific views under `frontend/src/features/<feature>/`.
2. **Preserve i18n separation:** Replace hardcoded Stitch copy with `next-intl` UI keys (`de` and `en`); never localize user-created chore content.
3. **Preserve proxy-safe routing & contracts:** Wire actions and links through configurable base URL / `basePath` helpers and generated backend API types (`frontend/src/shared/api/generated/`).
4. **Keep bundles clean:** Do not commit raw Stitch scratch exports, unoptimized mockups, or unused prototype assets into runtime frontend bundles.
