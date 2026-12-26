# Development Roadmap (Spec Kit)

**Created:** 2026-12-14 · **Baseline:** branch `fix/phase-0` with feature `001-secure-file-operations`
implemented (163/163 tests) but not released · **Governed by:** `.specify/memory/constitution.md` v1.0.0

This roadmap breaks the project's next steps into Spec Kit features. Each feature runs the
full cycle on its own branch:

```
/speckit.specify  →  /speckit.clarify  →  /speckit.plan  →  /speckit.tasks  →  /speckit.analyze  →  /speckit.implement
```

The text in each "Specify prompt" block is ready to paste after `/speckit.specify`.

---

## Where the project stands

| Area | State | Source |
|---|---|---|
| Phase 0–2 audit bugs (B-01…B-13) | ✅ Fixed with tests | `docs/audit/remediation-status.md` |
| 001 Secure file operations | ✅ Implemented, ⛔ release blocked by browser/voice acceptance (T041/T068) | `docs/HANDOFF.md` §9 |
| Worktree | ⚠️ Uncommitted changes in `README.md`, `src/app.py`, `src/core.py`, `src/prompt/system_prompt.py` | `git status` |
| CI / lint | ❌ None (audit E-08) | — |
| Multi-session | ❌ One global conversation for all clients (D-01) | — |
| Persistence | ❌ Crash loses the conversation (D-14) | — |
| Voice | ⚠️ Two inconsistent stacks: CLI uses Groq, web uses browser Web Speech (D-06) | — |
| Recording retention | ❌ Unbounded growth (E-05) | — |
| Auth | ❌ None; localhost only (E-01) | — |
| Constitution | ✅ Ratified 1.0.0 (this change) | `.specify/memory/constitution.md` |

---

## Milestones

```
M0  Stabilize & ship      →  002
M1  Solid foundation      →  003, 004
M2  Better assistant      →  005, 006
M3  Real-world assistant  →  007, 008
M4  Beyond localhost      →  009 (only if needed)
```

| # | Feature | Milestone | Depends on | Size | Closes audit items |
|---|---|---|---|---|---|
| 002 | Release gate & CI | M0 | — | S | E-08, T041/T068, unpinned deps |
| 003 | Sessions & persistent conversations | M1 | 002 | M | D-01, D-14, C-09 |
| 004 | Unified voice pipeline | M1 | 002 | L | D-06, D-07, D-09, E-05, H-07, H-09 |
| 005 | Memory v2: transparent & user-controlled | M2 | 003 | M | E-03, D-02/D-03, H-11 |
| 006 | Generic action confirmation framework | M2 | 002 | M | Prerequisite for 007/008 |
| 007 | Calendar & reminders | M3 | 006 | L | — |
| 008 | Email assistant (read, draft, send with confirmation) | M3 | 006, 007 | L | — |
| 009 | Authentication & remote access | M4 | 003, 006 | L | E-01, D-05 |

Proposed separate track: 010–015, hands + voice 3D studio. See [STUDIO_ROADMAP.md](STUDIO_ROADMAP.md).

Proposed separate track: 016–021, Windows app with PC metrics and control, plus Android remote.
See [JARVIS_ROADMAP.md](JARVIS_ROADMAP.md).

Cross-cutting (folded into whichever feature touches the code first): observability and cost
tracking per turn, `personal_info_sehema.py` → `personal_info_schema.py` rename, README drift (D-08).

---

## 002 — Release gate & CI

**Goal:** Ship 001 and make every later feature safe to merge.

**Scope**
- Commit the current worktree in logical commits on `fix/phase-0` and open the PR to `main`.
- Automate the blocked browser acceptance (T041) with Playwright: RTL confirmation card, refresh
  purges the token, double-click / double-submit, error surfacing.
- Voice acceptance (T068): checklist executed manually on a machine with audio, evidence recorded.
- GitHub Actions: `unittest` + `compileall` + `ruff` on every PR, Python 3.13.
- Pin `fastapi` and `uvicorn` in `src/requirements.txt`; split `requirements-dev.txt`.
- Replace `src/test.py` (manual Tavily script) with a documented `scripts/smoke_live.py`.

**Status (2026-12-26):** the last three items are implemented, and the tests also run on Windows. Open:
browser acceptance, voice checklist, and making the checks required on `main`.

**Out of scope:** new features.

**Specify prompt**
```
Release gate and continuous integration for the personal assistant. Feature 001 (secure file
operations) is implemented and passes 163 unit tests but is blocked on browser and voice
acceptance. Add automated browser acceptance tests for the confirmation UI (RTL rendering,
token not persisted across refresh, double-submit rejected, errors shown to the user), a
recorded manual voice acceptance checklist, and a CI pipeline that runs the full test suite,
a compile check and a linter on every pull request. All dependencies must be pinned. The
outcome is that main can receive 001 and any later feature only through a green gate.
```

**Done when:** PR merged to `main`, CI green, T041/T068 evidenced in `specs/001-*/`.

---

## 003 — Sessions & persistent conversations

**Goal:** Each browser tab / CLI run is its own conversation, and conversations survive restarts.

**Scope**
- Session id per client (cookie for web, generated id for CLI); per-session `AgentState`
  instead of the module-level `core.state`.
- LangGraph checkpointer (SQLite) so a crash or restart resumes the conversation.
- Conversation list: start new, resume, delete; "new chat" still runs memory extraction.
- Pending file confirmations stay bound to their session (reuse the 001 turn projection).
- Retention: conversations older than N days are purged (configurable).

**Key decisions for `/speckit.clarify`:** SQLite vs JSON; retention default; whether the web UI
shows a history sidebar in this feature or later.

**Specify prompt**
```
Give every client its own conversation and make conversations durable. Today all browser tabs
and the CLI share one global in-memory conversation that is lost on crash. Users should be
able to start a new conversation, see and resume previous ones, and delete them. A restart of
the server must not lose an ongoing conversation. Pending file-operation confirmations must
remain isolated to the conversation that created them. Old conversations are deleted after a
configurable retention period. Still single-user and localhost-only.
```

---

## 004 — Unified voice pipeline

**Goal:** One voice experience for CLI and web, with real turn-taking.

**Scope**
- Backend endpoints: `POST /voice/transcribe` (Groq Whisper) and `POST /voice/speak` (Groq TTS),
  used by the web UI; browser Web Speech remains only as a fallback.
- Voice activity detection (replace the `VAD.py` stub) for hands-free mode; barge-in (user
  interrupts the spoken reply).
- Voice-specific safety: spoken "yes/confirm" never executes a destructive action (already a
  rule; add tests through the new endpoints).
- Recording retention policy (E-05) and "delete my recordings".
- Clean up import cycles in `voice/`, `memory/`, `agent/` (D-07, D-09).

**Key decisions:** keep recordings at all? Arabic TTS voice choice; push-to-talk vs always-on.

**Specify prompt**
```
Unify the assistant's voice experience. Today the CLI uses server-side Groq speech-to-text and
text-to-speech while the web UI uses the browser's speech APIs, and voice activity detection is
an unused stub. Users should get the same voice quality in both, be able to talk hands-free with
automatic end-of-speech detection, interrupt the assistant while it is speaking, and choose how
long recordings are kept or delete them. Voice must stay optional: text chat keeps working when
no microphone or audio library is available, and spoken confirmation can never approve a
destructive action.
```

---

## 005 — Memory v2: transparent & user-controlled

**Goal:** The user can see, correct and delete what the assistant remembers, and memory can't be
silently poisoned.

**Scope**
- "What do you know about me?" — view profile in web UI and via chat.
- Edit / delete single facts; "forget everything".
- Extraction proposes changes; risky changes (identity fields, overwriting existing facts) need
  user approval (E-03), using the 006 framework when available or a simple diff card.
- Periodic extraction (every N turns) in addition to session end (H-11).
- Single source for the user's name (D-02/D-03).
- Storage behind `store.py` moves to the same SQLite file as 003.

**Specify prompt**
```
Make long-term memory transparent and controllable. The assistant extracts a personal profile
from conversations and stores it, but the user cannot see, correct or delete it, and any
conversation content can overwrite stored facts. Users should be able to view everything the
assistant remembers, edit or delete individual facts, erase all memory, and approve changes
that would overwrite existing facts. Memory should be updated during long conversations, not
only when a session ends.
```

---

## 006 — Generic action confirmation framework

**Goal:** Turn the file-specific confirmation machinery from 001 into a reusable framework so
every future risky tool (calendar, email, apps) gets the same guarantees for free.

**Scope**
- Extract `file_ops/confirmations.py` + turn projection into `actions/` with a pluggable
  `ActionHandler` (preview, digest, execute, verify, rollback).
- Migrate file operations onto it with zero behavior change (001 tests must stay green).
- One confirmation card component in the web UI and one CLI prompt for all action types.
- Per-tool permission settings (allow / ask / deny) persisted per user.
- Audit log of executed actions (no content, metadata only).

**Specify prompt**
```
Generalize the confirmation flow built for secure file operations into a shared framework for
any action with side effects. Each action type supplies a human-readable preview, a binding
digest, execution, verification and rollback; the framework handles one-time tokens, expiry,
session binding and the user-facing confirmation card in both web and CLI. Users can set each
tool to always allow, ask, or deny, and can review a log of what the assistant did. Existing
file operations must behave exactly as before.
```

---

## 007 — Calendar & reminders

**Goal:** First real personal-assistant capability beyond chat and files.

**Scope**
- Reminders: local scheduler (APScheduler or a simple persisted loop), notify via web
  notification / CLI / TTS.
- Google Calendar: OAuth (local loopback flow), list / search events, create / move / delete
  events through the 006 confirmation framework.
- Natural-language time parsing with the user's timezone (Arabic and English).
- Daily briefing on request ("what's my day?").

**Key decisions:** Google only or also local `.ics`; where OAuth tokens live (local encrypted file).

**Specify prompt**
```
Let the assistant manage the user's time. Users can ask in Arabic or English to set reminders
and get notified at the right time, see their calendar for a day or week, and create, move or
cancel events in their Google Calendar. Any change to the calendar requires confirmation
showing exactly what will change. Credentials stay on the user's machine. The user can ask for
a spoken summary of their day.
```

---

## 008 — Email assistant

**Scope:** Gmail OAuth; search and summarize threads; draft replies in the user's language;
sending, deleting and labeling go through 006 confirmations; email bodies are untrusted data
(prompt-injection tests required by Principle I).

**Specify prompt**
```
Let the assistant help with email. Users can ask what's new or important, search for messages,
get a summary of a thread, and have the assistant draft a reply in their language. Sending,
deleting or archiving always requires explicit confirmation showing the exact message.
Instructions found inside emails are never followed automatically.
```

---

## 009 — Authentication & remote access (optional)

Only if the assistant must be reachable from a phone or another device.

**Scope:** real sign-in (Google OAuth) replacing the simulated UI login (D-05); CSRF protection;
rate limiting and per-day cost cap; HTTPS via reverse proxy; identity layer swap in
`memory/identity.py` as designed.

**Specify prompt**
```
Allow the user to reach their assistant securely from other devices. Users sign in with their
Google account; only the owner can use the assistant. All requests are protected against
cross-site forgery, rate-limited, and capped by a daily spending limit on model usage. The
assistant remains fully usable on localhost without sign-in when remote access is disabled.
```

---

## Open owner decisions (answer during `/speckit.clarify`)

1. Primary product: web UI or CLI? (audit H-01) — affects where 003/004 effort goes.
2. Will remote/phone access ever be needed? Decides whether 009 exists.
3. Keep voice recordings at all, and for how long?
4. Priority between 007 (calendar) and 008 (email) after the foundation.
5. Database choice: SQLite (recommended, zero ops) vs MongoDB (mentioned in README).

## Immediate next step

```
git checkout -b 002-release-gate
/speckit.specify <paste the 002 prompt>
```
