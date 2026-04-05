# TrackStack CLI

Send tracks to DJs on [TrackStack](https://my.trackstack.app) via direct API calls. No browser automation. Includes follower verification, live dashboard, and human-like send timing.

Built for music producers and labels who want to automate DJ promo outreach while maintaining quality control (follower-gated sending).

## Features

- **Direct API** — no browser needed for sends (captured from TrackStack's tRPC endpoints)
- **Follower verification** — Claude skill uses Haiku agents to web-search each DJ's Instagram follower count before sending
- **3-list pipeline** — Discover (RAW) → Verify followers (ENRICHED) → Filter & approve (APPROVED) → Send
- **Human-like timing** — 20-30 second random delays between sends
- **Double-send protection** — 3 layers: TrackStack API check + tracking file + in-memory dedup
- **Live dashboard** — real-time web dashboard at localhost:3333 with per-campaign tabs
- **Claude Code skill** — just say "send [track] to 100 tech house DJs with 5K+ followers"

## Quick Start

### 1. Install

```bash
pip3 install httpx click rich tomli
```

### 2. Authenticate

You must be logged into https://my.trackstack.app in Chrome.

```bash
python3 -m trackstack auth
```

Paste your `trackstack_id_token` and `trackstack_identity_id` from Chrome DevTools (F12 → Application → Cookies).

Token expires every ~24 hours. Re-run `auth` when you see "Auth expired".

### 3. Configure account IDs

Copy `config.example.toml` to `~/.config/trackstack/accounts.toml` and fill in your IDs. See the file comments for how to find them.

### 4. Verify

```bash
python3 -m trackstack tracks   # Should show your uploaded tracks
python3 -m trackstack genres   # Should show 43 genres
```

### 5. First campaign

```bash
# Dry run first (always!)
python3 -m trackstack campaign \
  --track "My Track" \
  --title "Artist - My Track (My Edit)" \
  --template "Hey [NAME], sending you My Track. Free to use, no strings. Cheers" \
  --genres "TECH_HOUSE,HOUSE" \
  --target 50 \
  --dry-run

# Real send (remove --dry-run)
python3 -m trackstack campaign \
  --track "My Track" \
  --title "Artist - My Track (My Edit)" \
  --template "Hey [NAME], sending you My Track. Free to use, no strings. Cheers" \
  --genres "TECH_HOUSE,HOUSE" \
  --target 50 \
  --tracking-file ~/outreach/my_campaign.md
```

## Commands

| Command | Description |
|---------|-------------|
| `auth` | Save auth cookies from browser |
| `tracks` | List your uploaded tracks |
| `genres` | List all 43 genre codes |
| `discover` | Find DJs by genre (supports `--json-output`) |
| `send` | Send to one specific DJ |
| `send-batch` | Send to a pre-approved list from JSON file |
| `campaign` | All-in-one discover + send |

## Claude Code Skill

Copy `skill/SKILL.md` to `~/.claude/skills/trackstack-cli/SKILL.md` to use the full pipeline:

```
/trackstack-cli send Bulletproof to 100 tech house DJs with 5K+ followers
```

The skill handles: discover → follower verification (Haiku agents) → approval → send.

## Dashboard

```bash
python3 dashboard.py 3333
```

Open http://localhost:3333 — shows all campaigns with real-time progress. Each campaign gets its own tab.

## Timing & Safety

- **20-30 second** random delay between sends (don't go below 15s)
- **300 sends/month** per TrackStack account
- **Double-send impossible** — API blocks duplicates automatically

## Genre Codes (common)

| Genre | Code |
|-------|------|
| Tech House | `TECH_HOUSE` |
| House | `HOUSE` |
| Deep House | `DEEP_HOUSE` |
| Disco | `DISCO` |
| Minimal Deep Tech | `MINIMAL_DEEP_TECH` |
| Afro House | `AFRO_HOUSE` |
| Indie Dance | `INDIE_DANCE` |

Run `python3 -m trackstack genres` for all 43.

## License

MIT
