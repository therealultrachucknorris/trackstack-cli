"""Campaign runner — batch send engine with genre filtering, dedup, and tracking."""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .client import AuthExpiredError, TrackStackClient, TrackStackError
from .models import Artist, SendResult, Track
from .tracking import (
    append_results,
    create_tracking_file,
    read_sent_names,
    update_summary,
)

console = Console()


@dataclass
class CampaignConfig:
    track_name: str  # Matched against workspace uploads by substring
    title: str  # Subject line for the submission
    template: str  # Message body — [NAME] gets replaced with artist first name
    genres: list[str]  # Genre value keys to include (e.g. TECH_HOUSE)
    skip_genres: list[str] = field(default_factory=list)  # Genre values to exclude
    target: int = 100
    tracking_file: str | None = None
    account: str = "oi"
    delay_min: float = 20.0  # Min seconds between sends (human-like)
    delay_max: float = 30.0  # Max seconds between sends (human-like)
    dry_run: bool = False


@dataclass
class CampaignStats:
    sent: int = 0
    skipped_genre: int = 0
    skipped_already_sent: int = 0
    skipped_closed: int = 0
    skipped_dedup: int = 0
    errors: int = 0
    results: list[SendResult] = field(default_factory=list)


async def resolve_track(client: TrackStackClient, track_name: str) -> Track | None:
    """Find a track by name substring in the workspace uploads."""
    tracks = await client.list_tracks()
    name_lower = track_name.lower()
    for track in tracks:
        if name_lower in track.display_title.lower():
            return track
    return None


def genre_matches(artist_genres: list[str], include: list[str], exclude: list[str]) -> bool:
    """Check if artist genres match campaign filters."""
    if not include:
        return True
    # Skip if artist has ANY genre in the exclude list
    if exclude and any(g in exclude for g in artist_genres):
        return False
    # Artist must have at least one genre in the include list
    return any(g in include for g in artist_genres)


async def run_campaign(client: TrackStackClient, config: CampaignConfig) -> CampaignStats:
    """Run a full campaign: discover artists, filter, send, track."""
    stats = CampaignStats()

    # Resolve track
    console.print(f"[bold]Resolving track:[/bold] {config.track_name}")
    track = await resolve_track(client, config.track_name)
    if not track:
        console.print(f"[red]Track not found:[/red] {config.track_name}")
        console.print("Available tracks:")
        tracks = await client.list_tracks()
        for t in tracks:
            console.print(f"  - {t.display_title}")
        return stats
    console.print(f"[green]Found:[/green] {track.display_title} (ID: {track.id[:12]}...)")

    # Load sent set from tracking file
    sent_names: set[str] = set()
    if config.tracking_file:
        path = Path(config.tracking_file).expanduser()
        if path.exists():
            sent_names = read_sent_names(config.tracking_file)
            console.print(f"[dim]Loaded {len(sent_names)} already-sent names from tracking file[/dim]")
        elif not config.dry_run:
            create_tracking_file(config.tracking_file, config.track_name, config.account, config.target)
            console.print(f"[dim]Created tracking file: {config.tracking_file}[/dim]")

    # Discover loop
    cursor: str | None = None
    batch_results: list[SendResult] = []
    row_number = len(sent_names) + 1

    console.print(f"\n[bold]Campaign: {config.title}[/bold]")
    console.print(f"Genres: {', '.join(config.genres) or 'any'}")
    if config.skip_genres:
        console.print(f"Skip genres: {', '.join(config.skip_genres)}")
    console.print(f"Target: {config.target} sends")
    if config.dry_run:
        console.print("[yellow]DRY RUN — no sends will be made[/yellow]")
    console.print()

    page = 0
    while stats.sent < config.target:
        page += 1
        console.print(f"[dim]Fetching page {page}...[/dim]")
        artists, next_cursor = await client.discover(
            genres=config.genres if config.genres else None,
            sort="newest",
            cursor=cursor,
        )

        if not artists:
            console.print("[yellow]No more artists found. End of results.[/yellow]")
            break

        for artist in artists:
            if stats.sent >= config.target:
                break

            # Dedup check
            if artist.name.lower() in sent_names:
                stats.skipped_dedup += 1
                continue

            # Genre filter
            if not genre_matches(artist.genres, config.genres, config.skip_genres):
                stats.skipped_genre += 1
                result = SendResult.skipped(artist.name, "Genre mismatch")
                batch_results.append(result)
                stats.results.append(result)
                continue

            if config.dry_run:
                console.print(f"  [cyan]Would send to:[/cyan] {artist.name} ({', '.join(artist.genres)})")
                stats.sent += 1
                sent_names.add(artist.name.lower())
                continue

            # Pre-send check
            try:
                can_send = await client.can_send(artist.id, [track.id])
            except TrackStackError as e:
                console.print(f"  [red]Error checking {artist.name}:[/red] {e}")
                stats.errors += 1
                continue

            if not can_send.can_send:
                if can_send.reason == "already_submitted":
                    stats.skipped_already_sent += 1
                    result = SendResult.skipped(artist.name, "Already sent")
                elif can_send.is_paused:
                    stats.skipped_closed += 1
                    result = SendResult.skipped(artist.name, "Inbox paused")
                elif can_send.is_private:
                    stats.skipped_closed += 1
                    result = SendResult.skipped(artist.name, "Inbox private")
                else:
                    stats.skipped_closed += 1
                    result = SendResult.skipped(artist.name, can_send.reason or "Cannot send")
                batch_results.append(result)
                stats.results.append(result)
                sent_names.add(artist.name.lower())
                console.print(f"  [yellow]Skipped:[/yellow] {artist.name} — {result.reason}")
                continue

            # Personalize message
            message = config.template.replace("[NAME]", artist.first_name)

            # Send
            try:
                result = await client.send(
                    inbox_id=artist.id,
                    track_ids=[track.id],
                    title=config.title,
                    message=message,
                )
                result.artist_name = artist.name
            except AuthExpiredError:
                console.print("[red]Auth expired. Run `trackstack-cli auth` to re-authenticate.[/red]")
                break
            except TrackStackError as e:
                console.print(f"  [red]Error sending to {artist.name}:[/red] {e}")
                result = SendResult.failed(artist.name, str(e))
                stats.errors += 1

            if result.success:
                stats.sent += 1
                console.print(f"  [green]Sent ({stats.sent}/{config.target}):[/green] {artist.name}")
            else:
                stats.errors += 1
                console.print(f"  [red]Failed:[/red] {artist.name} — {result.error}")

            batch_results.append(result)
            stats.results.append(result)
            sent_names.add(artist.name.lower())

            # Update tracking file every 5 sends
            if config.tracking_file and len(batch_results) >= 5:
                append_results(config.tracking_file, batch_results, row_number)
                row_number += len(batch_results)
                batch_results = []
                update_summary(
                    config.tracking_file,
                    stats.sent,
                    stats.skipped_genre,
                    stats.skipped_already_sent,
                    stats.skipped_closed,
                    config.target,
                )

            # Human-like delay between sends
            if config.delay_min > 0 and not config.dry_run:
                wait = random.uniform(config.delay_min, config.delay_max)
                console.print(f"  [dim]Waiting {wait:.0f}s...[/dim]")
                await asyncio.sleep(wait)

        cursor = next_cursor
        if not cursor:
            console.print("[yellow]Reached end of discover results.[/yellow]")
            break

    # Flush remaining results
    if config.tracking_file and batch_results:
        append_results(config.tracking_file, batch_results, row_number)
        update_summary(
            config.tracking_file,
            stats.sent,
            stats.skipped_genre,
            stats.skipped_already_sent,
            stats.skipped_closed,
            config.target,
        )

    # Print summary
    console.print()
    table = Table(title="Campaign Summary")
    table.add_column("Metric", style="bold")
    table.add_column("Count", justify="right")
    table.add_row("Sent", f"[green]{stats.sent}[/green]")
    table.add_row("Skipped (genre)", str(stats.skipped_genre))
    table.add_row("Skipped (already sent)", str(stats.skipped_already_sent))
    table.add_row("Skipped (closed/private)", str(stats.skipped_closed))
    table.add_row("Skipped (dedup from file)", str(stats.skipped_dedup))
    table.add_row("Errors", f"[red]{stats.errors}[/red]" if stats.errors else "0")
    table.add_row("Target remaining", str(max(0, config.target - stats.sent)))
    console.print(table)

    return stats
