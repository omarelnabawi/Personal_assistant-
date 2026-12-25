# Contract: CLI Confirmation

**Feature**: `001-secure-file-operations`
**Entry point**: `src/app.py`, via `src/core.py`
**Rule**: The CLI decision is a distinct user action sent directly to the backend service. It is never
appended to the model conversation and cannot be simulated by the model.

---

## 1. Turn result

```python
# core.py
@dataclass
class TurnResult:
    reply: str
    pending_actions: list[PendingActionView]

def ask_detailed(question: str) -> TurnResult: ...
def ask(question: str) -> str: ...          # unchanged, returns TurnResult.reply
def confirm_action(confirmation_id: str, decision: str, preview_digest: str | None = None) -> dict: ...
```

`ask_detailed` is used by the CLI and by the HTTP layer (the HTTP layer may instead call `ask` and then
`take_pending_actions()`, per plan TD-14).

---

## 2. Prompt

After printing the model reply, if `pending_actions` is non-empty:

```text
ACTION REQUIRES CONFIRMATION
  Operation: update
  File:      notes/todo.md
  Effect:    The entire existing file will be replaced. This cannot be undone.
  Size:      1,842 bytes -> 1,902 bytes
  Expires:   2026-10-21 12:05:00 UTC (5 minutes)

PREVIEW (backend-generated from the exact current/proposed content; truncated previews still replace the
entire file):
--- current
+++ proposed
@@ -1,3 +1,3 @@
 ...

Type 'confirm' to proceed or 'cancel' to leave the file unchanged:
> 
```

- Preview text is escaped before printing: C0 controls (except newline/tab) and ESC/ANSI sequences are
  rendered as visible `\xNN`/`\uNNNN` text, so file content cannot inject terminal control sequences.
- If `truncated` is true, print the explicit truncation notice and the old/new sizes; never fetch or print
  the rest of the content.
- Do not append preview text to conversation history or server/client logs.
- Delete confirmations print metadata only, with no content preview.

Strict parsing:

| Input (trimmed, case-insensitive) | Outcome |
|---|---|
| `confirm` | Call `confirm_action(token, "confirm", preview_digest)` |
| `cancel`, empty line | Call `confirm_action(token, "cancel")`; print "No change was made." |
| EOF / `KeyboardInterrupt` | Cancel the action; print "No change was made." |
| Anything else | Do not confirm; print the accepted tokens and "No change was made." |

- Only exact `confirm` proceeds. `y`, `yes`, `ok`, `تأكيد`, and natural-language replies do **not**
  confirm; this avoids ambiguity and accidental approvals. Spoken approval is never accepted.
- If multiple actions are pending, they are shown and confirmed one at a time in creation order.
- The confirmation line is read with a separate `input()` call; it is not passed to `core.ask`.
- If a confirm response is lost, retry manually with the **same** token; a repeat returns
  `confirmation_already_used` plus the prior outcome. The CLI never requests or auto-generates a new
  token.

---

## 3. Outcomes

**Success**

```text
Updated 'notes/todo.md' (1,902 bytes). Verified by read-back.
```

**Failure**

```text
Error [stale_target]: The file changed after the confirmation was requested.
Hint: Review the file and request the operation again.
No change was made.
```

**Rollback conflict**

```text
Error [rollback_conflict]: The file changed after the failed operation, so the newer content was preserved.
Hint: Review the file before trying again.
No success was recorded; no newer content was overwritten.
```

**Cancelled**

```text
Cancelled. No change was made to 'notes/todo.md'.
```

- The error code, message, and hint come from the structured result; no traceback is printed.
- The CLI never prints "Done" or "Saved" unless `ok == true` and verification succeeded.
- `verification_failed` with `rolled_back: true` may say the previous content was restored and verified.
  `rollback_conflict`/`rollback_failed` must say the current/newer content was preserved and never claim
  the old content is back.

---

## 4. Voice sessions

- `record` or `rec&res` may produce the request, but destructive confirmation remains a **typed**
  prompt. The assistant must not treat recognized speech as approval, even if the transcript contains
  `confirm`/`نعم`.
- The voice command path uses the same `ask_detailed` + `confirm_action` flow.
- If the user is in a voice-only context, the CLI prints that confirmation must be typed; the pending
  action expires after five minutes. No speech-only path can execute a write/delete.

---

## 5. Consistency with the web UI

| Rule | CLI | Web |
|---|---|---|
| Backend-issued token | yes | yes |
| Session binding | server epoch | server epoch |
| Path/operation binding | server-side | server-side |
| Target state binding | server-side | server-side |
| Proposed-content + preview binding | `preview_digest` assertion | `preview_digest` assertion |
| Preview rendering | plain text + control-char escaping | `textContent`, LTR `<pre>` |
| Single use | atomic claim | atomic claim |
| Expiry (300 s) | server-side | server-side |
| Refresh/lost-token recovery | n/a (same process) | `sessionStorage` + GET; no reissue |
| Cancel leaves file unchanged | yes | yes |
| Double submit | rejected (`already_used`) | rejected (`already_used`) |
| Rollback conflict preserves newer content | yes | yes |
| Model involvement in decision | none | none |

---

## 6. Non-interactive use

- There is no `--yes`, `--force`, environment variable, or config flag that auto-confirms.
- A future automation flow must obtain its own equivalent explicit-user-action mechanism; it must not
  reuse or weaken this contract.
- If stdin is not a TTY, destructive operations cannot be confirmed; they expire and the file remains
  unchanged.
