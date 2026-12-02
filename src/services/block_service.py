"""
App & website blocking engine for LockIn.

Manual-selection-only (no predefined block-lists, per project decision):
the user types the process names and domains to block for a session.

- App blocking: polls running processes on a QTimer and terminates any
  whose executable name matches the blocked list. No persistent hook is
  installed, so there is nothing to roll back if the app itself dies —
  polling simply stops.
- Website blocking: appends a clearly delimited block to the Windows hosts
  file, redirecting blocked domains to 127.0.0.1. Requires LockIn to be
  running as Administrator (a documented, accepted requirement — see
  PROJECT_SPEC.md). If it isn't, blocking is skipped with a clear message
  rather than crashing or claiming to have blocked something it didn't.

Reliability contract: release_blocking() removes exactly the block this
service added (found via start/end marker comments), is idempotent, and is
registered with atexit. recover_from_crash() strips any leftover marked
block at the next startup in case a previous run crashed before its atexit
handler could run.
"""

import atexit
import ctypes
import re
from pathlib import Path
from typing import List, Optional, Tuple

import psutil
from PySide6.QtCore import QObject, QTimer, Signal

HOSTS_PATH = Path(r"C:\Windows\System32\drivers\etc\hosts")
BLOCK_START_MARKER = "# LockIn-BLOCK-START (do not edit inside this block by hand)"
BLOCK_END_MARKER = "# LockIn-BLOCK-END"

PROCESS_POLL_INTERVAL_MS = 1500


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def normalize_domain(raw: str) -> Optional[str]:
    """Strips protocol/path/whitespace from a user-entered domain. Returns
    None if what's left isn't a plausible domain."""
    text = raw.strip().lower()
    if not text:
        return None
    text = re.sub(r"^[a-z]+://", "", text)
    text = text.split("/")[0]
    text = text.split(":")[0]
    if "." not in text or " " in text:
        return None
    return text


def normalize_process_name(raw: str) -> Optional[str]:
    """Ensures a user-entered app name looks like an .exe process name."""
    text = raw.strip().lower()
    if not text:
        return None
    if not text.endswith(".exe"):
        text += ".exe"
    return text


class BlockService(QObject):
    """Singleton managing app-blocking (process polling) and website-blocking
    (hosts file) for the duration of a focus session."""

    _instance = None

    process_blocked = Signal(str)          # emits the terminated process name
    hosts_edit_failed = Signal(str)        # emits an error message

    def __init__(self):
        super().__init__()
        self._blocked_processes: List[str] = []
        self._active = False
        self._hosts_write_ok = False

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(PROCESS_POLL_INTERVAL_MS)
        self._poll_timer.timeout.connect(self._poll_and_kill_processes)

        atexit.register(self.release_blocking)

    @classmethod
    def instance(cls) -> "BlockService":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @property
    def hosts_edit_succeeded(self) -> bool:
        return self._hosts_write_ok

    def engage_blocking(self, blocked_apps: List[str], blocked_domains: List[str]):
        """Starts process polling and writes the hosts-file block. Idempotent."""
        if self._active:
            return

        self._blocked_processes = [
            n for n in (normalize_process_name(a) for a in blocked_apps) if n
        ]
        if self._blocked_processes:
            self._poll_and_kill_processes()  # catch anything already running
            self._poll_timer.start()

        domains = [d for d in (normalize_domain(x) for x in blocked_domains) if d]
        if domains:
            self._hosts_write_ok = self._write_hosts_block(domains)

        self._active = True

    def release_blocking(self):
        """Stops process polling and removes the hosts-file block. Idempotent
        and safe to call even if blocking was never engaged."""
        self._poll_timer.stop()
        self._blocked_processes = []
        self._remove_hosts_block()
        self._hosts_write_ok = False
        self._active = False

    # ------------------------------------------------------------------
    # App blocking (process polling)
    # ------------------------------------------------------------------
    def _poll_and_kill_processes(self):
        if not self._blocked_processes:
            return
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = (proc.info["name"] or "").lower()
                if name in self._blocked_processes:
                    proc.terminate()
                    self.process_blocked.emit(name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    # ------------------------------------------------------------------
    # Website blocking (hosts file)
    # ------------------------------------------------------------------
    def _write_hosts_block(self, domains: List[str]) -> bool:
        if not is_admin():
            self.hosts_edit_failed.emit(
                "Website blocking requires LockIn to be run as Administrator. "
                "App blocking is still active; restart LockIn as Administrator "
                "to also block websites."
            )
            return False

        try:
            self._remove_hosts_block()  # clear any stale block first

            lines = [BLOCK_START_MARKER]
            for domain in domains:
                lines.append(f"127.0.0.1 {domain}")
                if not domain.startswith("www."):
                    lines.append(f"127.0.0.1 www.{domain}")
            lines.append(BLOCK_END_MARKER)

            with HOSTS_PATH.open("a", encoding="utf-8") as f:
                f.write("\n" + "\n".join(lines) + "\n")
            return True
        except PermissionError:
            self.hosts_edit_failed.emit(
                "Website blocking requires LockIn to be run as Administrator."
            )
            return False
        except OSError as e:
            self.hosts_edit_failed.emit(f"Could not edit the hosts file: {e}")
            return False

    @staticmethod
    def _remove_hosts_block():
        """Removes exactly the LockIn-marked block, leaving every other line
        (including the user's own pre-existing hosts entries) untouched."""
        if not HOSTS_PATH.exists():
            return
        try:
            content = HOSTS_PATH.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return

        if BLOCK_START_MARKER not in content:
            return

        pattern = re.compile(
            re.escape(BLOCK_START_MARKER) + r".*?" + re.escape(BLOCK_END_MARKER) + r"\n?",
            re.DOTALL,
        )
        new_content = pattern.sub("", content)

        try:
            HOSTS_PATH.write_text(new_content, encoding="utf-8")
        except OSError:
            pass  # not admin (or file locked) — nothing more we can do here

    @staticmethod
    def recover_from_crash():
        """
        Must be called once at application startup. Strips any leftover
        LockIn-marked hosts block from a previous run that crashed before
        its atexit handler could run. Self-describing (the markers live in
        the hosts file itself), so no separate persisted state is needed —
        unlike the taskbar/keyboard-hook recovery in lock_service.py.
        """
        BlockService._remove_hosts_block()
