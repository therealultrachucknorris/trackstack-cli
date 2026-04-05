"""Markdown tracking file reader/writer for campaign progress."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from .models import SendResult


def read_sent_names(filepath: str | Path) -> set[str]:
    """Read a tracking file and return set of already-sent artist names (lowercased)."""
    path = Path(filepath).expanduser()
    if not path.exists():
        return set()

    text = path.read_text()
    names: set[str] = set()

    # Parse "Quick Reference (Already Sent)" section — comma-separated names
    quick_ref_match = re.search(
        r"## Quick Reference \(Already Sent\)\s*\n(.+?)(?:\n##|\Z)",
        text,
        re.DOTALL,
    )
    if quick_ref_match:
        line = quick_ref_match.group(1).strip()
        for name in line.split(","):
            name = name.strip()
            if name:
                names.add(name.lower())

    # Also parse the send log table for "Sent" status rows
    for match in re.finditer(r"\|\s*\d+\s*\|\s*(.+?)\s*\|\s*.*?\s*\|\s*Sent\s*\|", text):
        names.add(match.group(1).strip().lower())

    return names


def create_tracking_file(
    filepath: str | Path,
    campaign_name: str,
    account: str,
    target: int,
) -> None:
    """Create a new tracking file with headers."""
    path = Path(filepath).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    content = f"""# Campaign: {campaign_name} | Account: {account} | Target: {target}

## Send Log
| # | Artist | Genre | Status | Date |
|---|--------|-------|--------|------|

## Quick Reference (Already Sent)


## Summary
- Sent: 0
- Skipped (genre): 0
- Skipped (already sent): 0
- Skipped (closed inbox): 0
- Target remaining: {target}
"""
    path.write_text(content)


def append_results(
    filepath: str | Path,
    results: list[SendResult],
    start_number: int,
) -> None:
    """Append send results to the tracking file."""
    path = Path(filepath).expanduser()
    if not path.exists():
        return

    text = path.read_text()
    today = date.today().isoformat()

    # Build new rows
    rows = []
    for i, result in enumerate(results):
        num = start_number + i
        if result.success:
            status = "Sent"
        elif result.reason:
            status = f"Skipped - {result.reason}"
        else:
            status = f"Error - {result.error or 'unknown'}"
        genre = ""  # Genre info not always available in result
        rows.append(f"| {num} | {result.artist_name} | {genre} | {status} | {today} |")

    new_rows = "\n".join(rows)

    # Insert rows before the empty line after the table header
    # Find the end of the send log table
    table_end = re.search(r"(\|---\|.*?\|.*?\|.*?\|.*?\|)\n", text)
    if table_end:
        insert_pos = table_end.end()
        # Find existing rows (skip to the last table row)
        remaining = text[insert_pos:]
        last_row_end = insert_pos
        for m in re.finditer(r"\|.*?\|.*?\|.*?\|.*?\|.*?\|\n", remaining):
            last_row_end = insert_pos + m.end()
        text = text[:last_row_end] + new_rows + "\n" + text[last_row_end:]

    # Update quick reference
    sent_names = [r.artist_name for r in results if r.success]
    if sent_names:
        qr_match = re.search(r"(## Quick Reference \(Already Sent\)\s*\n)(.*?)(?=\n##|\Z)", text, re.DOTALL)
        if qr_match:
            existing = qr_match.group(2).strip()
            if existing:
                updated = existing + ", " + ", ".join(sent_names)
            else:
                updated = ", ".join(sent_names)
            text = text[: qr_match.start(2)] + updated + "\n" + text[qr_match.end(2) :]

    path.write_text(text)


def update_summary(
    filepath: str | Path,
    sent: int,
    skipped_genre: int,
    skipped_already: int,
    skipped_closed: int,
    target: int,
) -> None:
    """Update the summary section of the tracking file."""
    path = Path(filepath).expanduser()
    if not path.exists():
        return

    text = path.read_text()
    remaining = max(0, target - sent)

    summary = f"""## Summary
- Sent: {sent}
- Skipped (genre): {skipped_genre}
- Skipped (already sent): {skipped_already}
- Skipped (closed inbox): {skipped_closed}
- Target remaining: {remaining}
"""

    # Replace existing summary section
    summary_match = re.search(r"## Summary\n.*", text, re.DOTALL)
    if summary_match:
        text = text[: summary_match.start()] + summary
    else:
        text += "\n" + summary

    path.write_text(text)
