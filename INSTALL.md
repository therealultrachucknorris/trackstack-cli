# TrackStack CLI — Installation Guide

Send tracks to DJs on TrackStack.app via direct API. Includes follower verification, live dashboard, and human-like send timing.

## What's Included

```
trackstack-cli/
  trackstack/          Python CLI (the engine)
  dashboard.py         Live web dashboard
  config.example.toml  Account config template
  README.md            Full command reference
  INSTALL.md           This file
```

## Requirements

- Python 3.9+
- A TrackStack account (https://my.trackstack.app)
- Claude Code or Claude Desktop (for the skill + follower verification agents)
- Chrome browser (for auth token extraction)

## Installation (5 minutes)

### 1. Copy the CLI to your machine

Place the `trackstack-cli/` folder anywhere. Example:
```bash
# Recommended location
cp -r trackstack-cli ~/trackstack-cli
```

### 2. Install Python dependencies

```bash
cd ~/trackstack-cli
pip3 install httpx click rich tomli
```

Verify it works:
```bash
python3 -m trackstack --help
```

You should see: `auth`, `campaign`, `discover`, `genres`, `send`, `send-batch`, `tracks`.

### 3. Install the Claude Code skill

Copy the skill folder to your Claude skills directory:
```bash
cp -r skill/ ~/.claude/skills/trackstack-cli/
```

The skill will now appear as `/trackstack-cli` in Claude Code and Cowork.

**IMPORTANT:** Edit the SKILL.md and update the CLI path to wherever you placed it:
```
CLI="/path/to/your/trackstack-cli"
```

### 4. Authenticate with TrackStack

You must be logged into https://my.trackstack.app in Chrome.

```bash
cd ~/trackstack-cli
python3 -m trackstack auth
```

This will ask for two values from your browser cookies:
1. Open my.trackstack.app in Chrome
2. Press **F12** (DevTools) -> **Application** tab -> **Cookies** -> `my.trackstack.app`
3. Copy `trackstack_id_token` value -> paste when prompted
4. Copy `trackstack_identity_id` value -> paste when prompted

Auth is saved to `~/.config/trackstack/auth.toml`.

**Token expires every ~24 hours.** When you see "Auth expired", repeat steps 1-4.

### 5. Configure your account IDs

You need your TrackStack account IDs. To find them:
1. Open my.trackstack.app in Chrome
2. Open DevTools -> Network tab
3. Click around (go to Inbox, Discover, etc.)
4. Look at any request to the Lambda URL — your IDs are in the request headers and payloads:
   - `x-workspace-id` header = your workspaceId
   - `userId` in request body = your userId
   - `senderInboxId` in request body = your sender inbox ID

Create the accounts config:
```bash
mkdir -p ~/.config/trackstack
cat > ~/.config/trackstack/accounts.toml << 'EOF'
[myaccount]
user_id = "YOUR_USER_ID"
workspace_id = "YOUR_WORKSPACE_ID"
sender_inbox_id = "YOUR_SENDER_INBOX_ID"
EOF
```

### 6. Verify everything works

```bash
cd ~/trackstack-cli

# Should list your uploaded tracks
python3 -m trackstack tracks

# Should list 43 genres
python3 -m trackstack genres

# Should find DJs
python3 -m trackstack discover --genres TECH_HOUSE --limit 5
```

### 7. Start the dashboard

```bash
cd ~/trackstack-cli
python3 dashboard.py 3333
```

Open http://localhost:3333 in your browser. Shows all campaigns with real-time send progress.

## First Campaign

In Claude Code, just say:
> "Send [track name] to 50 tech house DJs with 5K+ followers"

Or run manually:
```bash
cd ~/trackstack-cli

# Dry run first (always!)
python3 -m trackstack campaign \
  --track "My Track" \
  --title "Artist - My Track (My Edit)" \
  --template "Hey [NAME], sending you My Track. Free to use, no strings. Cheers" \
  --genres "TECH_HOUSE,HOUSE" \
  --target 50 \
  --dry-run

# Real send
python3 -m trackstack campaign \
  --track "My Track" \
  --title "Artist - My Track (My Edit)" \
  --template "Hey [NAME], sending you My Track. Free to use, no strings. Cheers" \
  --genres "TECH_HOUSE,HOUSE" \
  --target 50 \
  --tracking-file ~/outreach/my_track_campaign.md
```

## Important Notes

- **Monthly limit:** TrackStack allows 300 sends per month per account
- **Human-like timing:** Default 20-30 second random delay between sends. Don't go below 15s.
- **Double-send protection:** The API automatically blocks duplicate sends. You cannot accidentally send the same track to the same DJ twice.
- **Follower verification:** When using the Claude skill, Haiku agents verify Instagram followers via web search before sending. This ensures only quality DJs receive your music.
