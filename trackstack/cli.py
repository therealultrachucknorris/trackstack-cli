"""CLI entry point — auth, discover, send, campaign, tracks, genres commands."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from .campaign import CampaignConfig, run_campaign
from .client import AuthExpiredError, TrackStackClient, TrackStackError

console = Console()

# Config paths
CONFIG_DIR = Path.home() / ".config" / "trackstack"
AUTH_FILE = CONFIG_DIR / "auth.toml"
ACCOUNTS_FILE = CONFIG_DIR / "accounts.toml"

# Default account — set your own IDs via accounts.toml
DEFAULT_ACCOUNT = {
    "user_id": "",
    "workspace_id": "",
    "sender_inbox_id": "",
}


def _load_toml(path: Path) -> dict:
    """Load a TOML file, supporting both tomli and tomllib."""
    if not path.exists():
        return {}
    text = path.read_text()
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib  # type: ignore[no-redef]
    return tomllib.loads(text)


def _save_toml(path: Path, data: dict) -> None:
    """Save a dict as TOML (simple key=value format)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for key, value in data.items():
        if isinstance(value, dict):
            lines.append(f"\n[{key}]")
            for k, v in value.items():
                lines.append(f'{k} = "{v}"')
        elif isinstance(value, str):
            lines.append(f'{key} = "{value}"')
        else:
            lines.append(f"{key} = {value}")
    path.write_text("\n".join(lines) + "\n")


def _load_auth() -> tuple[str, str]:
    """Load auth cookies from config. Exits if not found."""
    auth = _load_toml(AUTH_FILE)
    id_token = auth.get("id_token", "")
    identity_id = auth.get("identity_id", "")
    if not id_token or not identity_id:
        console.print("[red]Not authenticated. Run `trackstack-cli auth` first.[/red]")
        sys.exit(1)
    return id_token, identity_id


def _load_account(name: str = "oi") -> dict:
    """Load account config. Falls back to default Oi account."""
    accounts = _load_toml(ACCOUNTS_FILE)
    account = accounts.get(name, {})
    if not account:
        if name == "default" and DEFAULT_ACCOUNT.get("user_id"):
            return DEFAULT_ACCOUNT
        console.print(f"[red]Account '{name}' not found in {ACCOUNTS_FILE}[/red]")
        console.print("Run: trackstack-cli setup-account to configure your account IDs")
        sys.exit(1)
    return account


def _make_client(account_name: str = "oi") -> TrackStackClient:
    """Create an authenticated client."""
    id_token, identity_id = _load_auth()
    account = _load_account(account_name)
    return TrackStackClient(
        id_token=id_token,
        identity_id=identity_id,
        user_id=account["user_id"],
        workspace_id=account["workspace_id"],
        sender_inbox_id=account["sender_inbox_id"],
    )


# ── CLI Group ────────────────────────────────────────────────────────


@click.group()
def cli():
    """TrackStack CLI — send tracks to DJs via direct API."""
    pass


# ── Auth ─────────────────────────────────────────────────────────────


@cli.command()
def auth():
    """Save auth cookies from browser DevTools.

    To get your cookies:
    1. Open my.trackstack.app in Chrome
    2. Open DevTools (F12) → Application → Cookies
    3. Copy the values of trackstack_id_token and trackstack_identity_id
    """
    console.print("[bold]TrackStack Authentication[/bold]")
    console.print()
    console.print("Open my.trackstack.app → DevTools (F12) → Application → Cookies")
    console.print("Copy these two cookie values:\n")

    id_token = click.prompt("trackstack_id_token")
    identity_id = click.prompt("trackstack_identity_id")

    _save_toml(AUTH_FILE, {"id_token": id_token, "identity_id": identity_id})
    console.print(f"\n[green]Auth saved to {AUTH_FILE}[/green]")

    # Quick validation
    console.print("[dim]Validating...[/dim]")
    client = TrackStackClient(
        id_token=id_token,
        identity_id=identity_id,
        user_id="", workspace_id="", sender_inbox_id="",
    )

    async def _validate():
        async with client:
            genres = await client.list_genres()
            console.print(f"[green]Success! Connected. {len(genres)} genres available.[/green]")

    try:
        asyncio.run(_validate())
    except AuthExpiredError:
        console.print("[red]Auth validation failed — cookies may be expired. Try again with fresh cookies.[/red]")
    except Exception as e:
        console.print(f"[yellow]Validation warning: {e}[/yellow]")


# ── Discover ─────────────────────────────────────────────────────────


@cli.command()
@click.option("--genres", default="", help="Comma-separated genre values (e.g. TECH_HOUSE,HOUSE)")
@click.option("--skip-genres", default="", help="Comma-separated genre values to exclude")
@click.option("--sort", default="newest", help="Sort order: newest, trending, popular, rising")
@click.option("--limit", default=24, help="Max artists to return")
@click.option("--account", default="oi", help="Account to use")
@click.option("--json-output", "use_json", is_flag=True, help="Output as JSON (for pipeline consumption)")
@click.option("--output-file", default=None, help="Write JSON output to file instead of stdout")
def discover(genres: str, skip_genres: str, sort: str, limit: int, account: str, use_json: bool, output_file: str | None):
    """Discover artists on TrackStack."""
    genre_list = [g.strip() for g in genres.split(",") if g.strip()] if genres else []
    skip_list = [g.strip() for g in skip_genres.split(",") if g.strip()] if skip_genres else []

    async def _run():
        async with _make_client(account) as client:
            all_artists = []
            cursor = None
            while len(all_artists) < limit:
                take = min(24, limit - len(all_artists))
                artists, next_cursor = await client.discover(
                    genres=genre_list or None,
                    sort=sort,
                    take=take,
                    cursor=cursor,
                )
                # Apply skip-genres filter
                if skip_list:
                    artists = [a for a in artists if not any(g in skip_list for g in a.genres)]
                all_artists.extend(artists)
                cursor = next_cursor
                if not cursor or not artists:
                    break

            if use_json or output_file:
                import json
                data = [
                    {
                        "inboxId": a.id,
                        "name": a.name,
                        "genres": a.genres,
                        "country": a.country,
                        "instagramHandle": a.instagram_handle,
                        "spotifyArtistId": a.spotify_artist_id,
                        "verified": a.verified,
                        "totalSubmissions": a.total_submissions,
                    }
                    for a in all_artists
                ]
                json_str = json.dumps(data, indent=2)
                if output_file:
                    Path(output_file).expanduser().parent.mkdir(parents=True, exist_ok=True)
                    Path(output_file).expanduser().write_text(json_str)
                    console.print(f"[green]Wrote {len(data)} artists to {output_file}[/green]")
                else:
                    print(json_str)
            else:
                table = Table(title=f"Discover — {len(all_artists)} artists")
                table.add_column("#", style="dim", width=4)
                table.add_column("Name", style="bold")
                table.add_column("Genres")
                table.add_column("IG Handle", style="dim")
                table.add_column("Country")
                table.add_column("Inbox ID", style="dim")
                for i, a in enumerate(all_artists, 1):
                    table.add_row(
                        str(i),
                        a.name,
                        ", ".join(a.genres[:3]),
                        a.instagram_handle or "",
                        a.country or "",
                        a.id[:16] + "...",
                    )
                console.print(table)

    asyncio.run(_run())


# ── Tracks ───────────────────────────────────────────────────────────


@cli.command()
@click.option("--account", default="oi", help="Account to use")
def tracks(account: str):
    """List your uploaded tracks."""

    async def _run():
        async with _make_client(account) as client:
            track_list = await client.list_tracks()
            table = Table(title=f"Workspace Tracks — {len(track_list)} tracks")
            table.add_column("Name", style="bold")
            table.add_column("Genre")
            table.add_column("State")
            table.add_column("Track ID", style="dim")
            for t in track_list:
                table.add_row(
                    t.display_title,
                    t.genre_label or "",
                    t.state,
                    t.id[:16] + "...",
                )
            console.print(table)

    asyncio.run(_run())


# ── Genres ───────────────────────────────────────────────────────────


@cli.command()
def genres():
    """List all available genres with their API value keys."""

    async def _run():
        async with _make_client() as client:
            genre_list = await client.list_genres()
            table = Table(title=f"Genres — {len(genre_list)} available")
            table.add_column("Label", style="bold")
            table.add_column("Value (use in --genres)")
            for g in sorted(genre_list, key=lambda x: x.label):
                table.add_row(g.label, g.value)
            console.print(table)

    asyncio.run(_run())


# ── Send (single) ───────────────────────────────────────────────────


@cli.command()
@click.option("--inbox-id", required=True, help="Target artist's inbox ID")
@click.option("--track", required=True, help="Track name (matched by substring)")
@click.option("--title", required=True, help="Submission title/subject")
@click.option("--message", required=True, help="Message body ([NAME] replaced with artist name)")
@click.option("--account", default="oi", help="Account to use")
def send(inbox_id: str, track: str, title: str, message: str, account: str):
    """Send a track to a single artist."""

    async def _run():
        async with _make_client(account) as client:
            # Resolve track
            from .campaign import resolve_track

            track_obj = await resolve_track(client, track)
            if not track_obj:
                console.print(f"[red]Track not found: {track}[/red]")
                return

            # Get artist name
            profile = await client.get_profile(inbox_id)
            personalized = message.replace("[NAME]", profile.first_name)

            # Pre-send check
            can = await client.can_send(inbox_id, [track_obj.id])
            if not can.can_send:
                console.print(f"[yellow]Cannot send to {profile.name}: {can.reason}[/yellow]")
                if can.is_paused:
                    console.print(f"[dim]Paused: {can.paused_message}[/dim]")
                return

            # Send
            result = await client.send(
                inbox_id=inbox_id,
                track_ids=[track_obj.id],
                title=title,
                message=personalized,
            )
            if result.success:
                console.print(f"[green]Sent to {profile.name}! Submission ID: {result.submission_id}[/green]")
            else:
                console.print(f"[red]Failed: {result.error}[/red]")

    asyncio.run(_run())


# ── Campaign ─────────────────────────────────────────────────────────


@cli.command()
@click.option("--track", required=True, help="Track name (matched by substring)")
@click.option("--title", required=True, help="Submission title/subject")
@click.option("--template", required=True, help="Message template — [NAME] replaced per artist")
@click.option("--genres", default="", help="Comma-separated genre values to target (e.g. TECH_HOUSE,HOUSE)")
@click.option("--skip-genres", default="", help="Comma-separated genre values to skip")
@click.option("--target", default=100, help="Number of sends to target")
@click.option("--tracking-file", default=None, help="Path to markdown tracking file")
@click.option("--account", default="oi", help="Account to use")
@click.option("--delay-min", default=20.0, help="Min seconds between sends (default: 20)")
@click.option("--delay-max", default=30.0, help="Max seconds between sends (default: 30)")
@click.option("--dry-run", is_flag=True, help="Preview sends without actually sending")
def campaign(
    track: str,
    title: str,
    template: str,
    genres: str,
    skip_genres: str,
    target: int,
    tracking_file: str | None,
    account: str,
    delay_min: float,
    delay_max: float,
    dry_run: bool,
):
    """Run a batch send campaign to DJs matching genre filters."""
    genre_list = [g.strip() for g in genres.split(",") if g.strip()] if genres else []
    skip_list = [g.strip() for g in skip_genres.split(",") if g.strip()] if skip_genres else []

    config = CampaignConfig(
        track_name=track,
        title=title,
        template=template,
        genres=genre_list,
        skip_genres=skip_list,
        target=target,
        tracking_file=tracking_file,
        account=account,
        delay_min=delay_min,
        delay_max=delay_max,
        dry_run=dry_run,
    )

    async def _run():
        async with _make_client(account) as client:
            await run_campaign(client, config)

    asyncio.run(_run())


# ── Send Batch (from approved list file) ��────────────────────────────


@cli.command("send-batch")
@click.option("--approved-file", required=True, help="Path to APPROVED_LIST.json")
@click.option("--track", required=True, help="Track name (matched by substring)")
@click.option("--title", required=True, help="Submission title/subject")
@click.option("--template", required=True, help="Message template — [NAME] replaced per artist")
@click.option("--tracking-file", default=None, help="Path to markdown tracking file")
@click.option("--account", default="oi", help="Account to use")
@click.option("--delay-min", default=20.0, help="Min seconds between sends (default: 20)")
@click.option("--delay-max", default=30.0, help="Max seconds between sends (default: 30)")
@click.option("--dry-run", is_flag=True, help="Preview sends without actually sending")
def send_batch(
    approved_file: str,
    track: str,
    title: str,
    template: str,
    tracking_file: str | None,
    account: str,
    delay_min: float,
    delay_max: float,
    dry_run: bool,
):
    """Send tracks to a pre-approved list of DJs from a JSON file."""
    import json
    import random

    approved_path = Path(approved_file).expanduser()
    if not approved_path.exists():
        console.print(f"[red]Approved list not found: {approved_file}[/red]")
        return

    approved = json.loads(approved_path.read_text())
    console.print(f"[bold]Loaded {len(approved)} approved artists from {approved_file}[/bold]")

    async def _run():
        async with _make_client(account) as client:
            from .campaign import resolve_track
            from .models import SendResult
            from .tracking import append_results, create_tracking_file, read_sent_names, update_summary

            # Resolve track
            track_obj = await resolve_track(client, track)
            if not track_obj:
                console.print(f"[red]Track not found: {track}[/red]")
                return
            console.print(f"[green]Track:[/green] {track_obj.display_title}")

            # Load dedup set
            sent_names: set[str] = set()
            if tracking_file:
                tf_path = Path(tracking_file).expanduser()
                if tf_path.exists():
                    sent_names = read_sent_names(tracking_file)
                elif not dry_run:
                    create_tracking_file(tracking_file, track, account, len(approved))

            if dry_run:
                console.print("[yellow]DRY RUN — no sends will be made[/yellow]\n")

            sent = 0
            skipped = 0
            errors = 0
            batch_results = []
            row_number = len(sent_names) + 1

            for artist_data in approved:
                name = artist_data["name"]
                inbox_id = artist_data["inboxId"]

                if name.lower() in sent_names:
                    console.print(f"  [dim]Dedup skip: {name}[/dim]")
                    skipped += 1
                    continue

                if dry_run:
                    followers = artist_data.get("followers", "?")
                    console.print(f"  [cyan]Would send to:[/cyan] {name} ({followers} followers)")
                    sent += 1
                    continue

                # Pre-send check
                try:
                    can = await client.can_send(inbox_id, [track_obj.id])
                    if not can.can_send:
                        console.print(f"  [yellow]Skipped:[/yellow] {name} — {can.reason}")
                        result = SendResult.skipped(name, can.reason or "Cannot send")
                        batch_results.append(result)
                        skipped += 1
                        sent_names.add(name.lower())
                        continue
                except Exception as e:
                    console.print(f"  [red]Error checking {name}:[/red] {e}")
                    errors += 1
                    continue

                # Personalize and send
                first_name = name.split()[0] if " " in name else name
                message = template.replace("[NAME]", first_name)

                try:
                    result = await client.send(
                        inbox_id=inbox_id,
                        track_ids=[track_obj.id],
                        title=title,
                        message=message,
                    )
                    result.artist_name = name
                    if result.success:
                        sent += 1
                        console.print(f"  [green]Sent ({sent}/{len(approved)}):[/green] {name}")
                    else:
                        errors += 1
                        console.print(f"  [red]Failed:[/red] {name} — {result.error}")
                except AuthExpiredError:
                    console.print("[red]Auth expired. Run `trackstack-cli auth` to re-authenticate.[/red]")
                    break
                except Exception as e:
                    console.print(f"  [red]Error:[/red] {name} — {e}")
                    result = SendResult.failed(name, str(e))
                    errors += 1

                batch_results.append(result)
                sent_names.add(name.lower())

                # Update tracking file every 5 sends
                if tracking_file and len(batch_results) >= 5:
                    append_results(tracking_file, batch_results, row_number)
                    row_number += len(batch_results)
                    batch_results = []
                    update_summary(tracking_file, sent, 0, skipped, 0, len(approved))

                # Human-like delay
                if delay_min > 0 and not dry_run:
                    wait = random.uniform(delay_min, delay_max)
                    console.print(f"  [dim]Waiting {wait:.0f}s...[/dim]")
                    await asyncio.sleep(wait)

            # Flush remaining
            if tracking_file and batch_results:
                append_results(tracking_file, batch_results, row_number)
                update_summary(tracking_file, sent, 0, skipped, 0, len(approved))

            # Summary
            console.print()
            table = Table(title="Send Batch Summary")
            table.add_column("Metric", style="bold")
            table.add_column("Count", justify="right")
            table.add_row("Sent", f"[green]{sent}[/green]")
            table.add_row("Skipped", str(skipped))
            table.add_row("Errors", f"[red]{errors}[/red]" if errors else "0")
            console.print(table)

    asyncio.run(_run())


if __name__ == "__main__":
    cli()
