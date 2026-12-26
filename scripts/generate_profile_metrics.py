"""Refresh the profile strip from GitHub and the existing Komarev hit counter."""

import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from generate_contributor_stats import GitHubApi, OWNER


def profile_views() -> int:
    # Komarev increments on GitHub's image proxy requests. Read with our own user agent.
    request = urllib.request.Request(
        f"https://komarev.com/ghpvc/?username={OWNER}&style=flat",
        headers={"User-Agent": "ayjed-profile-metrics"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        badge = ET.fromstring(response.read(64 * 1024))
    for node in badge.iter("{http://www.w3.org/2000/svg}text"):
        value = (node.text or "").strip().replace(",", "")
        if re.fullmatch(r"[0-9]+", value):
            return int(value)
    raise ValueError("Komarev did not return a numeric profile view count")


def render(views: int, stars: int, followers: int) -> str:
    metrics = [
        ("Profile Views", views, '<path d="M1 12Q12 -4 23 12Q12 28 1 12Z"/><circle cx="12" cy="12" r="3.3"/>'),
        ("Stars", stars, '<path d="m12 2 3.1 6.4 7 1-5.1 5 1.2 7-6.2-3.3-6.2 3.3 1.2-7-5.1-5 7-1Z"/>'),
        ("Followers", followers, '<circle cx="9" cy="8" r="4"/><path d="M2 21v-2a5 5 0 0 1 5-5h4a5 5 0 0 1 5 5v2M16 4a4 4 0 0 1 0 8m2 2.5c3 1 4 3 4 6.5"/>'),
    ]
    title = " · ".join(f"{label}: {count:,}" for label, count, _ in metrics)
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="384" height="54" viewBox="0 0 384 54" role="img" aria-labelledby="summary">',
        f"<title id=\"summary\">{title}</title>",
        """<style>
  text { font-family: "Segoe UI", Ubuntu, Arial, sans-serif; text-anchor: middle; }
  .number { font-size: 16.6px; font-weight: 500; fill: #F0F6FC; font-variant-numeric: tabular-nums; }
  .label { font-size: 13px; fill: #A9BDD0; }
  .divider { stroke: #30363D; }
  @media (prefers-color-scheme: light) {
    .number { fill: #161B22; }
    .label { fill: #435365; }
    .divider { stroke: #A9BDD0; }
  }
  @media (max-width: 350px) { .label { font-size: 15px; } }
</style>""",
        '<path class="divider" d="M128 10v30M256 10v30"/>',
    ]
    for center, (label, value, icon) in zip((64, 192, 320), metrics):
        number = f"{value:,}"
        width = min(88, len(str(value)) * 9.5 + number.count(",") * 4)
        parts.extend([
            f'<g transform="translate({center} 0)">',
            f'<g transform="translate({-width / 2 - 21:g} 7) scale(.8)" fill="none" stroke="#367C91" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{icon}</g>',
            f'<text class="number" x="12" y="23" textLength="{width:g}" lengthAdjust="spacingAndGlyphs">{number}</text>',
            f'<text class="label" y="42">{label}</text>',
            '</g>',
        ])
    return "\n".join([*parts, "</svg>", ""])


def main() -> None:
    api = GitHubApi(os.environ["GITHUB_TOKEN"])
    repos = api.rest_pages(f"/users/{OWNER}/repos", {"type": "owner", "per_page": "100"})
    stars = sum(repo["stargazers_count"] for repo in repos if repo["private"] is False)
    result = api.graphql(
        "query($login: String!) { user(login: $login) { followers { totalCount } } }",
        {"login": OWNER},
    )
    followers = result["data"]["user"]["followers"]["totalCount"]
    svg = render(profile_views(), stars, followers)
    ET.fromstring(svg)
    output = Path("profile/metrics.svg")
    temporary = output.with_suffix(".svg.tmp")
    temporary.write_text(svg, encoding="utf-8", newline="\n")
    temporary.replace(output)


if __name__ == "__main__":
    main()
