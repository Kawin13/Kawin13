#!/usr/bin/env python3
"""Generate GitHub stats, top languages, and contribution graph SVGs."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

USERNAME = os.environ.get("GITHUB_USERNAME", "Kawin13")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"

BG = "#0D1117"
BORDER = "#30363D"
ACCENT = "#38BDF8"
TEXT = "#C9D1D9"
MUTED = "#8B949E"

LANG_COLORS = {
    "Python": "#3572A5",
    "Java": "#B07219",
    "JavaScript": "#F1E05A",
    "TypeScript": "#3178C6",
    "HTML": "#E34C26",
    "CSS": "#563D7C",
    "C++": "#F34B7D",
    "C": "#555555",
    "Shell": "#89E051",
    "Jupyter Notebook": "#DA5B0B",
    "SQL": "#E38C00",
}


def http_get(url: str, headers: dict[str, str] | None = None) -> bytes:
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "Kawin13-Stats-Generator"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()


def fetch_graphql(username: str, token: str) -> dict | None:
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
          totalCount
          nodes {
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node {
                  name
                  color
                }
              }
            }
          }
        }
        contributionsCollection {
          totalCommitContributions
          totalPullRequestContributions
          totalIssueContributions
          contributionCalendar {
            totalContributions
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "Kawin13-Stats-Generator",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if "errors" in data or not data.get("data", {}).get("user"):
            return None
        u = data["data"]["user"]
        repos = u["repositories"]
        stars = sum(n["stargazerCount"] for n in repos["nodes"])
        lang_totals: dict[str, int] = {}
        lang_colors: dict[str, str] = {}
        for repo in repos["nodes"]:
            for edge in repo["languages"]["edges"]:
                name = edge["node"]["name"]
                lang_totals[name] = lang_totals.get(name, 0) + edge["size"]
                if edge["node"].get("color"):
                    lang_colors[name] = edge["node"]["color"]
        cc = u["contributionsCollection"]
        days = [
            (d["date"], d["contributionCount"])
            for w in cc["contributionCalendar"]["weeks"]
            for d in w["contributionDays"]
        ]
        return {
            "stars": stars,
            "repos": repos["totalCount"],
            "commits": cc["totalCommitContributions"],
            "prs": cc["totalPullRequestContributions"],
            "issues": cc["totalIssueContributions"],
            "total_contributions": cc["contributionCalendar"]["totalContributions"],
            "lang_totals": lang_totals,
            "lang_colors": lang_colors,
            "days": days,
        }
    except Exception:
        return None


def fetch_rest_fallback(username: str) -> dict:
    headers = {"User-Agent": "Kawin13-Stats-Generator"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    user = json.loads(http_get(f"https://api.github.com/users/{username}", headers).decode("utf-8"))
    repos = json.loads(
        http_get(f"https://api.github.com/users/{username}/repos?per_page=100&type=owner", headers).decode("utf-8")
    )
    non_forks = [r for r in repos if not r.get("fork")]
    stars = sum(r.get("stargazers_count", 0) for r in non_forks)
    lang_totals: dict[str, int] = {}
    for r in non_forks:
        try:
            langs = json.loads(http_get(r["languages_url"], headers).decode("utf-8"))
            for name, size in langs.items():
                lang_totals[name] = lang_totals.get(name, 0) + size
        except Exception:
            if r.get("language"):
                lang_totals[r["language"]] = lang_totals.get(r["language"], 0) + max(r.get("size", 1), 1)

    days: list[tuple[str, int]] = []
    total_contributions = 0
    try:
        html = http_get(f"https://github.com/users/{username}/contributions").decode("utf-8", errors="ignore")
        # Match table cells with data-date and tool-tip text
        dates = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"', html)
        counts = re.findall(r'>(No|\d+) contributions? on ', html)
        if len(dates) == len(counts) and dates:
            for dt, cnt in zip(dates, counts):
                val = 0 if cnt == "No" else int(cnt)
                days.append((dt, val))
                total_contributions += val
        else:
            # Fallback: parse data-level if tooltip format differs
            pairs = re.findall(r'data-date="(\d{4}-\d{2}-\d{2})"[^>]*data-level="(\d+)"', html)
            level_map = {"0": 0, "1": 2, "2": 5, "3": 9, "4": 14}
            for dt, lvl in pairs:
                days.append((dt, level_map.get(lvl, 0)))
            days.sort(key=lambda x: x[0])
            m = re.search(r'([\d,]+)\s+contributions\s+in\s+the\s+last\s+year', html)
            if m:
                total_contributions = int(m.group(1).replace(",", ""))
            else:
                total_contributions = sum(v for _, v in days)
    except Exception:
        pass

    return {
        "stars": stars,
        "repos": user.get("public_repos", len(non_forks)),
        "commits": total_contributions,
        "prs": 0,
        "issues": 0,
        "total_contributions": total_contributions,
        "lang_totals": lang_totals,
        "lang_colors": {},
        "days": days,
    }


def render_stats_svg(data: dict) -> str:
    rows = [
        ("Total Stars Earned:", str(data["stars"])),
        ("Contributions (1Y):", str(data["total_contributions"])),
        ("Total PRs:", str(data["prs"])),
        ("Total Issues:", str(data["issues"])),
        ("Public Repositories:", str(data["repos"])),
    ]
    row_svg = []
    for idx, (label, val) in enumerate(rows):
        y = 66 + idx * 21
        row_svg.append(
            f'  <text x="24" y="{y}" font-size="13" font-weight="600" fill="{TEXT}">{label}</text>\n'
            f'  <text x="235" y="{y}" font-size="13" font-weight="700" fill="{ACCENT}">{val}</text>'
        )

    score = data["total_contributions"] + data["stars"] * 5 + data["repos"] * 3
    grade = "A+" if score >= 500 else "A" if score >= 200 else "B+" if score >= 80 else "B"
    circumference = 2 * 3.14159 * 34
    progress = min(0.92, max(0.25, score / 400.0))
    dash = circumference * progress

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="440" height="170" viewBox="0 0 440 170" role="img" aria-label="{USERNAME} GitHub Stats">
  <style>
    text {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; }}
  </style>
  <rect x="0.5" y="0.5" width="439" height="169" rx="8" fill="{BG}" stroke="{BORDER}"/>
  <text x="24" y="34" font-size="16" font-weight="700" fill="{ACCENT}">{USERNAME}'s GitHub Stats</text>
{chr(10).join(row_svg)}
  <g transform="translate(356, 94)">
    <circle cx="0" cy="0" r="34" fill="none" stroke="{BORDER}" stroke-width="6"/>
    <circle cx="0" cy="0" r="34" fill="none" stroke="{ACCENT}" stroke-width="6" stroke-linecap="round"
      stroke-dasharray="{dash:.1f} {circumference:.1f}" transform="rotate(-90)"/>
    <text x="0" y="7" text-anchor="middle" font-size="22" font-weight="700" fill="{TEXT}">{grade}</text>
  </g>
</svg>
"""


def render_top_langs_svg(data: dict) -> str:
    totals = data["lang_totals"]
    colors = {**LANG_COLORS, **data.get("lang_colors", {})}
    sorted_langs = sorted(totals.items(), key=lambda x: x[1], reverse=True)[:6]
    grand = sum(v for _, v in sorted_langs) or 1

    bar_x = 24.0
    bar_w = 312.0
    bar_parts = []
    legend_parts = []

    for idx, (name, size) in enumerate(sorted_langs):
        pct = (size / grand) * 100.0
        seg_w = (size / grand) * bar_w
        color = colors.get(name, ACCENT)
        bar_parts.append(f'    <rect x="{bar_x:.2f}" y="0" width="{seg_w:.2f}" height="8" fill="{color}"/>')
        bar_x += seg_w

        col = idx % 2
        row = idx // 2
        lx = 24 + col * 165
        ly = 88 + row * 24
        legend_parts.append(
            f'  <circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}"/>\n'
            f'  <text x="{lx + 16}" y="{ly}" font-size="12" fill="{TEXT}">{name} <tspan fill="{MUTED}">{pct:.1f}%</tspan></text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="360" height="170" viewBox="0 0 360 170" role="img" aria-label="Most Used Languages">
  <style>
    text {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; }}
  </style>
  <defs>
    <clipPath id="bar-clip">
      <rect x="24" y="0" width="{bar_w:.0f}" height="8" rx="4"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="359" height="169" rx="8" fill="{BG}" stroke="{BORDER}"/>
  <text x="24" y="34" font-size="16" font-weight="700" fill="{ACCENT}">Most Used Languages</text>
  <g transform="translate(0, 52)" clip-path="url(#bar-clip)">
{chr(10).join(bar_parts)}
  </g>
{chr(10).join(legend_parts)}
</svg>
"""


def render_activity_graph_svg(data: dict) -> str:
    days = data["days"][-30:] if data["days"] else []
    if not days:
        days = [(datetime.utcnow().strftime("%Y-%m-%d"), 0)]

    w, h = 820, 240
    pad_l, pad_r, pad_t, pad_b = 52, 28, 56, 42
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    max_val = max((v for _, v in days), default=1)
    max_y = max(4, ((max_val + 3) // 4) * 4)

    pts = []
    n = len(days)
    for i, (_, val) in enumerate(days):
        x = pad_l + (i / max(1, n - 1)) * plot_w
        y = pad_t + plot_h - (val / max_y) * plot_h
        pts.append((x, y, val))

    line_d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y, _ in pts)
    area_d = f"{line_d} L {pts[-1][0]:.1f} {pad_t + plot_h:.1f} L {pts[0][0]:.1f} {pad_t + plot_h:.1f} Z"

    grid_svg = []
    for step in range(5):
        val = int(round(max_y * step / 4))
        gy = pad_t + plot_h - (step / 4) * plot_h
        grid_svg.append(
            f'  <line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="{BORDER}" stroke-dasharray="3 3"/>\n'
            f'  <text x="{pad_l - 10}" y="{gy + 4:.1f}" text-anchor="end" font-size="11" fill="{MUTED}">{val}</text>'
        )

    x_labels = []
    step_idx = max(1, n // 6)
    for i in range(0, n, step_idx):
        dt_str = days[i][0][5:]  # MM-DD
        lx = pts[i][0]
        x_labels.append(f'  <text x="{lx:.1f}" y="{h - 14}" text-anchor="middle" font-size="11" fill="{MUTED}">{dt_str}</text>')

    dots = [f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#FFFFFF" stroke="{ACCENT}" stroke-width="1.5"/>' for x, y, _ in pts]

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{USERNAME} Contribution Graph">
  <style>
    text {{ font-family: 'Segoe UI', Helvetica, Arial, sans-serif; }}
  </style>
  <defs>
    <linearGradient id="area-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{ACCENT}" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="{ACCENT}" stop-opacity="0.02"/>
    </linearGradient>
  </defs>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="8" fill="{BG}" stroke="{BORDER}"/>
  <text x="{pad_l}" y="32" font-size="16" font-weight="700" fill="{ACCENT}">{USERNAME}'s Contribution Graph (Last 30 Days)</text>
{chr(10).join(grid_svg)}
  <path d="{area_d}" fill="url(#area-grad)"/>
  <path d="{line_d}" fill="none" stroke="{ACCENT}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>
{chr(10).join(dots)}
{chr(10).join(x_labels)}
</svg>
"""


def main() -> None:
    data = fetch_graphql(USERNAME, TOKEN) if TOKEN else None
    if data is None:
        data = fetch_rest_fallback(USERNAME)

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    (ASSETS_DIR / "stats.svg").write_text(render_stats_svg(data), encoding="utf-8")
    (ASSETS_DIR / "top-langs.svg").write_text(render_top_langs_svg(data), encoding="utf-8")
    (ASSETS_DIR / "activity-graph.svg").write_text(render_activity_graph_svg(data), encoding="utf-8")
    print(f"Generated SVGs in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
