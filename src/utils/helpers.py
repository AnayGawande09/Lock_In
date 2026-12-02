"""
Helper functions for formatting time, file sizes, and strings.
"""

import sys
from pathlib import Path


def get_app_base_dir() -> Path:
    """
    Returns the directory that local files (.env, lockin.db) should live
    next to: the executable's own folder when running as a PyInstaller
    build, or the project root when running from source. Using __file__
    directly for this breaks once frozen, since it then resolves inside
    the bundled _internal directory instead of next to the .exe.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent.parent


def format_hh_mm_ss(seconds: int) -> str:
    """
    Formats total seconds into HH:MM:SS string.
    Example: 1800 -> '00:30:00', 4500 -> '01:15:00'
    """
    if seconds < 0:
        seconds = 0
    hrs = seconds // 3600
    mins = (seconds % 3600) // 60
    secs = seconds % 60
    return f"{hrs:02d}:{mins:02d}:{secs:02d}"
