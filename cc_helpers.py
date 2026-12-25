"""Pure utility functions — no Flask, no DB, no global state.
Safe to import from anywhere.
"""

import re
from pathlib import Path

# Regex patterns compiled once at module load — these run in tight loops when
# parsing pasted timestamp blocks, so avoiding per-call recompilation matters.
_FS_UNSAFE = re.compile(r'[^\w\s-]')
_FS_WHITESPACE = re.compile(r'\s+')
_TC_HMS = re.compile(r'^(\d+):(\d{1,2}):(\d{2})$')
_TC_MS = re.compile(r'^(\d+):(\d{2})$')
_TC_HOURS = re.compile(r'(\d+)\s*(?:hrs?|hours?|h)\b')
_TC_MINS = re.compile(r'(\d+)\s*(?:mins?|minutes?|m)\b')
_TC_SECS = re.compile(r'(\d+)\s*(?:secs?|seconds?|s)\b')
def sanitize_note(note: str) -> str:
    """Convert a clip note to a filesystem-safe string."""
    safe = _FS_UNSAFE.sub('', note).strip()
    safe = _FS_WHITESPACE.sub('_', safe)
    return safe or "clip"


def resolve_user_path(raw: str) -> Path:
    """Resolve a user-supplied path (strip wrapping quotes, expand ~, follow
    symlinks) and confirm it points to an existing file.
    Raises FileNotFoundError if the path doesn't resolve or isn't a regular file.
    Hardens subprocess/ffmpeg args against traversal even though we use shell=False."""
    cleaned = (raw or "").strip().strip("'\"")
    if not cleaned:
        raise FileNotFoundError("empty path")
    try:
        resolved = Path(cleaned).expanduser().resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as e:
        raise FileNotFoundError(str(e))
    if not resolved.is_file():
        raise FileNotFoundError(f"not a file: {cleaned}")
    return resolved


def seconds_to_hms(s: int) -> str:
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    return f"{h:02d}:{m:02d}:{sec:02d}"
