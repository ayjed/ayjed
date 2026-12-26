#!/usr/bin/env python3
"""Generate a contributor card from GitHub's public repository and GraphQL APIs."""

from __future__ import annotations

import argparse
import base64
import html
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

API_URL = "https://api.github.com"
API_VERSION = "2022-11-28"
OWNER = "ayjed"
AUTOMATED_LOGINS = {
    "actions-user",
    "copilot",
    "github-actions",
    "github-actions[bot]",
    "web-flow",
}
BOT_SUFFIX = "[bot]"
CONTRIBUTORS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!, $after: String) {
  repository(owner: $owner, name: $repo) {
    pullRequest(number: $number) {
      commits(first: 100, after: $after) {
        nodes { commit { authors(first: 20) { nodes { user { login } } } } }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""


class GitHubApiError(RuntimeError):
    """Raised when GitHub data cannot be fetched completely and safely."""


class GitHubApi:
    def __init__(self, token: str) -> None:
        self.token = token

    def _request(self, url: str, payload: dict[str, object] | None = None) -> tuple[object, object]:
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "User-Agent": "ayjed-profile-contributor-card",
            "X-GitHub-Api-Version": API_VERSION,
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=body, headers=headers)

        for attempt in range(6):
            try:
                with urllib.request.urlopen(request, timeout=45) as response:
                    if response.status == 204:
                        return [], response.headers
                    if response.status == 202:
                        if attempt == 5:
                            raise GitHubApiError(f"GitHub data is still being computed: {url}")
                        time.sleep(min(2**attempt, 30))
                        continue
                    return json.loads(response.read()), response.headers
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 429):
                    retry_after = exc.headers.get("Retry-After")
                    remaining = exc.headers.get("X-RateLimit-Remaining")
                    reset_at = exc.headers.get("X-RateLimit-Reset")
                    if retry_after is not None:
                        delay = int(retry_after)
                    elif remaining == "0" and reset_at is not None:
                        delay = max(1, int(reset_at) - int(time.time()))
                    else:
                        delay = min(2 ** (attempt + 1), 60)
                    if attempt < 5:
                        print(f"GitHub rate limit; retrying in {delay}s", file=sys.stderr)
                        time.sleep(delay)
                        continue
                raise GitHubApiError(f"GitHub API returned HTTP {exc.code} for {urllib.parse.urlsplit(url).path}") from None
            except (
                urllib.error.URLError,
                TimeoutError,
                OSError,
                http.client.HTTPException,
                json.JSONDecodeError,
            ) as exc:
                if attempt < 5:
                    time.sleep(min(2**attempt, 30))
                    continue
                raise GitHubApiError(f"GitHub API request failed: {type(exc).__name__}") from None
        raise GitHubApiError("GitHub API retry limit reached")

    def rest_pages(self, path: str, params: dict[str, str] | None = None) -> list[dict[str, object]]:
        query = urllib.parse.urlencode(params or {})
        url = f"{API_URL}{path}" + (f"?{query}" if query else "")
        results: list[dict[str, object]] = []
        while url:
            data, headers = self._request(url)
            if not isinstance(data, list):
                raise GitHubApiError(f"Expected a paginated list from {urllib.parse.urlsplit(url).path}")
            results.extend(item for item in data if isinstance(item, dict))
            link = headers.get("Link", "")
            match = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = match.group(1) if match else ""
        return results

    def graphql(self, query: str, variables: dict[str, object]) -> dict[str, object]:
        for attempt in range(6):
            data, headers = self._request(f"{API_URL}/graphql", {"query": query, "variables": variables})
            if not isinstance(data, dict):
                raise GitHubApiError("GitHub GraphQL returned an invalid response")
            errors = data.get("errors")
            if not errors:
                return data
            message = (
                str(errors[0].get("message", "unknown error"))
                if isinstance(errors, list) and isinstance(errors[0], dict)
                else "unknown error"
            )
            if "rate limit" in message.casefold() and attempt < 5:
                retry_after = headers.get("Retry-After")
                reset_at = headers.get("X-RateLimit-Reset")
                if retry_after is not None:
                    delay = int(retry_after)
                elif headers.get("X-RateLimit-Remaining") == "0" and reset_at is not None:
                    delay = max(1, int(reset_at) - int(time.time()))
                else:
                    delay = min(2 ** (attempt + 1), 60)
                print(f"GitHub GraphQL rate limit; retrying in {delay}s", file=sys.stderr)
                time.sleep(delay)
                continue
            raise GitHubApiError(f"GitHub GraphQL query failed: {message}")
        raise GitHubApiError("GitHub GraphQL retry limit reached")

    def avatar_data_uri(self, url: str) -> str:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname != "avatars.githubusercontent.com":
            raise GitHubApiError("GitHub returned an unexpected avatar host")
        query = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
        query["s"] = "80"
        image_url = urllib.parse.urlunsplit(parsed._replace(query=urllib.parse.urlencode(query)))
        request = urllib.request.Request(
            image_url,
            headers={"Accept": "image/png,image/jpeg,image/webp,image/gif", "User-Agent": "ayjed-profile-contributor-card"},
        )
        for attempt in range(6):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    media_type = response.headers.get_content_type()
                    if media_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
                        raise GitHubApiError("GitHub returned an unsupported avatar image type")
                    image = response.read(128 * 1024 + 1)
                    if len(image) > 128 * 1024:
                        raise GitHubApiError("GitHub avatar image exceeded the size limit")
                    encoded = base64.b64encode(image).decode("ascii")
                    return f"data:{media_type};base64,{encoded}"
            except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
                if attempt < 5:
                    time.sleep(min(2**attempt, 30))
                    continue
                raise GitHubApiError(f"Unable to fetch GitHub avatar: {type(exc).__name__}") from None
        raise GitHubApiError("GitHub avatar retry limit reached")


def is_bot_login(login: str) -> bool:
    key = login.casefold()
    return key.endswith(BOT_SUFFIX) or key in AUTOMATED_LOGINS or key.startswith("copilot-")


def is_human(contributor: dict[str, object]) -> bool:
    login = str(contributor.get("login", "")).strip()
    kind = str(contributor.get("type", "")).casefold()
    return bool(login) and kind != "bot" and not is_bot_login(login)


def fetch_repositories(api: GitHubApi) -> list[dict[str, object]]:
    repositories = api.rest_pages(
        f"/users/{OWNER}/repos",
        {"type": "owner", "visibility": "public", "per_page": "100", "sort": "updated"},
    )
    return [
        repo for repo in repositories
        if repo.get("private") is False and repo.get("fork") is False and isinstance(repo.get("name"), str)
    ]


def fetch_contributors(api: GitHubApi, repositories: list[dict[str, object]]) -> tuple[dict[str, dict[str, object]], int]:
    people: dict[str, dict[str, object]] = {}
    external_repositories = 0
    owner_key = OWNER.casefold()
    for repository in repositories:
        full_name = str(repository.get("full_name", ""))
        if not full_name:
            continue
        contributors = api.rest_pages(f"/repos/{full_name}/contributors", {"anon": "1", "per_page": "100"})
        external_in_repo = False
        for contributor in contributors:
            if not is_human(contributor):
                continue
            login = str(contributor["login"])
            key = login.casefold()
            if key != owner_key:
                external_in_repo = True
            record = people.setdefault(
                key,
                {
                    "login": login,
                    "avatar_url": str(contributor.get("avatar_url", "")),
                    "contributions": 0,
                },
            )
            record["contributions"] = int(record["contributions"]) + int(contributor.get("contributions", 0))
        if external_in_repo:
            external_repositories += 1
        print(f"Fetched contributors for {full_name}", file=sys.stderr)
    return people, external_repositories


def pull_request_has_account_coauthor(
    api: GitHubApi,
    repository: dict[str, object],
    number: int,
) -> bool:
    owner = str(repository.get("owner", {}).get("login", OWNER)) if isinstance(repository.get("owner"), dict) else OWNER
    repo_name = str(repository["name"])
    after: str | None = None
    has_account = False
    has_other_human = False
    while True:
        data = api.graphql(
            CONTRIBUTORS_QUERY,
            {"owner": owner, "repo": repo_name, "number": number, "after": after},
        )
        root = data.get("data", {})
        repository_data = root.get("repository") if isinstance(root, dict) else None
        pr_data = repository_data.get("pullRequest") if isinstance(repository_data, dict) else None
        commits = pr_data.get("commits") if isinstance(pr_data, dict) else None
        if not isinstance(commits, dict):
            raise GitHubApiError(f"Merged PR {owner}/{repo_name}#{number} was unavailable")
        nodes = commits.get("nodes", [])
        if isinstance(nodes, list):
            for node in nodes:
                commit = node.get("commit") if isinstance(node, dict) else None
                authors = commit.get("authors", {}).get("nodes", []) if isinstance(commit, dict) else []
                if not isinstance(authors, list):
                    continue
                human_logins = {
                    str(author.get("user", {}).get("login", "")).casefold()
                    for author in authors
                    if isinstance(author, dict)
                    and isinstance(author.get("user"), dict)
                    and not is_bot_login(str(author.get("user", {}).get("login", "")))
                }
                if OWNER.casefold() in human_logins:
                    has_account = True
                    if len(human_logins) > 1:
                        has_other_human = True
        page_info = commits.get("pageInfo", {})
        if not isinstance(page_info, dict) or not page_info.get("hasNextPage"):
            return has_account and has_other_human
        after = str(page_info.get("endCursor", ""))
        if not after:
            raise GitHubApiError(f"GitHub returned an incomplete commit page for {owner}/{repo_name}#{number}")


def count_coauthored_merged_prs(api: GitHubApi, repositories: list[dict[str, object]]) -> int:
    count = 0
    for repository in repositories:
        full_name = str(repository.get("full_name", ""))
        if not full_name:
            continue
        pulls = api.rest_pages(
            f"/repos/{full_name}/pulls",
            {"state": "closed", "sort": "updated", "direction": "desc", "per_page": "50"},
        )
        merged = [pr for pr in pulls if pr.get("merged_at")]
        for pull in merged:
            number = int(pull["number"])
            if pull_request_has_account_coauthor(api, repository, number):
                count += 1
        print(f"Checked merged PR co-authorship for {full_name}", file=sys.stderr)
    return count


def attach_top_avatars(api: GitHubApi, people: dict[str, dict[str, object]]) -> None:
    external = [person for key, person in people.items() if key != OWNER.casefold()]
    top = sorted(external, key=lambda person: (-int(person["contributions"]), str(person["login"]).casefold()))[:5]
    for person in top:
        avatar_url = str(person.get("avatar_url", ""))
        person["avatar_data_uri"] = api.avatar_data_uri(avatar_url)


def svg_card(people: dict[str, dict[str, object]], external_repositories: int, coauthored_prs: int) -> str:
    all_contributors = len(people)
    external = [person for key, person in people.items() if key != OWNER.casefold()]
    external_total = sum(int(person["contributions"]) for person in external)
    top = sorted(external, key=lambda person: (-int(person["contributions"]), str(person["login"]).casefold()))[:5]
    contributors = []
    for person in top:
        count = int(person["contributions"])
        share = (count / external_total * 100) if external_total else 0
        contributors.append((str(person["login"]), str(person["avatar_data_uri"]), count, share))
    return render_card(all_contributors, external_repositories, coauthored_prs, contributors)


def render_card(
    all_contributors: int,
    external_repositories: int,
    coauthored_prs: int,
    contributors: list[tuple[str, str, int, float]],
) -> str:
    metrics = [
        ("Unique human contributors", "Unique human", "contributors", all_contributors),
        ("Repos with external contributors", "Repos with external", "contributors", external_repositories),
        ("Merged co-authored PRs", "Co-authored", "PRs merged", coauthored_prs),
    ]
    description = [f"{label}: {value:,}" for label, _, _, value in metrics]
    description.extend(
        f"{login}: {count:,} contributions ({share:.1f}%)"
        for login, _, count, share in contributors
    )
    elements = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="205" viewBox="0 0 800 205" role="img" aria-labelledby="title desc">',
        '<title id="title">Contributor Statistics</title>',
        f'<desc id="desc">{html.escape(". ".join(description))}</desc>',
        """<style>
  text { font-family: "Segoe UI", Ubuntu, Helvetica, sans-serif; fill: #C9D1D9; }
  .heading, .login { fill: #F0F6FC; }
  /* Match the rendered 18px headings on the half-width, 500-unit cards. */
  .heading { font-size: 18px; font-weight: 600; transform: scale(.78); }
  .metric { font-size: 13px; }
  .value { fill: #A9BDD0; font-size: 22px; font-weight: 700; }
  .login { font-weight: 500; font-size: 16px; }
  .detail { font-size: 15px; }
  .share { fill: #A9BDD0; font-weight: 600; }
  .mobile { display: none; }
  @media (max-width: 600px) {
    .desktop { display: none; }
    .mobile { display: inline; }
    .heading { font-size: 24px; transform: none; }
    .metric { font-size: 21px; }
    .value { font-size: 29px; }
    .login { font-size: 22px; transform: translateY(-14px); }
    .detail { font-size: 22px; }
    .portrait { transform: translateY(-9px) scale(.85); }
  }
</style>""",
        '<rect x=".5" y=".5" width="799" height="204" rx="8" fill="#161B22" stroke="#30363D"/>',
        '<g transform="translate(26 25)"><text class="heading">Contributor Statistics</text></g>',
        '<g text-anchor="middle">',
        '<path class="desktop" d="M266 40v21 M534 40v21 M24 73H776" stroke="#30363D"/>',
    ]
    for x, (label, first, second, value) in zip((136, 400, 664), metrics):
        elements.extend([
            f'<g class="metric" transform="translate({x} 0)">',
            f'<text class="desktop" y="57"><tspan class="value">{value:,}</tspan>'
            f'<tspan dx="9" dy="-2">{label}</tspan></text>',
            f'<text class="mobile value" x="-90" y="65">{value:,}</text>',
            f'<text class="mobile" x="26" y="51">{first}</text>',
            f'<text class="mobile" x="26" y="72">{second}</text>',
            '</g>',
        ])
    spacing = min(300, 770 // max(1, len(contributors)))
    for index, (login, avatar, count, share) in enumerate(contributors):
        x = 400 + (2 * index + 1 - len(contributors)) * spacing // 2
        clip_id = f"avatar-{index}"
        fit = ' textLength="139" lengthAdjust="spacingAndGlyphs"' if len(login) > 13 else ""
        elements.extend([
            f'<g transform="translate({x} 0)">',
            '<g transform="translate(0 115)"><g class="portrait">',
            f'<defs><clipPath id="{clip_id}"><circle r="24"/></clipPath></defs>',
            f'<image href="{html.escape(avatar, quote=True)}" x="-24" y="-24" width="48" height="48" clip-path="url(#{clip_id})"/>',
            '<circle r="29" fill="none" stroke="#30363D" stroke-width="3"/>',
            f'<circle r="29" fill="none" stroke="#367C91" stroke-width="3" pathLength="100" '
            f'stroke-dasharray="{share:.6f} 100" transform="rotate(-90)"/>',
            '</g></g>',
            f'<text class="login" y="165"{fit}>{html.escape(login)}</text>',
            f'<text class="desktop detail" y="187">{count:,}<tspan fill="#8B949E">  &#183;  </tspan>'
            f'<tspan class="share">{share:.1f}%</tspan></text>',
            f'<text class="mobile detail" y="173">{count:,}</text>',
            f'<text class="mobile detail share" y="195">{share:.1f}%</text>',
            '</g>',
        ])
    if not contributors:
        elements.append('<text x="400" y="165" font-size="18">No attributed external human contributors found.</text>')
    elements.extend(["</g>", "</svg>"])
    return "\n".join(elements) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("profile/contributors.svg"))
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        parser.error("GITHUB_TOKEN is required")
    api = GitHubApi(token)
    try:
        repositories = fetch_repositories(api)
        people, external_repositories = fetch_contributors(api, repositories)
        attach_top_avatars(api, people)
        coauthored_prs = count_coauthored_merged_prs(api, repositories)
        svg = svg_card(people, external_repositories, coauthored_prs)
        ET.fromstring(svg)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        temporary = args.output.with_name(f".{args.output.name}.tmp")
        temporary.write_text(svg, encoding="utf-8")
        temporary.replace(args.output)
    except (GitHubApiError, OSError, ET.ParseError) as exc:
        print(f"Unable to generate contributor card: {exc}", file=sys.stderr)
        return 1
    print(f"Generated {args.output} from {len(repositories)} public repositories")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
