# SECURITY DESIGN — AI HARVEST

**Status:** Draft for Phase 0 Review & Approval  
**Core Rule:** Security and permissions are enforced **outside** AI models. No model—cloud, local, fine-tuned, or abliterated/uncensored—can ever bypass the Security & Permission Engine.

---

## 1. Threat Model

| Threat | Vector | Mitigation |
| --- | --- | --- |
| **Prompt Injection** | Malicious text inside webpages, PDFs, emails, repo files, or tool outputs | Strict data/instruction separation; untrusted tool content wrapped in structured delimiters; tool calls always re-validated against policy engine regardless of LLM output |
| **Secret Exfiltration** | API keys leaked in logs, frontend bundles, browser output, or model prompts | Fernet/AES-GCM encrypted vault; write-only secret fields in API; automated redaction filter in logger/WS/prompt builder; never send secrets to `NEXT_PUBLIC_*` |
| **Destructive Terminal Commands** | `rm -rf`, `sudo`, disk writes, credential reads (`~/.ssh`, `.env`), fork bombs | Static command classifier + workspace cwd jail + explicit human approval gate for risky/privileged classes + audit trail |
| **Cross-Workspace Leakage** | Multi-tenant queries, memory retrieval, file paths, or cached artifacts | Mandatory `workspace_id` context on every repository method, vector search, file resolver (`realpath` prefix check), and WebSocket subscription |
| **Browser Exploitation / SSRF** | Webpage navigating to `file://`, `127.0.0.1`/internal admin ports, or stealing local files | Isolated ephemeral Playwright contexts; block `file://` and localhost/metadata IPs by default (explicit allowlist for testing local dev servers); separate download sandbox |
| **Model Capability / Privacy Breach** | Sensitive workspace data routed to external cloud provider | Privacy-tier policy enforcement inside Model Router **before** any outbound HTTP call; `local_only` mode hard-blocks external provider egress |
| **Supply Chain / Unverified Code** | Compromised packages or unreviewed edits | Locked deps (`uv.lock`, `package-lock.json`), git checkpoints, review + test verification |

---

## 2. Authentication & Credential Storage

- **Password Hashing:** `argon2id` (`argon2-cffi`).
- **Sessions / Tokens:** Short-lived JWT access tokens (or opaque HttpOnly server-side sessions) with revocation support.
- **Credential Vault:** Provider API keys and integration tokens are encrypted at rest with a master key loaded from environment (`AI_HARVEST_MASTER_KEY`, never committed to Git). Keys are decrypted in-memory **only** inside the specific adapter invocation and never returned to the frontend (UI sees masked hint only, e.g., `sk-...9f2a`).
- **Uncensored / Custom Models:** Model behavior profile is completely decoupled from `tool_permissions`, `execution_permissions`, and `data_privacy`.

---

## 3. Autonomy Modes & Approval Matrix

Users configure per-workspace execution modes:

- `read_only`: Inspection, research, Q&A only; zero file writes or shell mutations.
- `approval_required` **(Default)**: Safe reads execute automatically; writes, installs, git mutations, external sends, and shell commands require approval.
- `developer`: Workspace-scoped edits, tests, and safe dev commands allowed; destructive/privileged/external actions still require approval.
- `local_only`: Hard-blocks all cloud AI egress; local models & local execution only.
- `cloud_enabled`: Enables authorized cloud providers subject to workspace privacy rules.
- `auto` / `autonomous`: Multi-step autonomy within pre-approved workspace scope **except** the non-overridable gate list below.

### Always Require Explicit Approval (Non-Overridable by Default)
1. Destructive filesystem operations (recursive deletes, overwriting non-project files).
2. Privileged system operations (`sudo`, `systemctl`, package manager system installs, firewall/user edits).
3. Security/permission configuration changes (policies, API keys, vault, auth roles).
4. Accessing sensitive credential stores (`~/.ssh`, `~/.aws`, `~/.gnupg`, system keyrings, `.env` outside project scope).
5. Financial transactions or billing changes.
6. External communications (sending emails, posting PRs/messages) without explicit prior grant.
7. Irreversible actions (dropping databases, force-pushing protected branches, deleting workspaces).

---

## 4. Audit Logging

Every security-relevant event produces an append-only audit record:
- `event_id`, `timestamp`, `organization_id`, `workspace_id`, `actor_type` (`user` | `agent` | `system`), `actor_id`, `action`, `resource`, `decision` (`allow` | `deny` | `approval_requested` | `approved` | `denied`), `risk_level`, `redacted_params`, `result_status`.

Users can inspect audit logs, cancel active tasks, and revoke permissions/sessions immediately.

---

## 5. Desktop & Browser Isolation

- **Browser:** Fresh context per task/profile, restricted download dir under workspace artifacts, CSP/origin logging, untrusted content tagging.
- **Desktop (Wayland/GNOME):** Operates only through user-authorized portals (`xdg-desktop-portal`) and approved tools. Permission denials are surfaced explicitly, never bypassed.
- **No Sandbox Bypass:** AI HARVEST must never weaken host OS security policies to force automation to work.
