# Jarvis Roadmap: desktop app, PC control, phone remote

**Created:** 2026-12-26 · **Status:** 016 and 017 implemented ·
**Extends:** `specs/ROADMAP.md` · **Companion:** `specs/STUDIO_ROADMAP.md` ·
**Governed by:** `.specify/memory/constitution.md` v1.0.0

## 1. Target

A Jarvis-style **Windows app** that shows live PC health, talks to the user, opens programs and
types into them. An **Android app** acts as a remote for that PC. Other people can install both.

### Owner decisions (2026-12-26)

| Question | Decision |
|---|---|
| Which device is monitored and controlled? | The Windows PC |
| What does the phone app do? | Remote for the user's own PC |
| Who pays for AI when others use it? | Each user brings their own API key |
| Safety when typing into programs | Allow-listed programs, plus confirmation showing the text |

## 2. How the web UI becomes an app

The HTML/CSS/JS is kept and placed inside a native shell. There is no rewrite.

```
 Android app (Capacitor)                 Windows app (pywebview + PyInstaller)
┌───────────────────────┐   paired,     ┌──────────────────────────────────────┐
│ remote UI (web code)  │   encrypted   │ window: Jarvis UI (same web code)    │
│ status, chat, confirm │◄─────────────►│ FastAPI + LangGraph agent            │
│ holds no API key      │  same Wi-Fi   │ metrics · open/type · files · studio │
└───────────────────────┘               │ API key in Windows Credential Manager│
                                        └──────────────────────────────────────┘
   → APK, then Google Play                 → Setup .exe
```

An APK alone is not enough: the Python agent and the PC control run on the PC, so **every user
needs the Windows app too**. Because the phone is only a remote, API keys stay on the PC.

| Decision | Choice | Why |
|---|---|---|
| Windows shell | `pywebview` packaged with `PyInstaller` | Stays in Python. Tauri is the alternative if it falls short, at the cost of adding Rust |
| Android shell | Capacitor | Reuses the web UI and builds a normal APK / Play bundle |
| Metrics | `psutil`, plus `nvidia-ml-py` for NVIDIA GPUs | No admin rights needed |
| Program control | `pywinauto` | Targets a specific window and control, not blind keystrokes |

Latest versions checked 2026-12-26: `psutil` 7.2.2, `pywinauto` 0.6.9, `pywebview` 6.2.1,
`PyInstaller` 6.22.3, Capacitor 9.2.1. None has been installed or tested here.

## 3. Things in the current code that block this

1. **The backend targets WSL2.** From WSL it would report the Linux VM's resources, and it cannot
   type into Windows programs. It must run natively on Windows.
2. **File tools refuse to run on Windows.** `src/file_ops/workspace.py` needs `O_NOFOLLOW` and
   `dir_fd` and otherwise returns `unsupported_platform`. A Windows implementation with equal
   protection is required, not a bypass.
3. **`open_application` uses WSL commands** such as `wslview` (`src/tools/device_control.py`).
4. **No authentication.** The constitution forbids leaving `127.0.0.1` without it, so the phone
   needs pairing first.
5. **Browser speech recognition does not work inside the Windows app window.** Tested 2026-12-26 with
   `pywebview` 6.2.1 on the owner's PC: camera, microphone and WebGL2 work, but recognition ends with a
   `network` error. Server-side voice (004) must therefore come before 019. Android is not tested.
6. **The UI simulates Google sign-in** with a fixed profile. This must go before others use it.

## 4. Features

```
002 CI → 016 Native Windows → 017 Jarvis UI + metrics → 019 Windows app → 020 Phone remote → 021 Publish
              └→ 006 Confirmations → 018 Open + type ──────┘
                 004 Voice ────────────────────────────────┘
```

| # | Feature | Size | Depends on | You can see |
|---|---|---|---|---|
| 016 | Native Windows support | M | 002 | Assistant runs on Windows without WSL |
| 017 | Jarvis UI and PC metrics | M | 016 | Live dashboard; "how is my PC doing?" |
| 018 | Open programs and type | M | 006, 016 | "Open Notepad and write…" → confirm → typed |
| 019 | Windows app | M | 004, 017, 018 | Setup .exe, tray icon, own key entry |
| 020 | Phone remote | L | 019 | APK paired with the PC by QR code |
| 021 | Publishing | M | 020 | Google Play listing and a download page |

004 and 006 are the existing specs in `ROADMAP.md`. Pairing in 020 replaces the Google sign-in
planned in 009. The studio (010–015) becomes a screen inside this UI.

### 016: Native Windows support

- Windows implementation of the file workspace: containment, link/junction rejection, atomic writes.
- Program launching with Windows commands; CI also runs on Windows.
- Quick check of microphone, camera and speech inside a `pywebview` window.
- **Done when:** the full test suite passes on Windows, including the path-escape tests.
- **Status (2026-12-26):** file workspace, program launching and the Windows CI job are implemented; the
  suite passes on Windows. In a `pywebview` window camera and microphone work, browser speech recognition does not.

```
Make the assistant run natively on Windows without WSL. All secure file operations must work with
the same guarantees as on Linux: no access outside the workspace, no following of links or
junctions, and no partial writes. Opening allow-listed programs works on Windows. Automated checks
run on both systems. Existing Linux behaviour does not change.
```

### 017: Jarvis UI and PC metrics

Specification: [017-jarvis-ui/spec.md](017-jarvis-ui/spec.md).

| Metric | Availability |
|---|---|
| CPU, RAM, disk space, network, battery, uptime, top processes | Direct |
| GPU load, memory, temperature | NVIDIA direct; other vendors to investigate |
| CPU temperature | Needs LibreHardwareMonitor plus its PawnIO driver, installed by the user. Otherwise shown as "not available", never guessed |

- **Direction chosen by the owner (2026-12-26):** the live camera fills the screen with the user in the
  middle, Iron Man HUD style. PC readings float on the right, the assistant and object details on the
  left, and a ring follows the user's face. Hands move and shape a 3D object in the same view.
- Prototype: `design/jarvis-ui/camera.html` (hand and face tracking and PC readings
  are real). Start it with `python design/jarvis-ui/serve.py`. On the owner's PC (Intel + AMD graphics)
  Windows gives no trustworthy temperature, so it shows as unavailable.
  `design/jarvis-ui/index.html` is the earlier version without a camera.
- The camera starts with the app after the first permission. A visible indicator and an off button are
  always present, and every function also works with the camera off.
- This brings hand control (012) and a basic 3D view forward from the studio track. The exact CAD
  kernel, face numbering and printing stay there.
- Alerts with adjustable limits (disk nearly full, high temperature), without repeating.
- A read-only `get_system_status` tool so the assistant answers from real numbers.
- Arabic RTL, keyboard use and a reduced-motion setting. Metrics are not stored by default.
- **Done when:** values match Task Manager within a small tolerance and the dashboard stays light
  (target ≤2% CPU for metric collection).

```
Give the assistant a Jarvis-style main screen showing the live state of the user's Windows PC:
processor, memory, storage, network, battery, graphics and temperatures, with the assistant's own
state (listening, thinking, speaking) at the centre. The user can ask about any of these in Arabic
or English and get answers from the real readings. Warn once when a reading passes a limit the user
can change. A reading that is unavailable is shown as unavailable. Nothing leaves the machine
except readings the user asks the assistant about.
```

### 018: Open programs and type

- The user manages the program list in settings; the assistant cannot add to it.
- Flow: open or find the window → show program and exact text → user presses Confirm → re-check the
  window is still the right one → type → read back where possible.
- Refused: password fields, terminals and other command runners, and programs running as administrator.
- Enter / Send is never pressed as part of typing; it is a separate confirmed action.
- A stop shortcut cancels typing at once.
- **Done when:** Notepad and one more owner-chosen program work end to end, and tests prove that
  changing focus mid-way stops the typing.

```
Let the assistant open a program on the user's Windows PC and type text into it. Only programs on a
list the user controls are allowed. Before typing, the user sees the target program and the exact
text and must confirm with a button; a spoken yes is not enough. Typing stops if the target window
changes or the user presses the stop shortcut. The assistant never types into password fields,
terminals or administrator programs, never submits or sends on its own, and reports honestly
whether the text was written.
```

### 019: Windows app

- One installer: no Python, WSL or terminal needed. Tray icon; start with Windows is optional.
- First run: enter and test your own Groq/Gemini key; stored in Windows Credential Manager.
- User data in the user's app-data folder, with view, export and delete.
- An unsigned installer is likely to trigger a Windows warning; a signing certificate costs money.
- **Done when:** it installs and completes a chat on a clean Windows PC that has no Python.

```
Package the assistant as a Windows application that anyone can install without technical steps. On
first run the user enters their own AI provider key, which is checked and stored securely on their
PC. The app opens in its own window, can stay in the tray, and removes cleanly. The user can view,
export and delete their data.
```

### 020: Phone remote

- Pair by scanning a QR code shown on the PC. Each phone gets its own key, revocable from the PC.
- Encrypted and authenticated from the first request; remote access is off by default.
- Phone screens: PC status, chat and voice, confirmation cards, alerts.
- Confirmations on the phone show the same program and text as on the PC.
- First version: **same Wi-Fi only**. Outside the home, a private network such as Tailscale is the
  simple option; a public relay server would mean hosting costs for the owner.
- **Done when:** a paired phone can check status and approve typing; an unpaired or revoked one gets nothing.

```
Let the user control their assistant from an Android phone. The phone pairs with the PC by scanning
a code and can then see the PC's status, chat by text or voice, receive alerts and approve or reject
actions. Only paired phones can connect, traffic is encrypted, and a phone can be removed at any
time from the PC. Remote access is off until the user enables it. The phone never stores AI keys.
```

### 021: Publishing

| Route | What it needs |
|---|---|
| APK sent directly | A signed APK. Google's developer verification began in four countries on 2026-09-30 and is planned to expand globally in 2027 |
| Google Play | A developer account; for personal accounts created after 2023-11-13, a closed test with at least 12 testers opted in for 14 continuous days; target Android 16 (API 36) |

- Also needed: privacy policy, data-safety form, support contact, app name and icon. **Do not publish
  as "Jarvis"**: it is a Marvel character name and a trademark risk. Use it as an inspiration only.
- **Demo mode:** a reviewer has no paired PC, so the app needs sample data to be reviewable.
- Never put the owner's keys in the APK or installer.
- **Done when:** a person outside the project installs both apps and pairs them using only the public instructions.

```
Prepare the Windows app and Android remote for public release. A new user can find, install and pair
both by following simple Arabic or English instructions. The Android app meets Google Play
requirements and includes a demo mode that works without a PC. Users can read what data is handled
and delete it. No secret belonging to the developer ships in either app.
```

## 5. Main risks

| Risk | Response |
|---|---|
| Hidden instructions in a file or web page make the assistant type something | Allow-list, exact-text confirmation, no terminals (018) |
| A stolen phone controls the PC | Revocation, phone screen lock before approving, off by default (020) |
| Google Play rejects a thin web wrapper | Native pairing, notifications and demo mode |
| Antivirus flags the packaged Python app | Test early in 019; signing |
| Average users cannot get an API key | Guided first-run steps; an owner-run server can be reconsidered later |

## 6. Still open

1. Order against the studio. **Recommended:** Jarvis first; the studio's camera and hand control merge
   into the main screen (017), and its CAD and printing parts follow.
2. Which programs should typing support first, besides Notepad?
3. Public name for the app.

## Sources

- [Google Play: testing requirements for new personal accounts](https://support.google.com/googleplay/android-developer/answer/14151465?hl=en)
- [Google Play: target API level](https://support.google.com/googleplay/android-developer/answer/11926878?hl=en)
- [Android developer verification](https://developer.android.com/developer-verification)
- [OhmGraphite notes on the PawnIO requirement](https://newreleases.io/project/github/nickbabcock/OhmGraphite/release/v0.36.0)
