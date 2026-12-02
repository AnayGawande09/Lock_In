# LockIn - Focus & Study Productivity Suite

LockIn is a modern, modular PySide6 desktop productivity application designed for focus sessions. It features a drift-free countdown timer, study material uploader, native PDF & text viewer, task manager, an integrated Gemini-powered AI Study Assistant, and a Windows OS-level focus lock (topmost fullscreen window, taskbar hide, keyboard-shortcut suppression) that stays engaged for the duration of the session.

---

## Requirements & Setup

### 1. Prerequisites
- Python 3.10+ on Windows (the focus-lock engine uses Win32 APIs and only runs on Windows)
- PySide6
- `google-genai` Python SDK
- `python-dotenv`
- `pywin32`

### 2. Environment Setup

1. **Activate Virtual Environment**:
   ```powershell
   .venv\Scripts\activate
   ```

2. **Install Dependencies**:
   ```powershell
   pip install -r requirements.txt
   ```

3. **Configure Gemini API Key**:
   Copy or edit the `.env` file in the project root folder and set your `GEMINI_API_KEY`:
   ```env
   GEMINI_API_KEY=your_actual_gemini_api_key_here
   GEMINI_MODEL=gemini-2.0-flash
   ```

> [!IMPORTANT]
> Never commit your `.env` file or hardcode your API key into source code. `.env` is listed in `.gitignore` for security.

### 3. Viewing PPT/PPTX/DOC/DOCX

PDF, text/markdown, and images render natively. PPT/PPTX/DOC/DOCX are converted to PDF and then shown in the same PDF viewer. Two independent, external (non-pip) backends are tried in order so this works with whichever the user has:

1. **LibreOffice** headless (`soffice --headless --convert-to pdf`) — free: https://www.libreoffice.org/download/
2. **Microsoft Word / PowerPoint COM automation** (via `pywin32`) — used automatically if LibreOffice isn't found but Office is installed

If neither is available, the document panel shows a clear message explaining that instead of failing silently. Converted PDFs are cached (by source file + modified time) under the system temp directory so the same file isn't reconverted every time it's opened.

### 4. Focus Lock Behavior

Once a session starts, LockIn engages OS-level restrictions for the duration of the countdown: the window goes topmost/frameless/fullscreen, the Windows taskbar is hidden, and a low-level keyboard hook suppresses the Windows key, Alt+Tab, and Alt+F4. Clicking "End Session" or closing the window early shows a message explaining that hardware/OTP-based early exit is not available yet in this software-only version — the session unlocks automatically when the countdown reaches zero. `Ctrl+Alt+Del` cannot be blocked from user mode and is never attempted; `Ctrl+Shift+Esc` (Task Manager) is deliberately left available as a safety valve. If the app crashes or is killed while locked, the taskbar is automatically restored the next time LockIn starts.

### 5. Dashboard, Settings & Session History

The Welcome screen shows your current day streak, total sessions completed, and total focus time, tracked in `lockin.db`. A session only counts once its countdown finishes naturally; one abandoned by a crash is marked interrupted (not completed) the next time LockIn starts. The ⚙️ Settings screen (reachable from the Welcome screen) shows live status for the Gemini API key, LibreOffice/Microsoft Office availability, and Administrator status, plus buttons to clear your todo list, session history, or saved block lists.

### 6. Building a Windows .exe

```powershell
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pyinstaller.exe LockIn.spec
```

This produces a one-folder build at `dist\LockIn\LockIn.exe`. Copy your `.env` file into `dist\LockIn\` next to the exe — `lockin.db` is created there automatically on first run. `dist/` and `build/` are gitignored (regenerable); `LockIn.spec` is the build recipe and is checked in.

### 7. App & Website Blocking

On the Session Setup screen, you can manually type app executable names (e.g. `chrome.exe`) and website domains (e.g. `youtube.com`) to block for the session — there is no predefined list. Blocked apps are enforced by polling running processes every ~1.5s and terminating matches. Blocked websites are enforced by editing the Windows hosts file (`C:\Windows\System32\drivers\etc\hosts`), which **requires running LockIn as Administrator** — if it isn't, app blocking still works and the AI panel shows a message explaining why website blocking didn't take effect. The hosts-file change is confined to a clearly marked block and is fully removed when the session ends (or, if the app crashed mid-session, at the next startup). Your last-used block lists are remembered for next time.

---

## Running LockIn

To launch the LockIn desktop application:

```powershell
.venv\Scripts\python.exe main.py
```

---

## Project Structure

```
Lockin/
├── main.py                     # Application Entrypoint
├── requirements.txt            # Python Dependencies (incl. build-time pyinstaller)
├── LockIn.spec                 # PyInstaller build recipe (one-folder build)
├── .env                        # Local Environment Variables (GEMINI_API_KEY, GEMINI_MODEL)
├── .gitignore                  # Git Exclusion Rules
├── PROJECT_SPEC.md             # Functional Specification
├── lockin.db                   # SQLite DB (created at runtime; gitignored)
└── src/
    ├── config.py               # Application Constants & Palettes
    ├── models/
    │   ├── timer_model.py      # Decoupled Countdown Engine
    │   ├── todo_model.py       # Task Dataclass
    │   ├── document_model.py   # Document Metadata Dataclass
    │   └── chat_model.py       # Chat Message Dataclass
    ├── services/
    │   ├── ai_service.py       # Gemini Backend Service & Async QThread Worker
    │   ├── file_service.py     # File Copy, Metadata, & Text Parser
    │   ├── block_service.py    # App/website blocking (process polling + hosts-file edit)
    │   ├── lock_service.py     # Win32 Focus Lock Engine (taskbar hide, keyboard hook, crash recovery)
    │   ├── office_convert_service.py  # LibreOffice / Office COM DOC/DOCX/PPT/PPTX -> PDF pipeline
    │   └── storage_service.py  # SQLite Persistence (settings, todos, session history)
    ├── styles/
    │   ├── theme_manager.py    # Dynamic QSS Theme Switcher
    │   ├── dark.qss            # Soft Dark Stylesheet
    │   └── light.qss           # Soft Light Stylesheet
    ├── utils/
    │   └── helpers.py          # Time formatting + get_app_base_dir() (source vs. frozen .exe paths)
    └── views/
        ├── main_window.py      # QStackedWidget Container + startup crash-recovery calls
        ├── components/
        │   ├── mascot.py             # Static Vector Mascot Widget
        │   ├── pdf_viewer.py         # Native QPdfView Widget
        │   ├── todo_widget.py        # Compact Task Checklist Widget
        │   ├── block_list_widget.py  # Reusable add/remove list (blocked apps/domains)
        │   ├── stat_card.py          # Small dashboard stat display (streak, sessions, time)
        │   └── chatbot_widget.py     # Gemini Chatbot UI Widget
        └── screens/
            ├── dashboard_screen.py      # Welcome Screen (duration picker + session stats)
            ├── session_setup_screen.py  # Duration, file upload, and block-list setup
            ├── focus_session_screen.py  # Focus Workspace Screen (viewer, lock, blocking, chat)
            └── settings_screen.py       # Backend status + local data management
```
