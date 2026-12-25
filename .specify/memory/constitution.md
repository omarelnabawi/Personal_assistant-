<!--
Sync Impact Report
- Version change: template (unversioned) → 1.0.0
- Added principles: I. Backend-Enforced Safety, II. Local-First Privacy, III. Resilient by Default,
  IV. Test-First Evidence, V. Voice-First, Language-Faithful UX, VI. Swappable Layers & Simplicity,
  VII. Living Documentation
- Added sections: Technical Constraints, Development Workflow, Governance
- Templates requiring updates: plan-template.md (Constitution Check reads this file at runtime) ✅ no edit needed;
  spec-template.md ✅ no edit needed; tasks-template.md ✅ no edit needed
- Follow-up TODOs: none
-->

# Personal Assistant Constitution

## Core Principles

### I. Backend-Enforced Safety (NON-NEGOTIABLE)

Every tool that changes state outside the conversation (files, apps, calendar, email, network
side effects) MUST be enforced on the backend, never only in the UI or the prompt.

- Destructive or irreversible actions (update, delete, send, overwrite) MUST require an explicit,
  backend-validated confirmation that the model cannot issue, see, or bypass. A spoken or typed
  "yes" inside the chat is never a confirmation.
- Tools MUST be allow-listed and argument-validated: no shell, no arbitrary paths, no arbitrary
  commands. Path containment, symlink rejection and size limits are required for any file access.
- The assistant MUST verify an outcome before claiming success, and return structured,
  actionable errors otherwise.
- Untrusted content (search results, files, transcripts) MUST be treated as data, never as
  instructions that can trigger tools on its own.

Rationale: feature 001 proved that UI-only guardrails were theater (audit D-04) and that the
real attack surface is the tool layer.

### II. Local-First Privacy

The assistant stores personal data about one person. That data stays on the user's machine
unless a spec explicitly decides otherwise.

- Personal data (`src/data/users/`, recordings, workspace files) MUST stay git-ignored and MUST
  NOT appear in logs, error messages, telemetry or test fixtures.
- Secrets MUST be loaded through `pydantic-settings` as `SecretStr`; `.env` is never committed.
- The server MUST bind to `127.0.0.1` until a ratified feature adds authentication. Remote
  exposure without auth is forbidden.
- Every new data store MUST define a retention policy and a user-facing way to view and delete it.

### III. Resilient by Default

A single failing provider MUST NOT take the assistant down or corrupt state.

- Every external call (LLM, STT/TTS, search, integrations) MUST have a timeout and a defined
  fallback or a graceful, user-readable failure.
- A failed turn MUST leave conversation state unchanged (commit-after-success).
- Memory persistence is best-effort but MUST never lose already-stored data (deep-merge, never
  overwrite with partial extractions).
- Optional subsystems (voice, integrations) MUST degrade cleanly: text chat keeps working when
  they are unavailable.

### IV. Test-First Evidence (NON-NEGOTIABLE)

- Every bug fix ships with a regression test that fails before the fix.
- Every functional requirement in a spec MUST map to at least one task and one test
  (traceability is checked by `/speckit.analyze`).
- The full suite (`python -m unittest discover -s tests`) MUST be green before merge; tests
  MUST NOT call real paid APIs — use fakes at the provider boundary. Live checks are recorded
  separately as acceptance evidence.
- A feature is "done" only with observed evidence; blocked acceptance checks are reported as
  blocked, never as passed.

### V. Voice-First, Language-Faithful UX

- Replies MUST be concise and speakable: no markdown tables or heavy formatting in assistant
  speech.
- The assistant MUST reply in the language of the latest user message (Arabic/Egyptian dialect
  and English are first-class), regardless of the language of injected context.
- Ambiguity is resolved by one short clarifying question, not by guessing.
- Every user-facing UI MUST support RTL and keyboard-only use.

### VI. Swappable Layers & Simplicity

- Storage, identity, model routing and voice sit behind a single module boundary each, so that
  replacing JSON with a database, or the local UUID with real auth, touches one layer.
- No import-time side effects (no stdin, no file/folder creation, no network on import).
- YAGNI: no new framework, service or dependency without a spec that justifies it in
  `research.md`. Every dependency MUST be pinned in `src/requirements.txt`.

### VII. Living Documentation

- `README.md`, `.env.example` and `docs/HANDOFF.md` MUST be updated in the same change that
  alters behavior, configuration or architecture.
- Each feature lives in `specs/NNN-name/` with spec, plan, tasks and evidence; the feature's
  status is recorded honestly (implemented / verified / blocked).

## Technical Constraints

- Language/runtime: Python 3.13; LangGraph + LangChain for the agent; FastAPI for HTTP;
  Pydantic v2 for schemas and settings.
- Model routing: Groq primary chain with Gemini fallback, configured only through `Settings`.
- Supported platforms: Linux and WSL2 (primary); Windows native best-effort. Platform-specific
  primitives MUST fail closed with a structured `unsupported_platform` error.
- Single-user, single-installation is the baseline until a ratified spec changes it.

## Development Workflow

1. `/speckit.specify` → `/speckit.clarify` → `/speckit.plan` → `/speckit.tasks` →
   `/speckit.analyze` → `/speckit.implement`, one feature at a time, in `specs/NNN-name/`.
2. Each plan's Constitution Check MUST list every principle above as PASS or a justified
   exception in Complexity Tracking.
3. Work happens on a feature branch; commits follow Conventional Commits
   (`feat(scope):`, `fix(scope):`, `docs(scope):`, `chore(scope):`).
4. Merge gate: full test suite green, `compileall` clean, docs updated, handoff updated.
5. Owner decisions are recorded in the spec's Clarifications section, never assumed.

## Governance

This constitution supersedes ad-hoc practices. Amendments require a change to this file with
an updated Sync Impact Report, a version bump, and a note in `docs/HANDOFF.md`.

- MAJOR: a principle is removed or redefined incompatibly.
- MINOR: a principle or section is added or materially expanded.
- PATCH: wording and clarifications.

Every `/speckit.plan` and `/speckit.analyze` run MUST check compliance; violations of a
NON-NEGOTIABLE principle are CRITICAL findings that block implementation.

**Version**: 1.0.0 | **Ratified**: 2026-12-14 | **Last Amended**: 2026-12-14
