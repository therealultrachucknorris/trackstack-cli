"""Live dashboard for TrackStack campaign progress — shows pipeline lists + send progress."""

import json
import re
import sys
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from datetime import datetime

CLI_DIR = Path(__file__).parent
CAMPAIGNS_DIR = CLI_DIR / "campaigns"
TRACKING_DIR = Path.home() / "Desktop" / "Yaffa Records LOS" / "outreach"


def find_campaigns():
    """Find all campaign directories."""
    if not CAMPAIGNS_DIR.exists():
        return []
    return sorted([d.name for d in CAMPAIGNS_DIR.iterdir() if d.is_dir()])


def load_campaign_lists(campaign_name):
    """Load all 3 lists + config for a campaign."""
    camp_dir = CAMPAIGNS_DIR / campaign_name
    result = {"name": campaign_name, "raw": [], "enriched": [], "approved": [], "config": None}
    for key, fname in [("raw", "RAW_LIST.json"), ("enriched", "ENRICHED_LIST.json"), ("approved", "APPROVED_LIST.json"), ("config", "CONFIG.json")]:
        path = camp_dir / fname
        if path.exists():
            result[key] = json.loads(path.read_text())
    return result


def parse_tracking_file(path=None):
    """Parse a tracking file and return structured data."""
    if path:
        tf = Path(path).expanduser()
    else:
        # Find most recent tracking file
        tf = None
        if TRACKING_DIR.exists():
            for f in sorted(TRACKING_DIR.glob("trackstack_*.md"), key=lambda p: p.stat().st_mtime, reverse=True):
                tf = f
                break
    if not tf or not tf.exists():
        return {"sends": [], "skipped": [], "summary": {}, "totalSent": 0, "target": 0}

    text = tf.read_text()
    sends, skipped = [], []
    for match in re.finditer(r"\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*([\d-]*)\s*\|", text):
        num, artist, genre, status, date = match.groups()
        if num in ("#", "---"):
            continue
        entry = {"num": int(num), "artist": artist.strip(), "genre": genre.strip(), "status": status.strip(), "date": date.strip()}
        if entry["status"] == "Sent":
            sends.append(entry)
        elif "Skipped" in entry["status"] or "Error" in entry["status"]:
            skipped.append(entry)

    summary = {}
    for match in re.finditer(r"- (.+?):\s*(\d+)", text):
        summary[match.group(1).strip()] = int(match.group(2))

    return {
        "sends": sends,
        "skipped": skipped,
        "summary": summary,
        "totalSent": summary.get("Sent", len(sends)),
        "target": summary.get("Target remaining", 0) + summary.get("Sent", 0),
        "lastUpdated": datetime.now().isoformat(),
    }


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>TrackStack Campaign Dashboard</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, 'SF Pro', system-ui, sans-serif;
    background: #0a0a0a; color: #e0e0e0; min-height: 100vh; padding: 24px;
  }
  .header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 24px; }
  .header h1 { font-size: 24px; font-weight: 700; color: #fff; }
  .header h1 span { color: #f97316; }
  .live-dot { display: inline-block; width: 8px; height: 8px; background: #22c55e; border-radius: 50%; margin-right: 8px; animation: pulse 2s infinite; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:0.3} }
  .live-badge { font-size: 13px; color: #22c55e; display: flex; align-items: center; }

  /* Tabs */
  .tabs { display: flex; gap: 4px; margin-bottom: 24px; border-bottom: 1px solid #222; padding-bottom: 0; }
  .tab { padding: 10px 20px; cursor: pointer; color: #666; font-size: 14px; font-weight: 500; border-bottom: 2px solid transparent; transition: all 0.2s; }
  .tab:hover { color: #aaa; }
  .tab.active { color: #f97316; border-bottom-color: #f97316; }
  .tab .count { background: #222; color: #888; padding: 1px 8px; border-radius: 10px; margin-left: 6px; font-size: 12px; }
  .tab.active .count { background: #f97316; color: #000; }
  .tab-content { display: none; }
  .tab-content.active { display: block; }

  /* Stats */
  .stats-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-bottom: 24px; }
  .stat-card { background: #141414; border: 1px solid #222; border-radius: 10px; padding: 16px; }
  .stat-card .label { font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #555; margin-bottom: 6px; }
  .stat-card .value { font-size: 28px; font-weight: 700; color: #fff; }
  .stat-card .value.green { color: #22c55e; }
  .stat-card .value.orange { color: #f97316; }
  .stat-card .value.red { color: #ef4444; }
  .stat-card .value.blue { color: #3b82f6; }
  .stat-card .value.purple { color: #a855f7; }

  /* Progress */
  .progress-bar-bg { width: 100%; height: 20px; background: #1a1a1a; border-radius: 10px; overflow: hidden; border: 1px solid #222; margin-bottom: 8px; }
  .progress-bar-fill { height: 100%; background: linear-gradient(90deg, #f97316, #fb923c); border-radius: 10px; transition: width 0.8s ease; display: flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 600; color: #000; min-width: 30px; }
  .progress-label { display: flex; justify-content: space-between; font-size: 12px; color: #555; margin-bottom: 24px; }

  /* Tables */
  .list-table { width: 100%; border-collapse: collapse; }
  .list-table th { text-align: left; padding: 8px 12px; font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #555; border-bottom: 1px solid #222; position: sticky; top: 0; background: #0a0a0a; }
  .list-table td { padding: 8px 12px; font-size: 13px; border-bottom: 1px solid #141414; }
  .list-table tr:hover td { background: #111; }
  .list-table .followers { text-align: right; font-variant-numeric: tabular-nums; }
  .list-table .followers.high { color: #22c55e; font-weight: 600; }
  .list-table .followers.mid { color: #f97316; }
  .list-table .followers.low { color: #666; }
  .list-table .followers.unknown { color: #333; }
  .list-table .ig { color: #555; font-size: 12px; }
  .list-scroll { max-height: 500px; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #333 #0a0a0a; }

  /* Feed */
  .feed { max-height: 400px; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #333 #0a0a0a; }
  .feed-item { display: flex; align-items: center; padding: 10px 12px; border-bottom: 1px solid #141414; }
  .feed-item:hover { background: #111; }
  .feed-item .num { font-size: 11px; color: #333; width: 28px; flex-shrink: 0; }
  .feed-item .icon { width: 24px; height: 24px; border-radius: 50%; display: flex; align-items: center; justify-content: center; font-size: 12px; margin-right: 10px; flex-shrink: 0; }
  .feed-item .icon.sent { background: #052e16; color: #22c55e; }
  .feed-item .icon.skipped { background: #1c1917; color: #a8a29e; }
  .feed-item .icon.error { background: #2a0a0a; color: #ef4444; }
  .feed-item .name { font-weight: 500; flex: 1; }
  .feed-item .status { font-size: 11px; padding: 2px 8px; border-radius: 4px; margin-left: 8px; }
  .feed-item .status.sent { background: #052e16; color: #22c55e; }
  .feed-item .status.skipped { background: #1c1917; color: #a8a29e; }
  .feed-item .status.error { background: #2a0a0a; color: #ef4444; }

  .section-title { font-size: 16px; font-weight: 600; color: #888; margin-bottom: 12px; }
  .empty { color: #333; font-style: italic; padding: 24px; text-align: center; }
  .config-box { background: #111; border: 1px solid #1a1a1a; border-radius: 8px; padding: 16px; margin-bottom: 24px; }
  .config-box .config-label { font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #444; margin-bottom: 4px; }
  .config-box .config-value { font-size: 13px; color: #ccc; margin-bottom: 12px; line-height: 1.5; }
  .config-box .config-value:last-child { margin-bottom: 0; }
  .config-box .template { background: #0a0a0a; border: 1px solid #1a1a1a; border-radius: 6px; padding: 12px; font-family: monospace; font-size: 12px; color: #f97316; white-space: pre-wrap; line-height: 1.6; }
  .config-box .tags { display: flex; gap: 6px; flex-wrap: wrap; }
  .config-box .tag { background: #1a1a1a; border: 1px solid #222; border-radius: 4px; padding: 2px 8px; font-size: 11px; color: #888; }
</style>
</head>
<body>

<div class="header">
  <h1><span>TrackStack</span> Campaign Dashboard</h1>
  <div class="live-badge"><span class="live-dot"></span> Live</div>
</div>

<div class="tabs" id="tabs"></div>

<div id="content"></div>

<script>
let currentCampaign = null;
let currentView = 'pipeline';
let campaignData = null;
let sendData = null;

function fmt(n) { return n != null ? n.toLocaleString() : '—'; }
function followerClass(n) {
  if (n == null) return 'unknown';
  if (n >= 50000) return 'high';
  if (n >= 5000) return 'mid';
  return 'low';
}

async function loadData() {
  try {
    const [campResp, sendResp] = await Promise.all([
      fetch('/api/campaigns'),
      fetch('/api/status')
    ]);
    campaignData = await campResp.json();
    sendData = await sendResp.json();
    // Auto-select first campaign if none selected
    if (!currentCampaign && campaignData?.campaigns?.length) {
      currentCampaign = campaignData.campaigns[0].name;
    }
    render();
  } catch(e) { console.error(e); }
}

function render() {
  const tabs = document.getElementById('tabs');
  const content = document.getElementById('content');
  const campaigns = campaignData?.campaigns || [];

  // Campaign tabs (top level)
  tabs.innerHTML = campaigns.map(c => {
    const isActive = c.name === currentCampaign;
    const sent = c.approved?.length || 0;
    return `<div class="tab ${isActive ? 'active' : ''}" onclick="switchCampaign('${c.name}')">
      ${c.name} <span class="count">${sent}</span>
    </div>`;
  }).join('') || '<div class="tab active">No campaigns</div>';

  // Get current campaign data
  const camp = campaigns.find(c => c.name === currentCampaign) || { raw: [], enriched: [], approved: [] };

  // Sub-nav for views within the campaign
  const subNav = `<div class="tabs" style="margin-top:0; border-color:#1a1a1a;">
    <div class="tab ${currentView==='pipeline'?'active':''}" onclick="switchView('pipeline')">Pipeline</div>
    <div class="tab ${currentView==='approved'?'active':''}" onclick="switchView('approved')">Approved <span class="count">${camp.approved?.length||0}</span></div>
    <div class="tab ${currentView==='sends'?'active':''}" onclick="switchView('sends')">Sends <span class="count">${sendData?.totalSent||0}</span></div>
    <div class="tab ${currentView==='raw'?'active':''}" onclick="switchView('raw')">Raw <span class="count">${camp.raw?.length||0}</span></div>
  </div>`;

  const viewContainer = document.createElement('div');
  content.innerHTML = subNav + '<div id="viewContent"></div>';
  const vc = document.getElementById('viewContent');

  if (currentView === 'pipeline') renderPipeline(camp, vc);
  else if (currentView === 'approved') renderList(camp.approved || [], vc, true);
  else if (currentView === 'raw') renderList(camp.raw || [], vc, false);
  else if (currentView === 'sends') renderSends(vc);
}

function switchCampaign(name) { currentCampaign = name; currentView = 'pipeline'; render(); }
function switchView(view) { currentView = view; render(); }

function renderPipeline(lists, el) {
  const raw = lists.raw?.length || 0;
  const enriched = (lists.enriched || []).filter(a => a.followers != null).length;
  const approved = lists.approved?.length || 0;
  const sent = sendData?.totalSent || 0;
  const target = approved || sendData?.target || 0;
  const pct = target > 0 ? Math.round(sent/target*100) : 0;
  const cfg = lists.config || {};

  const configHtml = cfg.track ? `
    <div class="config-box">
      <div class="config-label">Track</div>
      <div class="config-value">${cfg.track || ''}</div>
      <div class="config-label">Message Template</div>
      <div class="config-value"><div class="template">${cfg.template || ''}</div></div>
      <div class="config-label">Genres</div>
      <div class="config-value"><div class="tags">${(cfg.genres||[]).map(g => '<span class="tag">'+g+'</span>').join('')}</div></div>
      <div class="config-label">Min Followers: ${fmt(cfg.minFollowers)} | Account: ${cfg.account || 'oi'}</div>
    </div>` : '';

  el.innerHTML = `
    ${configHtml}
    <div class="stats-grid">
      <div class="stat-card"><div class="label">Discovered</div><div class="value">${raw}</div></div>
      <div class="stat-card"><div class="label">Verified</div><div class="value purple">${enriched}</div></div>
      <div class="stat-card"><div class="label">Approved (5K+)</div><div class="value orange">${approved}</div></div>
      <div class="stat-card"><div class="label">Sent</div><div class="value green">${sent}</div></div>
      <div class="stat-card"><div class="label">Remaining</div><div class="value blue">${Math.max(0, target - sent)}</div></div>
    </div>
    <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:${pct}%">${pct}%</div></div>
    <div class="progress-label"><span>${sent} / ${target}</span><span>${target - sent > 0 ? '~' + Math.ceil((target-sent)*25/60) + ' min remaining' : 'Complete!'}</span></div>
    <div class="section-title">Top Approved DJs</div>
    <div class="list-scroll">
      <table class="list-table">
        <tr><th>#</th><th>Name</th><th>Instagram</th><th style="text-align:right">Followers</th></tr>
        ${(lists.approved || []).slice(0, 25).map((a, i) => `
          <tr>
            <td style="color:#333">${i+1}</td>
            <td>${a.name}</td>
            <td class="ig">${a.instagramHandle ? '@' + a.instagramHandle : ''}</td>
            <td class="followers ${followerClass(a.followers)}">${fmt(a.followers)}</td>
          </tr>
        `).join('')}
      </table>
    </div>
  `;
}

function renderList(list, el, showFollowers) {
  if (!list.length) { el.innerHTML = '<div class="empty">No data yet</div>'; return; }
  el.innerHTML = `
    <div class="list-scroll" style="max-height:600px">
      <table class="list-table">
        <tr><th>#</th><th>Name</th><th>Instagram</th><th>Country</th>${showFollowers ? '<th style="text-align:right">Followers</th>' : '<th>Genres</th>'}</tr>
        ${list.map((a, i) => `
          <tr>
            <td style="color:#333">${i+1}</td>
            <td>${a.name}</td>
            <td class="ig">${a.instagramHandle ? '@' + a.instagramHandle : ''}</td>
            <td>${a.country || ''}</td>
            ${showFollowers
              ? `<td class="followers ${followerClass(a.followers)}">${fmt(a.followers)}</td>`
              : `<td class="ig">${(a.genres || []).slice(0,3).join(', ')}</td>`}
          </tr>
        `).join('')}
      </table>
    </div>
  `;
}

function renderSends(el) {
  const d = sendData || {};
  const sent = d.totalSent || 0;
  const target = d.target || 0;
  const pct = target > 0 ? Math.round(sent/target*100) : 0;
  const allItems = [...(d.sends||[]), ...(d.skipped||[])].sort((a,b) => b.num - a.num);

  el.innerHTML = `
    <div class="stats-grid" style="grid-template-columns:repeat(4,1fr)">
      <div class="stat-card"><div class="label">Sent</div><div class="value green">${sent}</div></div>
      <div class="stat-card"><div class="label">Skipped</div><div class="value orange">${(d.skipped||[]).length}</div></div>
      <div class="stat-card"><div class="label">Errors</div><div class="value red">${d.summary?.Errors || 0}</div></div>
      <div class="stat-card"><div class="label">Remaining</div><div class="value blue">${Math.max(0, target-sent)}</div></div>
    </div>
    <div class="progress-bar-bg"><div class="progress-bar-fill" style="width:${pct}%">${pct}%</div></div>
    <div class="progress-label"><span>${sent} / ${target}</span><span></span></div>
    <div class="section-title">Activity Feed</div>
    <div class="feed">
      ${allItems.length ? allItems.slice(0,100).map(item => {
        const isSent = item.status === 'Sent';
        const isError = item.status.includes('Error');
        const cls = isSent ? 'sent' : isError ? 'error' : 'skipped';
        const icon = isSent ? '&#10003;' : isError ? '&#10007;' : '&#8212;';
        return `<div class="feed-item">
          <span class="num">#${item.num}</span>
          <span class="icon ${cls}">${icon}</span>
          <span class="name">${item.artist}</span>
          <span class="status ${cls}">${item.status}</span>
        </div>`;
      }).join('') : '<div class="empty">No sends yet</div>'}
    </div>
  `;
}

loadData();
setInterval(loadData, 3000);
</script>
</body>
</html>"""


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/status":
            data = parse_tracking_file()
            self._json_response(data)
        elif self.path == "/api/campaigns":
            campaigns = find_campaigns()
            result = {"campaigns": []}
            for name in campaigns:
                result["campaigns"].append(load_campaign_lists(name))
            self._json_response(result)
        elif self.path == "/" or self.path == "/index.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(DASHBOARD_HTML.encode())
        else:
            self.send_response(404)
            self.end_headers()

    def _json_response(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 3333
    server = HTTPServer(("127.0.0.1", port), DashboardHandler)
    print(f"Dashboard running at http://localhost:{port}")
    server.serve_forever()
