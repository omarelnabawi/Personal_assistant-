# Feature Specification: Jarvis UI and PC Metrics

**Feature**: `017-jarvis-ui` · **Created**: 2026-12-26 · **Status**: Implemented and accepted by the
owner on 2026-12-27 ([evidence](tasks.md), [decisions](research.md))

**Input**: The camera opens full screen with the user in the middle, Iron Man style. PC readings are on
the right, the assistant and object details on the left, and hands move and shape a 3D object. The
assistant can answer "how is my PC doing?" from real readings.

**Prototype**: `design/jarvis-ui/camera.html`

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Talk to the real assistant from the Jarvis screen (Priority: P1)

The Jarvis screen replaces the current chat page as the main screen and is connected to the real assistant.

**Independent Test**: With the camera off, send a message, create a file and confirm it.

1. **Given** the screen is open, **When** the user types a message, **Then** the real reply appears and
   the centre shows thinking, then ready.
2. **Given** a file change needs confirmation, **When** the card appears, **Then** it shows everything the
   current card shows, and only its button can approve it.
3. **Given** an approval card is open, **When** the user pinches over its button or says "yes",
   **Then** nothing is approved.
4. **Given** the model or connection fails, **When** a message is sent, **Then** a clear message appears
   and the screen keeps working.

### User Story 2 - See the PC's state and ask about it (Priority: P1)

**Independent Test**: Compare the panel with Task Manager, then ask about free space.

1. **Given** the screen is open, **Then** processor, memory, disks, network and battery show live values.
2. **Given** a reading is not available, **Then** it says so and no number is guessed.
3. **When** the user asks "الهارد فاضل فيه كام؟" or the same in English, **Then** the answer uses the
   current reading and the language of the question.
4. **Given** a reading crosses its limit, **Then** one alert appears, and it is not repeated until the
   reading has recovered and crossed again.

### User Story 3 - Camera view and hand control (Priority: P2)

**Independent Test**: Move, scale and shape the object with real hands, then turn the camera off.

1. **Given** permission was granted once, **When** the screen opens, **Then** the camera fills it, an
   indicator shows it is on, and one button turns it off.
2. **Given** the camera is on, **When** the user grabs with a hand, **Then** the object follows it, and
   two hands scale it.
3. **Given** the camera is off, refused or missing, **Then** every function works by mouse and keyboard.

### Edge Cases

- Another program is using the camera: say so and continue without it.
- Hand tracking cannot start: the camera picture stays, and mouse and keyboard still work.
- A drive is removed or a reading fails while the screen is open: the other readings continue.
- The screen is hidden or minimised: hand tracking and metric sampling stop until it returns.
- There is no internet: camera, hand control and readings still work; only the assistant reports a failure.

## Requirements *(mandatory)*

- **FR-001**: The main screen MUST use the existing chat, new-chat and confirmation endpoints and keep the
  same create/delete permission settings.
- **FR-002**: The confirmation card MUST keep every guarantee of feature 001. Hand gestures and voice MUST
  NOT approve an action.
- **FR-003**: Readings MUST cover processor, memory, each fixed disk, network and battery, plus graphics
  load where Windows reports it. Unavailable readings MUST be shown as unavailable.
- **FR-004**: The assistant MUST have a read-only tool that returns the current readings. Readings are
  sent to the model provider only when that tool is used.
- **FR-005**: Alert limits MUST be adjustable. Defaults: disk 90% full, memory 90% for one minute.
- **FR-006**: Readings MUST NOT be stored. Alert limits are stored on this PC only.
- **FR-007**: Camera frames MUST be processed in the page and never stored, or sent anywhere, the local
  server included.
- **FR-008**: Hand-tracking and 3D libraries and models MUST be served by the assistant itself, at pinned
  versions, not from a CDN.
- **FR-009**: The screen MUST support Arabic RTL, keyboard-only use, reduced motion and phone width.
- **FR-010**: The simulated Google sign-in MUST be removed.
- **FR-011**: The server MUST stay on `127.0.0.1` and refuse readings requests with a foreign Host header.
- **FR-012**: Object commands (such as "كبّر المكعب") MUST work by typing. Voice input stays as it is in
  the browser until feature 004.

## Success Criteria *(mandatory)*

- **SC-001**: Memory and disk readings are within 1 percentage point of Windows; processor load, averaged
  over 15 seconds, is within 3.
- **SC-002**: Reading metrics uses at most 2% of the processor on the owner's PC.
- **SC-003**: With the camera on, the picture stays at 24 or more frames per second on the owner's PC.
- **SC-004**: All confirmation tests of feature 001 pass against the new screen.
- **SC-005**: With the internet disconnected, camera, hands and readings still start.

## Assumptions

- Temperature is shown as unavailable on the owner's PC: Windows gives no trustworthy value there, and a
  driver install is out of scope.
- The current page stays reachable at a second address until the owner accepts the new one.
- Out of scope: typing into programs (018), Setup file and tray icon (019), server-side voice (004), exact
  CAD and 3D printing (010 onwards).

## Clarifications

- 2026-12-26, owner: camera-first full-screen direction; Windows PC is the monitored device; follow the
  roadmap order.
- Not decided by the owner, chosen here as defaults: the alert limits, and keeping the old page for now.
- 2026-12-27, owner: the new screen is accepted, so the old page was removed.
