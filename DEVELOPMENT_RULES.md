# DEVELOPMENT RULES — AI HARVEST

These rules are mandatory for every contributor and coding agent working on AI HARVEST.

---

## 1. Phase-Gated Discipline
1. Never implement multiple unrelated engines in one uncontrolled pass.
2. Complete one milestone at a time: **Design → Implement → Integrate → Test → Verify → Document → Update `FEATURE_STATUS.md` → Commit**.
3. Do not change established architecture or add heavy frameworks without recording an ADR and updating `ARCHITECTURE.md`.

## 2. Truthfulness & No False Completion
- Valid feature statuses: `PLANNED`, `IN_PROGRESS`, `IMPLEMENTED`, `TESTED`, `VERIFIED`, `BLOCKED`.
- A directory, stub, UI button, mock provider, or unexecuted command is **never** a completed feature.
- Only real executed evidence (exit code `0`, HTTP `200`, DB row check, live inference response, screenshot/DOM check) earns `VERIFIED`.
- Clearly document skipped tests, missing credentials, and hardware limitations.

## 3. Model Independence & Security
- Never hardcode a single provider/model in core engines or agents.
- Every outbound AI call routes through `ModelRouter` and checks capability + privacy policy compatibility.
- Every tool/file/browser/terminal/desktop call passes through `Security & Permission Engine`.
- Never bypass approvals, sandbox boundaries, or Wayland/OS security controls.
- Never log, return, or embed secrets in frontend code or model prompts.

## 4. Hardware Respect (6.2 GiB RAM, 2-Core CPU)
- Never install PyTorch/heavy local ML libraries into the default backend `.venv`.
- Keep local models and Playwright browsers lazily loaded with idle TTL unloading and RAM guards.
- Avoid running multiple heavyweight build/test/browser processes concurrently in `lite` profile.

## 5. Protect Existing Work
- Inspect existing code before modifying it.
- Do not overwrite working modules or introduce duplicate implementations.
- Keep commits small, descriptive, and reversible on Git branches (`main` stays stable; feature work on `feat/...` branches).

## 6. Code & Contract Standards
- Python: `3.12` (via `uv`), full type hints, Pydantic v2 schemas, `ruff` clean, async I/O.
- TypeScript: strict mode enabled, Next.js App Router, Zod validation at API boundary.
- Internal engine communication must use the typed contracts defined in `docs/architecture/ENGINE_PROTOCOLS.md`.
- Maintain `CHANGELOG.md` and `FEATURE_STATUS.md` on every milestone.
