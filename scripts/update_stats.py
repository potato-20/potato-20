#!/usr/bin/env python3
"""Refresh the live parts of the profile README from GitHub data.

- assets/stats.svg           contributions (last year), repos touched, upstream PRs, merged
- assets/activity_chart.svg  contributions per day over the last CHART_DAYS days
- README.md                  upstream-PR summary line, PR states in the table, new
                             upstream PRs added to the table, image cache-busters

Run daily by .github/workflows/stats.yml. Needs GITHUB_TOKEN (or GH_TOKEN).
Standard library only.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import math
import os
import re
import sys
import urllib.request
from pathlib import Path

USER = "potato-20"
ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
STATS_SVG = ROOT / "assets" / "stats.svg"
CHART_SVG = ROOT / "assets" / "activity_chart.svg"
CHART_DAYS = 92

# PRs in repos owned by these accounts are not upstream contributions.
EXCLUDE_OWNERS = {"potato-20", "pt-tool", "cyberclub-backend"}
# Closed PRs whose change was merged upstream through a maintainer's PR.
CREDITED_MERGED = {"testssl/testssl.sh#3060"}
# Short names for the stats card, in display order. Other repos use their name.
SHORT_NAMES = {
    "ReversecLabs/drozer": "drozer",
    "MobSF/Mobile-Security-Framework-MobSF": "MobSF",
    "projectdiscovery/nuclei-templates": "nuclei",
    "nmap/nmap": "nmap",
    "sqlmapproject/sqlmap": "sqlmap",
    "NationalSecurityAgency/ghidra": "ghidra",
    "prowler-cloud/prowler": "prowler",
    "testssl/testssl.sh": "testssl",
    "coreruleset/coreruleset": "CRS",
    "SigmaHQ/sigma": "Sigma",
    "sensepost/objection": "objection",
}
STATE_CELL = {"merged": "**merged ✓**", "open": "open", "closed": "closed"}
STATE_RANK = {"merged": 0, "open": 1, "closed": 2}

PROFILE_Q = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositoriesContributedTo(first: 1, includeUserRepositories: true,
      contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, PULL_REQUEST_REVIEW, REPOSITORY]) {
      totalCount
    }
  }
}"""

PRS_Q = """
query($q: String!, $after: String) {
  search(query: $q, type: ISSUE, first: 100, after: $after) {
    pageInfo { hasNextPage endCursor }
    nodes {
      ... on PullRequest {
        number title url state merged
        repository { nameWithOwner owner { login } }
      }
    }
  }
}"""


def graphql(query: str, **variables) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("GITHUB_TOKEN is not set")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "profile-stats",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = json.load(resp)
    if body.get("errors"):
        sys.exit(f"GraphQL error: {body['errors']}")
    return body["data"]


def upstream_prs() -> list[dict]:
    prs, after = [], None
    while True:
        page = graphql(PRS_Q, q=f"author:{USER} is:pr", after=after)["search"]
        for node in page["nodes"]:
            if not node:
                continue
            repo = node["repository"]
            if repo["owner"]["login"].lower() in EXCLUDE_OWNERS:
                continue
            key = f"{repo['nameWithOwner']}#{node['number']}"
            merged = node["merged"] or key in CREDITED_MERGED
            prs.append({
                "repo": repo["nameWithOwner"],
                "number": node["number"],
                "title": node["title"],
                "url": node["url"],
                "state": "merged" if merged else node["state"].lower(),
            })
        if not page["pageInfo"]["hasNextPage"]:
            return prs
        after = page["pageInfo"]["endCursor"]


def project_names(prs: list[dict]) -> list[str]:
    repos = {p["repo"] for p in prs}
    known = [name for repo, name in SHORT_NAMES.items() if repo in repos]
    others = sorted(r.split("/")[1] for r in repos if r not in SHORT_NAMES)
    return known + others


# ---------------------------------------------------------------- stats card

def render_stats(contributions: int, repos: int, total: int, merged: int, names: list[str]) -> str:
    tiles = [
        (f"{contributions:,}", "contributions &#183; 1y"),
        (str(repos), "repos touched"),
        (str(total), "upstream PRs"),
        (str(merged), "merged &#10003;"),
    ]
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 216" width="100%" role="img" aria-label="stats">',
        "<style>text{font-family:ui-monospace,SFMono-Regular,Consolas,'Liberation Mono',monospace;}"
        ".tile{opacity:0;transform:scale(.92);transform-box:fill-box;transform-origin:center;"
        "animation:pop .55s cubic-bezier(.2,.8,.2,1) forwards;}@keyframes pop{to{opacity:1;transform:scale(1);}}"
        ".cur{animation:blink 1.05s step-end infinite;}@keyframes blink{50%{opacity:0;}}</style>",
        '<rect x="0" y="0" width="760" height="216" rx="12" fill="#0d1117" stroke="#30363d"/>',
        '<rect x="0" y="0" width="760" height="30" rx="12" fill="#161b22"/><rect x="0" y="18" width="760" height="12" fill="#161b22"/>',
        '<circle cx="20" cy="15" r="5" fill="#ff5f57"/><circle cx="38" cy="15" r="5" fill="#febc2e"/><circle cx="56" cy="15" r="5" fill="#28c840"/>',
        '<text x="70" y="20" font-size="12" fill="#8b949e" xml:space="preserve"><tspan fill="#00ff41">stats</tspan>  ::  potato-20@kali</text>',
    ]
    for i, (value, label) in enumerate(tiles):
        x = 20 + i * 184
        cx = x + 84
        out.append(
            f'<g class="tile" style="animation-delay:{0.10 + i * 0.12:.2f}s">'
            f'<rect x="{x}" y="46" width="168" height="86" rx="9" fill="#161b22" stroke="#30363d"/>\n'
            f'<text x="{cx}" y="96" font-size="34" font-weight="bold" text-anchor="middle" fill="#00ff41">{value}</text>\n'
            f'<text x="{cx}" y="118" font-size="11" text-anchor="middle" fill="#8b949e">{label}</text></g>'
        )

    # The project line fits about 108 monospace characters at this size.
    shown, extra = names, 0
    for k in range(len(names), -1, -1):
        shown, extra = names[:k], len(names) - k
        text = "upstream  " + " · ".join(shown) + (f" · +{extra} more" if extra else "")
        if len(text) <= 108:
            break
    sep = '<tspan fill="#6e7681"> &#183; </tspan>'
    parts = [f'<tspan fill="#00E5FF">{html.escape(n)}</tspan>' for n in shown]
    if extra:
        parts.append(f'<tspan fill="#6e7681">+{extra} more</tspan>')
    out.append(
        '<text x="20" y="172" font-size="11" xml:space="preserve"><tspan fill="#6e7681">upstream  </tspan>'
        + sep.join(parts) + "</text>"
    )
    out.append(
        '<text x="20" y="200" font-size="12.5" xml:space="preserve"><tspan fill="#00ff41">potato-20@kali</tspan>'
        '<tspan fill="#8b949e">:</tspan><tspan fill="#00E5FF">~</tspan><tspan fill="#8b949e">$ </tspan>'
        '<tspan fill="#c9d1d9">git stat --summary</tspan><tspan class="cur" fill="#00ff41"> &#9611;</tspan></text>'
    )
    out.append("</svg>")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------ activity chart

X0, X1, Y0, YTOP = 62.0, 740.0, 162.0, 16.0


def render_chart(days: list[tuple[dt.date, int]]) -> str:
    n = len(days)
    values = [v for _, v in days]
    step = max(1, math.ceil(max(values + [1]) / 5))
    top = step * 5

    def x(i: int) -> float:
        return X0 + i * (X1 - X0) / (n - 1)

    def y(v: int) -> float:
        return Y0 - v / top * (Y0 - YTOP)

    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 760 210" width="100%" role="img" aria-label="contribution activity chart">',
        "<defs>",
        '  <linearGradient id="ag" x1="0" y1="0" x2="0" y2="1">',
        '    <stop offset="0%" stop-color="#00ff41" stop-opacity="0.20"/>',
        '    <stop offset="100%" stop-color="#00ff41" stop-opacity="0.02"/>',
        "  </linearGradient>",
        "</defs>",
        '<style>text{font-family:ui-monospace,SFMono-Regular,Consolas,"Liberation Mono",monospace;fill:#8b949e;}</style>',
    ]
    for t in range(6):
        gy = Y0 - t * (Y0 - YTOP) / 5
        out.append(f'<line x1="62" y1="{gy:.1f}" x2="740" y2="{gy:.1f}" stroke="#21262d" stroke-width="1"/>')
        out.append(f'<text x="56" y="{gy + 4:.1f}" font-size="10" text-anchor="end">{t * step}</text>')

    starts = [i for i in range(1, n) if days[i][0].day == 1]
    for i in starts:
        out.append(f'<line x1="{x(i):.1f}" y1="16" x2="{x(i):.1f}" y2="162" stroke="#30363d" stroke-width="1" stroke-dasharray="3,3"/>')

    pts = " ".join(f"{x(i):.1f},{y(v):.1f}" for i, v in enumerate(values))
    out.append(f'<path d="M {X0:.1f},{Y0:.0f} L {pts.replace(" ", " L ")} L {X1:.1f},{Y0:.0f} Z" fill="url(#ag)"/>')
    out.append(f'<polyline points="{pts}" fill="none" stroke="#00ff41" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>')
    for i, v in enumerate(values):
        if v:
            out.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="2.5" fill="#00ff41"/>')
    out.append('<line x1="62" y1="162" x2="740" y2="162" stroke="#30363d" stroke-width="1"/>')
    out.append('<line x1="62" y1="16" x2="62" y2="162" stroke="#30363d" stroke-width="1"/>')

    need_year = True
    for s, e in zip([0] + starts, starts + [n - 1]):
        if x(e) - x(s) < 28:
            continue
        d = days[s][0]
        label = d.strftime("%b") + (d.strftime(" '%y") if need_year or d.month == 1 else "")
        need_year = False
        out.append(f'<text x="{(x(s) + x(e)) / 2:.1f}" y="176" font-size="11" text-anchor="middle">{label}</text>')
    out.append('<text x="401.0" y="191" font-size="10" text-anchor="middle" fill="#6e7681">date</text>')
    out.append('<text x="10" y="89.0" font-size="10" text-anchor="middle" fill="#6e7681" transform="rotate(-90 10 89.0)">contributions / day</text>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def range_label(first: dt.date, last: dt.date) -> str:
    if first.year == last.year:
        return f"{first:%b}–{last:%b %Y}"
    return f"{first:%b %Y}–{last:%b %Y}"


# -------------------------------------------------------------------- README

ROW_RE = re.compile(r"\[#\d+\]\((https://github\.com/[^)\s]+/pull/\d+)\)")


def sync_table(text: str, prs: list[dict]) -> str:
    lines = text.split("\n")
    head = next((i for i, l in enumerate(lines) if l.startswith("| Project | PR |")), None)
    if head is None:
        return text
    start = end = head + 2
    while end < len(lines) and lines[end].startswith("|"):
        end += 1

    by_url = {p["url"].lower(): p for p in prs}
    seen, rows = set(), []
    for line in lines[start:end]:
        m = ROW_RE.search(line)
        pr = by_url.get(m.group(1).lower()) if m else None
        cell = re.search(r"\|\s*([^|]*?)\s*\|\s*$", line)
        current = next((s for s, c in STATE_CELL.items() if cell and cell.group(1) == c), "open")
        state = pr["state"] if pr else current
        if pr:
            seen.add(pr["url"].lower())
            line = line[: cell.start(1)] + STATE_CELL[state] + line[cell.end(1):]
        rows.append((STATE_RANK[state], line))

    for p in prs:
        if p["url"].lower() in seen:
            continue
        owner, name = p["repo"].split("/")
        title = p["title"].replace("|", "\\|")
        rows.append((STATE_RANK[p["state"]],
                     f"| **{owner} / {name}** | [#{p['number']}]({p['url']}) | {title} | {STATE_CELL[p['state']]} |"))

    rows.sort(key=lambda r: r[0])  # stable: merged, then open, then closed
    lines[start:end] = [r[1] for r in rows]
    return "\n".join(lines)


def bump(text: str, path: str) -> str:
    def repl(m: re.Match) -> str:
        return f"{path}?v={int(m.group(1) or 0) + 1}"
    return re.sub(re.escape(path) + r"(?:\?v=(\d+))?", repl, text, count=1)


def main() -> None:
    user = graphql(PROFILE_Q, login=USER)["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    days = sorted(
        (dt.date.fromisoformat(d["date"]), d["contributionCount"])
        for w in cal["weeks"] for d in w["contributionDays"]
    )[-CHART_DAYS:]
    prs = upstream_prs()
    merged = sum(p["state"] == "merged" for p in prs)
    names = project_names(prs)

    changed = []
    for path, new in (
        (STATS_SVG, render_stats(cal["totalContributions"], user["repositoriesContributedTo"]["totalCount"],
                                 len(prs), merged, names)),
        (CHART_SVG, render_chart(days)),
    ):
        if path.read_bytes().decode("utf-8") != new:
            path.write_bytes(new.encode("utf-8"))
            changed.append(path.name)

    old = README.read_bytes().decode("utf-8")
    text = re.sub(
        r"\*\*\d+ PRs · \d+ projects · \d+ merged\*\*",
        f"**{len(prs)} PRs · {len(set(p['repo'] for p in prs))} projects · {merged} merged**",
        old,
    )
    text = sync_table(text, prs)
    text = re.sub(
        r'(assets/activity_chart\.svg(?:\?v=\d+)?" width="100%" alt=")[^"]*(")',
        lambda m: m.group(1) + "contribution activity — contributions per day "
        + range_label(days[0][0], days[-1][0]) + m.group(2),
        text,
    )
    if "stats.svg" in changed:
        text = bump(text, "assets/stats.svg")
    if "activity_chart.svg" in changed:
        text = bump(text, "assets/activity_chart.svg")
    if text != old:
        text = re.sub(r"Updated \d{4}-\d{2}-\d{2}\.", f"Updated {dt.date.today():%Y-%m-%d}.", text, count=1)
        README.write_bytes(text.encode("utf-8"))
        changed.append("README.md")

    print(f"contributions={cal['totalContributions']} repos={user['repositoriesContributedTo']['totalCount']} "
          f"upstream_prs={len(prs)} merged={merged} projects={len(names)} "
          f"chart={days[0][0]}..{days[-1][0]} max/day={max(v for _, v in days)}")
    print("changed: " + (", ".join(changed) if changed else "nothing"))


if __name__ == "__main__":
    main()
