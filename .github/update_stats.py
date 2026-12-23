"""Refresh the profile SVGs with Python 3 and the authenticated GitHub CLI."""

import json
import math
import subprocess
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path
from xml.etree import ElementTree

USER = "DrDonoso"
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "stats"


def api(endpoint, *args):
    return json.loads(subprocess.check_output(["gh", "api", endpoint, *args], timeout=60))


def search_count(endpoint, *filters):
    query = " ".join([f"author:{USER}", "is:public", *filters])
    result = api(f"search/{endpoint}", "-X", "GET", "-f", "per_page=1", "-f", f"q={query}")
    if result["incomplete_results"]:
        raise RuntimeError(f"Incomplete GitHub search results for {endpoint}")
    return result["total_count"]


def user_fields(fields):
    query = f'query {{ user(login: "{USER}") {{ {fields} }} }}'
    return api("graphql", "-f", f"query={query}")["data"]["user"]


def contributions():
    collection = user_fields("""
        contributionsCollection {
          contributionYears
          contributionCalendar {
            totalContributions
            weeks { firstDay contributionDays { contributionCount } }
          }
        }
    """)["contributionsCollection"]
    calendar = collection["contributionCalendar"]
    weeks = [
        (date.fromisoformat(week["firstDay"]), sum(day["contributionCount"] for day in week["contributionDays"]))
        for week in calendar["weeks"]
    ]
    if len(weeks) < 52 or sum(n for _, n in weeks) != calendar["totalContributions"]:
        raise ValueError("Incomplete contribution calendar")

    # GitHub limits each contribution collection to one year. Fetch all years in one request.
    years = collection["contributionYears"]
    totals = user_fields("\n".join(
        f'y{year}: contributionsCollection(from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z")'
        ' { contributionCalendar { totalContributions } }'
        for year in years
    ))
    return weeks, sum(totals[f"y{year}"]["contributionCalendar"]["totalContributions"] for year in years)


def card(title, width, height, body):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img">
<title>{escape(title)}</title>
<style>
  :root {{ --paper:#f7f9fc; --line:#d6deea; --ink:#172539; --muted:#53647a; --amber:#b75c00; --blue:#176bba; --purple:#7848c9; --cyan:#107993 }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --paper:#131c2a; --line:#2d3b50; --ink:#f0f6fc; --muted:#a8bbd2; --amber:#ffc15c; --blue:#78b7ff; --purple:#c3a0ff; --cyan:#65d7eb }}
  }}
  text {{ font-family:'Segoe UI',-apple-system,BlinkMacSystemFont,Arial,sans-serif; font-variant-numeric:tabular-nums }}
</style>
<rect x="2.5" y="2.5" width="{width-5}" height="{height-5}" rx="12" fill="var(--paper)" stroke="var(--line)"/>
{body}
</svg>
"""


def text(x, y, label, size=14, weight=400, color="ink", anchor="start"):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{weight}" fill="var(--{color})">{escape(str(label))}</text>')


def metric(label, value, color, icon):
    number = f"{value:,}"
    body = [
        f'<g transform="translate({85 - 8 * len(number)} 19) scale(.92)" fill="none" '
        f'stroke="var(--{color})" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">{icon}</g>',
        text(115, 40, number, 28, 650, anchor="middle"),
        text(100, 64, label, 14, 500, "muted", "middle"),
    ]
    return card(f"{number} {label}", 200, 82, "\n".join(body))


def chart_heading(title):
    return [
        text(22, 32, title, 17, 650),
        '<path d="M371 31l10-10m-8 0h8v8" fill="none" stroke="var(--muted)" stroke-width="1.5"/>',
    ]


def activity_chart(weeks, lifetime):
    total = sum(n for _, n in weeks)
    body = chart_heading("Weekly contributions")
    body.extend([
        text(22, 66, f"{total:,}", 24, 650),
        text(103, 65, "past year", 14, 400, "muted"),
        text(219, 66, f"{lifetime:,}", 24, 650),
        text(300, 65, "all time", 14, 400, "muted"),
        '<linearGradient id="glow" x2="0" y2="1">'
        '<stop stop-color="#ffb442" stop-opacity=".48"/>'
        '<stop offset="1" stop-color="#ffb442" stop-opacity=".03"/></linearGradient>',
    ])
    ceiling = 20 * max(1, math.ceil(max(n for _, n in weeks) / 20))
    for y, tick in [(88, ceiling), (140, ceiling // 2), (192, 0)]:
        body.append(f'<path stroke="var(--line)" d="M48 {y}h327" stroke-dasharray="3 3"/>')
        body.append(text(40, y + 4, tick, 11, 400, "muted", "end"))

    points = [(48 + 327 * i / (len(weeks) - 1), 192 - 104 * n / ceiling) for i, (_, n) in enumerate(weeks)]
    path = "M" + " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    body.extend([
        f'<path d="{path}V192H48Z" fill="url(#glow)"/>',
        f'<path d="{path}" fill="none" stroke="var(--amber)" stroke-width="2.4" stroke-linejoin="round"/>',
        f'<circle cx="375" cy="{points[-1][1]:.1f}" r="4.2" fill="var(--amber)" stroke="var(--paper)"/>',
    ])
    for i in range(5):
        index = round(i * (len(weeks) - 1) / 4)
        label = weeks[index][0].strftime("%b '%y" if i in (0, 4) else "%b")
        body.append(text(round(points[index][0]), 215, label, 12, 500, "muted", "middle"))
    return card(f"{total:,} contributions in the past year, {lifetime:,} all time", 406, 236, "\n".join(body))


def language_chart(repos):
    counts = Counter(repo["language"] for repo in repos if repo["language"])
    total = sum(counts.values())
    languages = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    colors = ["#a686ed", "#f8b448", "#538ef2", "#f07869", "#41bbd2", "#42c38b"]
    if len(languages) > len(colors):
        languages = languages[:5] + [("Other", sum(n for _, n in languages[5:]))]

    body = chart_heading("Languages by repository")
    angle = -90
    for i, (name, count) in enumerate(languages):
        share = 100 * count / total
        gap = min(0.55, share / 4) if len(languages) > 1 else 0
        y = 122 + 25 * (i - (len(languages) - 1) / 2)
        body.extend([
            f'<circle cx="105" cy="118" r="64" fill="none" stroke="{colors[i]}" stroke-width="19" '
            f'pathLength="100" stroke-dasharray="{share-gap:.3f} 100" transform="rotate({angle:.3f} 105 118)"/>',
            f'<circle cx="215" cy="{y-4.5}" r="4.8" fill="{colors[i]}"/>',
            text(230, y, name),
            text(380, y, count, 14, 650, anchor="end"),
        ])
        angle += 3.6 * share
    body.extend([
        text(105, 121, total, 32, 650, anchor="middle"),
        text(105, 141, "repos", 13, 400, "muted", "middle"),
        text(203, 216, f"Primary language detected in {total} of {len(repos)} non-fork repos", 12, 400, "muted", "middle"),
    ])
    return card("Languages by repository", 406, 236, "\n".join(body))


def main():
    pages = api(f"users/{USER}/repos?type=owner&per_page=100", "--paginate", "--slurp")
    repos = [r for page in pages for r in page if not r["private"] and not r["fork"]]
    if not repos:
        raise ValueError("No public source repositories returned by GitHub")
    stars = sum(repo["stargazers_count"] for repo in repos)
    pulls = search_count("issues", "is:pr", "is:merged")
    commits = search_count("commits")
    weeks, lifetime = contributions()
    cards = {
        "stars": metric("Stars", stars, "amber",
                        '<path d="m12 2 3 6.5 7 1-5 5 .9 7-5.9-3.3-6 3.3 1-7-5-5 7-1Z"/>'),
        "pulls": metric("Merged PRs", pulls, "purple",
                        '<path d="M6 7v10m0-10c0 5 11 1 12 10"/><circle cx="6" cy="4.7" r="2.3"/>'
                        '<circle cx="6" cy="19.3" r="2.3"/><circle cx="18" cy="19.3" r="2.3"/>'),
        "commits": metric("Public commits", commits, "blue",
                          '<circle cx="12" cy="12" r="5.7"/><path d="M1 12h5m12 0h5"/>'),
        "repos": metric("Original repositories", len(repos), "cyan",
                        '<path d="M4 18V5a2 2 0 0 1 2-2h13v14H6a2 2 0 0 0 0 4h13v-4M8 7h6"/>'),
        "activity": activity_chart(weeks, lifetime),
        "languages": language_chart(repos),
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name, svg in cards.items():
        ElementTree.fromstring(svg)
        (OUTPUT / f"{name}.svg").write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
