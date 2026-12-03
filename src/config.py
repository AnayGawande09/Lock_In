"""
Application Configuration and Theme Definitions for LockIn Welcome Screen.
"""

from pathlib import Path

APP_NAME = "LockIn"
APP_TAGLINE = "Ready to focus?"

# User Profile Configuration
DEFAULT_USERNAME = "User"
_current_user_name = None

def get_current_user_name() -> str:
    """
    Returns the configured user name.
    Checks runtime setting, then LOCKIN_USER_NAME env var, defaulting to 'User'.
    """
    global _current_user_name
    if _current_user_name:
        return _current_user_name
    import os
    env_name = os.getenv("LOCKIN_USER_NAME", "").strip()
    return env_name if env_name else DEFAULT_USERNAME

def set_current_user_name(name: str):
    """Sets runtime user name."""
    global _current_user_name
    _current_user_name = name.strip() if name else None


# Context-Aware Pop-Up Quiz Configuration
QUIZ_ENABLED = True
QUIZ_DEFAULT_INTERVAL_SECONDS = 15 * 60          # Normal production interval (15 minutes = 900 seconds)
QUIZ_INTERVAL_SECONDS = QUIZ_DEFAULT_INTERVAL_SECONDS  # Active quiz interval (900 seconds)
QUIZ_INITIAL_DELAY_SECONDS = QUIZ_INTERVAL_SECONDS
QUIZ_MIN_CONTEXT_CHARS = 120           # Minimum usable text floor
QUIZ_TARGET_CONTEXT_CHARS = 1500       # Target chars when expanding nearby PDF pages
QUIZ_CONTEXT_WINDOW_CHARS = 4000       # Max document context characters passed to generator
QUIZ_MAX_HISTORY = 25                  # Session history size for preventing repeated questions
QUIZ_IDLE_POLL_MS = 2000               # Retry delay (ms) when deferring quiz during active input

# Theme Soft Color Palettes
SOFT_PALETTES = {
    "dark": {
        "bg_main": "#181825",          # Soft deep slate background
        "bg_card": "#1E1E2E",          # Soft dark obsidian card background
        "bg_card_alt": "#2A2B3D",      # Slightly lighter card accent
        "text_title": "#CDD6F4",       # Soft warm white
        "text_sub": "#A6ADC8",         # Soft lavender gray
        "accent": "#CBA6F7",           # Soft pastel mauve/violet
        "accent_hover": "#B4BEFE",     # Soft lavender blue
        "accent_text": "#11111B",      # Dark text on accent button
        "timer_bg": "#11111B",         # Soft dark timer box
        "timer_text": "#F5E0DC",       # Soft pastel rose/peach timer text
        "border": "#313244",          # Subtle border
        "toggle_bg": "#313244",        # Soft toggle background
        "toggle_text": "#CDD6F4",      # Toggle text
    },
    "light": {
        "bg_main": "#F4F5F9",         # Soft light porcelain background
        "bg_card": "#FFFFFF",         # Pure soft white card
        "bg_card_alt": "#EAEFF7",     # Soft blue-tinted card accent
        "text_title": "#2D3748",      # Soft charcoal black
        "text_sub": "#718096",        # Muted slate gray
        "accent": "#6C5CE7",          # Soft vibrant violet
        "accent_hover": "#5B4DFF",    # Deeper soft violet hover
        "accent_text": "#FFFFFF",     # White text on accent button
        "timer_bg": "#EDF2F7",        # Soft light gray timer box
        "timer_text": "#2B6CB0",      # Soft deep blue timer text
        "border": "#E2E8F0",         # Soft crisp border
        "toggle_bg": "#E2E8F0",       # Light toggle background
        "toggle_text": "#2D3748",     # Toggle text
    }
}
