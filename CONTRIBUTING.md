# Contributing to AI HARVEST

Thank you for your interest in contributing to **AI HARVEST**!

## Engineering Principles
1. **Model Independence:** Never couple core engines or agents to a single AI provider.
2. **Real Execution Only:** Never merge mock provider responses, fake progress indicators, or unverified completion claims.
3. **Security First:** Never bypass `PolicyEngine`, workspace path isolation, SSRF guards, or secret redaction. Never commit `.env`, API keys, databases, or logs.
4. **Hardware Respect:** Keep the `lite` profile lightweight (no heavy local ML libraries like PyTorch inside the default `.venv`).

## Development Workflow
```bash
git clone https://github.com/raxcodder07/ai-harvest.git
cd ai-harvest
cp .env.example .env  # set strong random secrets
uv sync --extra dev
uv run alembic upgrade head
uv run ruff check backend tests
uv run pytest -v
```

Frontend:
```bash
cd apps/frontend
npm install
npm run typecheck
npm run build
```

## Pull Requests
- Branch from `main` using `feat/...`, `fix/...`, or `docs/...`.
- Include automated tests for new behavior and update `FEATURE_STATUS.md` and `CHANGELOG.md` honestly.
- Record real test execution output in your PR description.

## License
By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
