# CHANGELOG

All notable changes to AI HARVEST are documented in this file.

## [0.1.0-phase0] - 2026-12-21

### Added
- Completed read-only Ubuntu hardware, software, tool, desktop, and network inspection (`HARDWARE_ASSESSMENT.md`, `DEPENDENCY_REPORT.md`).
- Designed modular 17-engine architecture with dual runtime profiles (`lite` and `full`) and non-negotiable model independence (`ARCHITECTURE.md`, `SYSTEM_DESIGN.md`).
- Created full engineering specification suite: `README.md`, `API_SPECIFICATION.md`, `SECURITY_DESIGN.md`, `TESTING_STRATEGY.md`, `DEVELOPMENT_ROADMAP.md`, `DEVELOPMENT_RULES.md`, `FEATURE_STATUS.md`.
- Created internal engine communication protocol specification (`docs/architecture/ENGINE_PROTOCOLS.md`).
- Created initial PostgreSQL + pgvector relational schema blueprint (`database/schemas/001_initial_schema.sql`).
- Created repository directory layout matching Part 20 specification, plus `.env.example`, `.gitignore`, and `docker-compose.yml` (`full`-profile template).

### Notes
- Zero application runtime code implemented yet (strictly following Phase 0 stop-for-approval protocol).
- No system packages installed or modified; no existing files in `scratch/` altered.
