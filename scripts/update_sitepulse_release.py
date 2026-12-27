"""Refresh the SitePulse release label without clearing the last good snapshot."""

import hashlib
import json
import os
import re
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

LATEST = "https://api.github.com/repos/ayjed/SitePulse/releases/latest"
PANEL = Path("profile/sitepulse.svg")
TAG = re.compile(r"v?[0-9]+(?:\.[0-9]+){1,3}")


def latest_version() -> str:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "ayjed-profile"}
    if token := os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    with urlopen(Request(LATEST, headers=headers), timeout=10) as response:
        release = json.load(response)
    if not isinstance(release, dict) or any(
        release.get(key) is not False for key in ("draft", "prerelease")
    ):
        raise ValueError("Expected a published stable release")
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not TAG.fullmatch(tag):
        raise ValueError("Unexpected release tag")
    return tag


def main() -> None:
    original = PANEL.read_text(encoding="utf-8")
    node = ET.fromstring(original).find(".//{*}tspan[@id='version']")
    if node is None or not TAG.fullmatch(node.text or ""):
        raise ValueError("Missing or invalid saved SitePulse version")
    try:
        version = latest_version()
    except (OSError, HTTPException, ValueError) as error:
        print(f"::warning::SitePulse release unavailable ({type(error).__name__}), keeping {node.text}.")
        return

    print(f"Latest stable SitePulse release: {version}")
    if version == node.text:
        return

    fit = ' textLength="38" lengthAdjust="spacingAndGlyphs"' if len(version) > 6 else ""
    updated, count = re.subn(
        r'<tspan id="version"[^>]*>[^<]*</tspan>',
        f'<tspan id="version" dx="8"{fit}>{version}</tspan>',
        original,
    )
    if count != 1:
        raise ValueError("Expected one SitePulse version label")
    ET.fromstring(updated)
    data = updated.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    readme = Path("README.md")
    text = readme.read_bytes().decode("utf-8")
    text, count = re.subn(
        r'(?<=src="profile/sitepulse\.svg\?v=)[a-f0-9]{64}(?=")', digest, text
    )
    if count != 1:
        raise ValueError("Expected one SitePulse image reference")
    text, count = re.subn(r'(?<=alt="Download SitePulse )[^ "]+(?= —)', version, text)
    if count != 1:
        raise ValueError("Expected one SitePulse download label")

    # The workflow stages the panel only after both files are ready.
    temporary = readme.with_suffix(".md.tmp")
    temporary.write_bytes(text.encode("utf-8"))
    PANEL.write_bytes(data)
    temporary.replace(readme)


if __name__ == "__main__":
    main()
