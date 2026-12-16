"""One owner-editable Markdown file per enabled workspace section."""

import hashlib
import os
import tempfile
from pathlib import Path

from .db import Database

MAX_BYTES = 12_000


def read(path: Path) -> dict:
    """An unreadable standard must not break the rest of the dashboard."""
    if path.parent.is_symlink() or path.is_symlink() or (path.exists() and not path.is_file()):
        return {"error": "Use a regular file in the workspace standards folder."}
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return {"error": "Shorten this file to 12,000 bytes or less in a text editor."}
        if b"\x00" in raw:
            return {"error": "Remove null characters in a text editor."}
        return {"text": raw.decode("utf-8"), "revision": hashlib.sha256(raw).hexdigest()}
    except FileNotFoundError:
        return {"text": "", "revision": ""}
    except (OSError, UnicodeError):
        return {"error": "Check file permissions and UTF-8 encoding in the standards folder."}


def save(db: Database, path: Path, text: str, revision: str):
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        raise ValueError("Enter a standard before saving.")
    text = text.strip() + "\n"
    content = text.encode("utf-8")
    if len(content) > MAX_BYTES:
        raise ValueError("Shorten the standard to 12,000 bytes or less.")
    # The workspace write lock serializes tabs and dashboard processes.
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM hidden_sections WHERE name=?", (path.stem,)).fetchone():
            raise ValueError("Enable this section before saving.")
        current = read(path)
        if "error" in current:
            raise ValueError(current["error"])
        if current["text"] == text:
            return
        if current["revision"] != revision:
            raise ValueError("This standard changed. Copy your edits, reload and compare before saving.")
        try:
            path.parent.mkdir(mode=0o700, exist_ok=True)
            pending = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
            try:
                with pending:
                    pending.write(content)
                os.replace(pending.name, path)
            finally:
                Path(pending.name).unlink(missing_ok=True)
        except OSError as exc:
            raise ValueError("Could not save the standard. Check workspace permissions and disk space.") from exc
