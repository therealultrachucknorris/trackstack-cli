---
name: trackstack-cli
description: "Send tracks to DJs on TrackStack via direct API with follower verification. 3-list pipeline: discover artists, verify followers via web search, approve list, then send. Use for DJ outreach campaigns. Triggers on: 'send to DJs', 'trackstack campaign', 'DJ outreach', 'promo blast', 'send [track] to artists'."
argument-hint: "[track name] to [count] [genre] DJs with [min] followers"
allowed-tools: [Bash, Read, Write, Glob, Grep, Agent, WebSearch, AskUserQuestion, TodoWrite]
---

# TrackStack CLI — DJ Outreach Pipeline

Automates sending tracks to DJs on TrackStack.app via direct API calls. No browser automation needed for sends. Uses a 3-list pipeline with follower verification to ensure only quality DJs receive your music.

---

## FIRST-TIME SETUP (run once)

### 1. Find the CLI directory

The CLI lives inside this skill package. After installing, locate it:

```bash
# The CLI should be at one of these locations:
# - ~/.claude/skills/trackstack-cli/cli/
# - Or wherever the user installed it
CLI_DIR="<path-to-trackstack-cli>"
```

**IMPORTANT:** On first run, detect the CLI location by searching:
```bash
find ~/.claude/skills/trackstack-cli -name "cli.py" -path "*/trackstack/*" 2>/dev/null
# Or check common locations
ls ~/Desktop/*/trackstack-cli/trackstack/cli.py 2>/dev/null
ls ~/*/trackstack-cli/trackstack/cli.py 2>/dev/null
```

Store the found path as `$CLI` for all subsequent commands.

### 2. Install dependencies

```bash
cd "$CLI" && pip3 install httpx click rich tomli 2>&1 | tail -3
```

### 3. Authenticate with TrackStack

The user MUST be logged into https://my.trackstack.app in their browser.

**Auto-fetch attempt (if Chrome MCP tools available):**
1. Navigate to `https://my.trackstack.app/discover` via Chrome MCP
2. Run JS: `document.cookie.includes('trackstack_id_token')` to verify login
3. Chrome security filters block JWT extraction from tool output
4. Fall back to manual paste (see below)

**Manual auth (always works):**
Tell the user:
> "Open my.trackstack.app in Chrome. Press F12 → Application → Cookies → my.trackstack.app.
> Copy the value of `trackstack_id_token` and paste it here."

Then save to auth config:
```bash
mkdir -p ~/.config/trackstack
```
Write `~/.config/trackstack/auth.toml`:
```toml
id_token = "<pasted JWT value>"
identity_id = "<pasted identity value or ask user>"
```

**Verify auth works:**
```bash
cd "$CLI" && python3 -m trackstack tracks
```
If this shows tracks, auth is good. If "Auth expired", re-do the cookie paste.

### 4. Configure account IDs

The user needs their TrackStack account IDs. These can be found by inspecting network requests in DevTools while using TrackStack, or from their existing config.

Write `~/.config/trackstack/accounts.toml`:
```toml
[oi]
user_id = "<user's userId from TrackStack>"
workspace_id = "<user's workspaceId>"
sender_inbox_id = "<user's sender inboxId>"
```

**To find these IDs:** Use Chrome MCP tools to navigate to TrackStack, then capture a network request via `read_network_requests` — the IDs appear in request payloads.

### 5. Start the live dashboard

```bash
cd "$CLI" && python3 dashboard.py 3333 &
```
Open http://localhost:3333 — shows all campaigns with Pipeline, Approved List, Send Progress, and Raw List tabs. Each campaign gets its own tab. Auto-refreshes every 3 seconds.

---

## PIPELINE OVERVIEW

```
RAW_LIST.json       -> All DJs matching genre from TrackStack discover
ENRICHED_LIST.json  -> Same list + verified follower counts (via web search)
APPROVED_LIST.json  -> Only DJs above min follower threshold -> SEND
```

Lists stored in: `$CLI/campaigns/<campaign-name>/`

---

## MODEL TIERING

| Step | Model | How |
|------|-------|-----|
| Plan campaign | Opus | Only for strategy/creative decisions |
| Discover (CLI bash) | Current model | Just a bash command |
| Enrich followers | **Haiku agents** | `Agent(model="haiku")` -- cheap web searches |
| Compile approved list | Current model | Filter + format JSON |
| Send (CLI bash) | Current model | Just a bash command with delays |

---

## STEP-BY-STEP WORKFLOW

### Step 0: Check Auth

```bash
cd "$CLI" && python3 -m trackstack tracks
```

If "Auth expired" -> guide user through token refresh (see Setup step 3).
Token lasts ~24 hours. The `identity_id` rarely changes.

### Step 1: Gather Campaign Details

Ask the user (or parse from their message):
- **Track name** -- run `python3 -m trackstack tracks` to show options
- **Title** -- subject line for the submission
- **Message template** -- must include `[NAME]` placeholder
- **Target genres** -- run `python3 -m trackstack genres` for all 43 options
- **Skip genres** -- genres to exclude
- **Min followers** -- default 5,000
- **Target send count**
- **Tracking file path**
- **Account** -- default "oi"

### Step 2: Discover (CLI)

```bash
CAMPAIGN="$CLI/campaigns/<campaign-name>"
mkdir -p "$CAMPAIGN"

cd "$CLI" && python3 -m trackstack discover \
  --genres "TECH_HOUSE,HOUSE" \
  --skip-genres "BASS_HOUSE,PROGRESSIVE_HOUSE" \
  --limit 300 \
  --output-file "$CAMPAIGN/RAW_LIST.json"
```

Save a CONFIG.json alongside:
```python
{"track": "...", "template": "...", "genres": [...], "minFollowers": 5000, ...}
```

### Step 3: Enrich Followers (Haiku Agents)

Read RAW_LIST.json. Split into batches of 50. **Copy ALL fields from the raw data into each batch** — especially `name`, `inboxId`, `instagramHandle`, `country`, and `spotifyArtistId`. Do NOT strip fields. The batch files should be slices of the raw list, not reconstructed objects.

Example batch prep (Python):
```python
import json
data = json.load(open('campaigns/<name>/RAW_LIST.json'))
for i in range(0, len(data), 50):
    batch = data[i:i+50]  # Keep ALL fields as-is
    with open(f'campaigns/<name>/batch_{i//50 + 1}.json', 'w') as f:
        json.dump(batch, f, indent=2)
```

For each batch, launch a Haiku agent with this EXACT prompt template:

```
Agent(
  model="haiku",
  run_in_background=true,
  prompt="""Look up Instagram follower counts for DJs. Read <batch_file>.

RULES — FOLLOW EXACTLY:
1. Each artist has an instagramHandle from TrackStack. This is their REAL, VERIFIED handle.
2. For each artist WITH a handle: WebSearch "instagram.com/[EXACT_HANDLE]" (e.g. "instagram.com/guru_ofc")
3. From the search results, ONLY accept follower counts that reference the EXACT handle.
   - If the result shows a DIFFERENT handle (e.g. you searched guru_ofc but found guruofc_), set followers to null.
   - If the result shows a different person/country than expected, set followers to null.
4. Each artist also has a country code (e.g. "IT" for Italy, "BR" for Brazil). If the Instagram profile
   clearly belongs to someone in a DIFFERENT country, set followers to null — it's the wrong person.
5. For artists WITHOUT a handle (null): search "[name] DJ Instagram followers" but mark confidence as LOW.
   Only accept if the result clearly matches a DJ/producer, not a random person with the same name.
6. When in doubt, set followers to null. False negatives are fine. False positives waste sends.

Write ALL results to <enriched_file>.json as:
[{"name": "...", "inboxId": "...", "instagramHandle": "...", "country": "...", "followers": 12500}, ...]
Set followers to null if not found or uncertain. Include ALL artists from the batch."""
)
```

Launch all batches in parallel (6 agents for 300 artists). Wait for all to complete.

After all agents finish:
1. Merge all enriched batch files into ENRICHED_LIST.json
2. Dedup by inboxId (keep highest follower count if duplicates)
3. Remove obvious data errors (followers > 5M for a DJ is likely wrong)

### Step 4: Compile Approved List

Filter ENRICHED_LIST by min_followers:
- Keep artists where `followers >= min_followers`
- Skip null followers (unverified)
- Sort by followers descending
- Write to `$CAMPAIGN/APPROVED_LIST.json`

Show summary to user with full ranked list. Always ask for approval.

### Step 5: User Approval

**NEVER SEND WITHOUT EXPLICIT USER APPROVAL.**

Wait for "yes", "go", "send", or "approved". User may edit the list first.

### Step 6: Send (CLI)

```bash
cd "$CLI" && python3 -m trackstack send-batch \
  --approved-file "$CAMPAIGN/APPROVED_LIST.json" \
  --track "<track-name>" \
  --title "<title>" \
  --template "<template with [NAME]>" \
  --tracking-file "<path>" \
  --delay-min 20 --delay-max 30
```

Run in background for campaigns over ~20 DJs (will timeout otherwise):
```bash
# Run in background with timeout
cd "$CLI" && python3 -m trackstack send-batch ... 2>&1
```

Dashboard at http://localhost:3333 shows live progress.

**Human-like timing:** 20-30 second random delay between sends. Do NOT reduce below 15s.

### Double-Send Protection (3 layers)

1. **TrackStack API** -- `canSendTracks` called before every send. Blocks duplicates automatically.
2. **Tracking file** -- reads previously sent names and skips them.
3. **In-memory set** -- prevents duplicates within the same run.

---

## SENDING A DIFFERENT TRACK

Just change `--track`, `--title`, and `--template`. Track matched by substring.

```bash
python3 -m trackstack tracks  # Show available tracks
```

Each campaign gets its own directory and tracking file. Examples:
- `campaigns/italove-disco/` with `trackstack_italove_disco.md`
- `campaigns/bulletproof-techhouse/` with `trackstack_bulletproof.md`
- `campaigns/arabian-nights-house/` with `trackstack_arabian_nights.md`

---

## WHAT I NEED FROM YOU

### Before First Use
- Be logged into my.trackstack.app in Chrome
- Paste your `trackstack_id_token` cookie value (I'll guide you)
- Your account IDs (userId, workspaceId, senderInboxId)

### When Token Expires (~every 24 hours)
- I detect 401 errors automatically
- Open my.trackstack.app -> F12 -> Application -> Cookies
- Copy `trackstack_id_token` -> paste here

### For Each Campaign
- Track name (I'll show your uploads)
- Message template with [NAME] placeholder
- Target genres
- DJ count and min follower threshold
- Approval before any sends happen

---

## CLI COMMANDS REFERENCE

```bash
python3 -m trackstack auth          # Save auth cookies
python3 -m trackstack tracks        # List uploaded tracks
python3 -m trackstack genres        # List all 43 genre codes
python3 -m trackstack discover      # Find DJs (--json-output for pipeline)
python3 -m trackstack send          # Send to one DJ
python3 -m trackstack send-batch    # Send to approved list from JSON file
python3 -m trackstack campaign      # All-in-one discover+send (no follower filter)
```

---

## GENRE CODES (common)

| Label | Code |
|-------|------|
| Tech House | TECH_HOUSE |
| House | HOUSE |
| Deep House | DEEP_HOUSE |
| Disco | DISCO |
| Minimal Deep Tech | MINIMAL_DEEP_TECH |
| Afro House | AFRO_HOUSE |
| Indie Dance | INDIE_DANCE |
| Nu Disco | NU_DISCO |
| Funky House | FUNKY_HOUSE |
| Jackin House | JACKIN_HOUSE |

Full list: `python3 -m trackstack genres`

---

## TROUBLESHOOTING

| Issue | Fix |
|-------|-----|
| Auth expired (401) | Paste fresh `trackstack_id_token` from browser cookies |
| Track not found | Run `tracks` command -- match is by substring |
| Rate limited | Increase `--delay-min` / `--delay-max` |
| Monthly limit | TrackStack allows 300 sends/month per account |
| Data errors in follower counts | Filter out followers > 5M (likely wrong for DJs) |
| Dashboard not updating | Restart: `pkill -f dashboard.py; python3 dashboard.py 3333 &` |
| genres works but tracks fails | genres is public (no auth needed) -- always test with tracks |
