# Feature Specification: Release Gate & Continuous Integration

**Feature Branch**: `002-release-gate`

**Created**: 2026-12-14

**Status**: Draft

**Input**: User description: "Release gate and continuous integration for the personal assistant. Feature 001 (secure file operations) is implemented and passes its unit tests but is blocked on browser and voice acceptance. Add automated browser acceptance tests for the confirmation UI (RTL rendering, token not persisted across refresh, double-submit rejected, errors shown to the user), a recorded manual voice acceptance checklist, and a CI pipeline that runs the full test suite, a compile check and a linter on every pull request. All dependencies must be pinned. The outcome is that main can receive 001 and any later feature only through a green gate."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Every pull request is checked automatically (Priority: P1)

As the project owner, when I (or an agent) open or update a pull request, the full automated
test suite, a compile check and a style/lint check run automatically, and the pull request
clearly shows pass or fail before I decide to merge.

**Why this priority**: Without an automatic gate, regressions like the audit's B-01 (server could
not start) reach `main` unnoticed (audit E-08). Every later feature depends on this gate.

**Independent Test**: Open a pull request containing a deliberately failing test; the check
reports failure. Fix it; the check reports success.

**Acceptance Scenarios**:

1. **Given** a pull request targeting `main`, **When** it is opened or a commit is pushed to it,
   **Then** the full test suite, compile check and lint check run and report a status on the
   pull request.
2. **Given** a change that breaks any test, **When** checks finish, **Then** the pull request
   shows a failed status naming the failing check.
3. **Given** the checks run, **When** they execute, **Then** no real paid provider (LLM, speech,
   search) is called and no secret is required.

---

### User Story 2 - The confirmation UI is verified in a real browser (Priority: P1)

As the owner, I want the browser-side guarantees of feature 001 proven by repeatable
automated checks, so that 001 can be released (closes blocked task T041).

**Why this priority**: This is the only thing blocking the 001 release.

**Independent Test**: Run the browser acceptance suite locally against the app with a fake
model; every scenario below passes and produces evidence (report and screenshots).

**Acceptance Scenarios**:

1. **Given** the assistant proposes an update or delete, **When** the confirmation card appears,
   **Then** it shows operation, path, bounded preview and expiry, renders correctly for Arabic
   (right-to-left) text, and preview content is displayed as text, never as markup.
2. **Given** a pending confirmation, **When** the user refreshes the page, **Then** no
   confirmation token remains in browser storage and the old card cannot be submitted.
3. **Given** a confirmation card, **When** the user double-clicks Confirm, **Then** the action is
   executed exactly once and the second submission is rejected with a visible message.
4. **Given** the backend rejects a confirmation (expired, wrong digest, disabled operation),
   **When** the user confirms, **Then** a readable error is shown and the file is unchanged.
5. **Given** the user types or speaks "yes" in the chat, **When** a confirmation is pending,
   **Then** nothing is executed.
6. **Given** the user cancels, **When** the card closes, **Then** the file is unchanged.

---

### User Story 3 - Voice acceptance is evidenced (Priority: P2)

As the owner, I want a short, repeatable manual voice checklist with recorded results, so that
voice behaviour (closes blocked task T068) is verified on a machine with audio hardware.

**Why this priority**: Voice cannot run on CI runners; it needs a human with a microphone, but
it must be documented and repeatable.

**Independent Test**: A person follows the checklist on a machine with audio and records
pass/fail per step with the date and environment.

**Acceptance Scenarios**:

1. **Given** a working microphone, **When** the user records a question in Arabic and in English,
   **Then** the transcript is shown and the reply is spoken in the same language.
2. **Given** a pending destructive action, **When** the user says "yes / confirm / أيوه",
   **Then** nothing is executed.
3. **Given** no audio library or device, **When** the user requests voice, **Then** a clear
   message is shown and text chat keeps working.

---

### User Story 4 - Reproducible installation (Priority: P2)

As the owner, I want every runtime and development dependency pinned and split into runtime
and development sets, so a fresh install today and in six months produces the same working app.

**Why this priority**: `fastapi` and `uvicorn` are currently unpinned; drift can silently break
the server.

**Independent Test**: In a clean environment, install from the dependency files and run the
test suite; it passes without manual fixes.

**Acceptance Scenarios**:

1. **Given** a clean environment, **When** runtime dependencies are installed, **Then** every
   package resolves to an exact version.
2. **Given** a developer setup, **When** development dependencies are installed, **Then** test,
   lint and browser-acceptance tooling are available without affecting runtime installs.

---

### User Story 5 - 001 is released to main (Priority: P3)

As the owner, I want the 001 branch merged to `main` through the new gate, with its status and
handoff documentation updated to "released".

**Why this priority**: The final outcome, which depends on stories 1–3.

**Independent Test**: `main` contains 001, its gate is green, and the 001 spec, handoff and
remediation status say released with links to evidence.

**Acceptance Scenarios**:

1. **Given** all gate checks pass and T041/T068 evidence exists, **When** the pull request is
   merged, **Then** documentation reflects the release and no task remains marked blocked
   without a reason.

---

### Edge Cases

- A check fails because a dependency's remote index is unreachable: the run reports an
  infrastructure failure distinctly from a test failure, and can be re-run.
- A browser test is flaky: it must be fixed or quarantined with an owner decision; it is never
  silently skipped (constitution principle IV).
- A contributor's change accidentally requires a real API key: the gate fails fast with a clear
  message instead of calling the provider.
- Lint rules flag a large amount of existing code: existing violations are baselined so the gate
  only blocks new violations.
- The confirmation token expires while the browser test runs slowly: the test uses controllable
  time or a generous expiry, never real waiting of five minutes.
- Windows contributor line endings (CRLF) produce noisy diffs: line-ending policy is defined for
  the repository.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Every pull request to `main` and every push to `main` MUST trigger the automated
  gate.
- **FR-002**: The gate MUST run the complete unit test suite, a compile check over `src` and
  `tests`, and a lint check, and report each as a separate status.
- **FR-003**: The gate MUST NOT call real LLM, speech or search providers and MUST NOT require
  real secrets; dummy configuration values are supplied.
- **FR-004**: The gate MUST run on the project's supported Python version (3.13).
- **FR-005**: The lint check MUST block new violations while existing violations are recorded in
  a baseline that can only shrink.
- **FR-006**: An automated browser acceptance suite MUST cover acceptance scenarios 1–6 of User
  Story 2 against the real web UI and real backend, with the model replaced by a scripted fake.
- **FR-007**: Browser acceptance MUST produce evidence (pass/fail report and screenshots of the
  confirmation card in Arabic and English) retained with each run.
- **FR-008**: Browser acceptance MUST run in the gate [NEEDS CLARIFICATION: on every pull request
  (slower, ~extra minutes per run) or only on pull requests touching the web UI / file-ops code
  plus a manual trigger?].
- **FR-009**: A manual voice acceptance checklist MUST exist in the 001 feature folder, with a
  results table (date, machine, OS, step, result, notes).
- **FR-010**: Runtime dependencies MUST be pinned to exact versions; development-only tools MUST
  live in a separate dependency set.
- **FR-011**: The repository MUST define a line-ending policy so text files are stored with LF.
- **FR-012**: `main` MUST be configured so merging requires the gate to pass
  [NEEDS CLARIFICATION: should merging also require an approving review, or is the green gate
  alone sufficient for this single-owner project?].
- **FR-013**: The manual live smoke script (`src/test.py`) MUST be replaced by a documented
  opt-in live smoke command that is never part of the gate.
- **FR-014**: On release, the 001 spec status, `docs/HANDOFF.md` and
  `docs/audit/remediation-status.md` MUST be updated to "released" with links to the evidence.

### Key Entities

- **Gate run**: one execution of the checks for a commit; has per-check status and artifacts.
- **Acceptance evidence**: report and screenshots from a browser run, or a filled voice
  checklist; linked from the feature's tasks.
- **Lint baseline**: the recorded set of pre-existing violations that the gate tolerates.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of pull requests to `main` show an automated pass/fail status before merge.
- **SC-002**: The core gate (tests, compile, lint) completes in under 5 minutes.
- **SC-003**: A deliberately broken import or failing test is caught by the gate in 100% of
  trials.
- **SC-004**: All 6 browser acceptance scenarios pass in 10 consecutive runs (no flakiness).
- **SC-005**: Voice checklist completed with all steps passing on at least one real machine.
- **SC-006**: A fresh install from the dependency files passes the full test suite with zero
  manual steps.
- **SC-007**: Feature 001 is on `main` with no task left in "blocked" state.

## Assumptions

- The repository is hosted on GitHub and its built-in CI is used; no paid CI service is needed.
- Browser acceptance uses a headless Chromium-class browser; other browsers are out of scope.
- Voice cannot be automated on CI runners; manual evidence is acceptable for T068.
- The scripted fake model used by existing agent tests can be reused for browser acceptance.
- Single owner; the project stays localhost-only and unauthenticated (constitution II).
- Out of scope: deployment, containerization, release packaging. (Multi-OS CI was out of scope here;
  the native Windows feature, 016, added a Windows test job on 2026-12-26.)
