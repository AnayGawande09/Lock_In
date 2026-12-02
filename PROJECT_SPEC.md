# LockIn - Focus & Study Productivity Desktop Application
## Functional Specification & System Requirements

### 1. Overview
LockIn is a modern, modular PySide6 desktop productivity application designed for students and self-learners. It combines a focus timer, task manager, document library/viewer, and AI study companion into a single desktop application with dark and light theme support.

### 2. Core Features
- **Modular PySide6 Architecture**: Clean separation of concerns (Models, Services, Views, Styles).
- **Navigation System**: Screen navigation (Welcome → Session Setup → Focus Session) using `QStackedWidget`.
- **Focus Timer**: Drift-free countdown timer (computed from `end_time - now()`, never decremented per tick) with session statistics and visual progress indicators.
- **OS-Level Focus Lock**: Ports the reference Win32 prototype (`Mini Project/main.c`) into `src/services/lock_service.py` via pywin32/ctypes — topmost fullscreen frameless window, `Shell_TrayWnd` taskbar hide/restore, and a `WH_KEYBOARD_LL` hook suppressing the Windows key, Alt+Tab, and Alt+F4. Every restriction activated has a matching rollback that runs on normal completion, on a blocked early-exit attempt, on crash (`atexit`), and on relaunch after a crash (`recover_from_crash()`, backed by a small SQLite state table).
- **App & Website Blocking** (`src/services/block_service.py`): manual selection only (no predefined block-lists) — the user types the app executable names and domains to block on the Session Setup screen. Apps are enforced by polling running processes every 1.5s and terminating matches; websites are enforced by appending a clearly delimited, marker-bounded block to the Windows hosts file (redirecting to `127.0.0.1`), which requires LockIn to run as Administrator — if it isn't, app blocking still works and a clear in-app message explains why website blocking didn't. The hosts-file block is removed by marker on session end and is idempotent; `recover_from_crash()` strips any leftover block at the next startup, self-describing via the markers so no separate persisted state is needed. Last-used block lists are remembered across sessions (`StorageService.get/set_setting_list`).
- **Task Manager (Todo List)**: Task creation, priority levels, categories, completion checkboxes.
- **Document Library & Viewer**: File upload (`.txt`, `.md`, `.pdf`, `.ppt`/`.pptx`, `.doc`/`.docx`, images) with an integrated viewer. PDF/text/image render natively via `QPdfView`; PPT/PPTX/DOC/DOCX are converted to PDF through `src/services/office_convert_service.py`, off the UI thread, trying LibreOffice headless first and falling back to Microsoft Word/PowerPoint COM automation if LibreOffice isn't installed, with a clear error message if neither is available.
- **AI Study Companion**: Interactive chatbot interface with asynchronous response streaming (QThread worker) against the Gemini API. The active document's extracted text (native PDF/text, or the converted PDF for Office documents) and the current todo checklist are pushed to the chatbot as context on every document switch and every task change, so the AI actually sees what the user is looking at rather than answering blind.
- **Theme Engine**: Dynamic QSS theme switching (Dark & Light modes) with modern glassmorphism aesthetic; last-used theme persists across restarts.
- **Dashboard & Session History**: Every session is logged to a `sessions` table (`StorageService`) at start and marked complete only on a natural (non-early-exit) finish; a session still open when the app starts is marked interrupted rather than left dangling, mirroring the crash-recovery pattern used elsewhere. The Welcome screen shows current day streak, total sessions completed, and total focus time, refreshed on every return to that screen.
- **Settings Screen**: Live status for the Gemini API key, LibreOffice/Microsoft Office availability, and Administrator status (whether website blocking will work), plus buttons to clear the todo list, session history, or saved block lists.
- **Packaging**: `LockIn.spec` builds a one-folder PyInstaller distribution (`dist/LockIn/LockIn.exe`). `src/utils/helpers.get_app_base_dir()` resolves `.env`/`lockin.db` next to the running executable when frozen (`sys.frozen`) vs. the project root when run from source, since `__file__`-based paths break once bundled.

### 3. Excluded Features (Deferred to Future Hardware Phase)
- RFID/NFC/fingerprint/OTP hardware authentication for early session exit (currently shows a placeholder message instead)
- Microcontroller / IoT hardware integration
- Shortcut blocking (desktop/taskbar `.lnk` hiding): deliberately skipped — process-level app blocking already prevents blocked apps from running regardless of launch method, so shortcut hiding was judged to add real risk (touching the user's desktop files) for little added benefit.

Note: `Ctrl+Alt+Del` / the Windows secure attention sequence cannot be intercepted from user mode under any circumstance and is never attempted or advertised as blocked.

---
