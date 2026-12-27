"""Apply the profile's light palette to generated SVGs and refresh README hashes."""

import argparse
import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from profile_layout import layout

LIGHT_STYLES = {
    "streak.svg": """
    rect[fill="#161b22" i] { fill: #F6F8FA; }
    [stroke="#30363d" i] { stroke: #D0D7DE; }
    text[fill="#f0f6fc" i] { fill: #1F2328; }
    text[fill="#c9d1d9" i], text[fill="#8b949e" i] { fill: #57606A; }
    path[fill="#a9bdd0" i] { fill: #367C91; }
    text[fill="#a9bdd0" i] { fill: #1F2328; }
""",
    "stats.svg": """
    .card-bg { fill: #F6F8FA; stroke: #D0D7DE; }
    .header, .rank-text { fill: #1F2328; }
    .stat { fill: #57606A; }
    .icon { fill: #367C91; }
""",
    "top-langs.svg": """
    .card-bg { fill: #F6F8FA; stroke: #D0D7DE; }
    .header { fill: #1F2328; }
    .lang-name, .stat { fill: #57606A; }
    .progress-background { fill: #D0D7DE; }
""",
    "contributors.svg": """
    rect[fill="#161b22" i] { fill: #F6F8FA; }
    [stroke="#30363d" i] { stroke: #D0D7DE; }
    text, tspan[fill="#8b949e" i] { fill: #57606A; }
    .heading, .login { fill: #1F2328; }
    .value { fill: #1F2328; }
    .share { fill: #57606A; }
""",
}


def themed_svg(filename: str, source: str) -> str:
    """Reflow the upstream drawing before inserting its light palette."""
    if source.count("</style>") != 1:
        raise ValueError(f"{filename}: expected a single SVG style block")
    css = "@media (prefers-color-scheme: light) {" + LIGHT_STYLES[filename] + "}"
    # Replace our own rules on repeat runs, including after a palette change.
    start = "/* profile light palette */"
    if start in source:
        before, tail = source.split(start, 1)
        source = before + "</style>" + tail.split("</style>", 1)[1]
    source = layout(filename, source)
    result = source.replace("</style>", f"{start}\n  {css}\n</style>")
    ET.fromstring(result)
    return "\n".join(line.rstrip() for line in result.splitlines()) + "\n"


def update_cards(filenames: list[str]) -> None:
    readme = Path("README.md")
    text = readme.read_bytes().decode("utf-8")
    cards = {}
    for filename in filenames:
        path = Path("profile") / filename
        data = path.read_bytes()
        if filename in LIGHT_STYLES:
            data = themed_svg(filename, data.decode("utf-8")).replace("\r\n", "\n").encode()
            cards[path] = data
        elif filename != "metrics.svg":
            raise ValueError(f"Unknown profile card: {filename}")
        # Hash the LF-normalized content Git publishes on all platforms.
        digest = hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        pattern = r'((?:src|srcset)="(?:https://raw\.githubusercontent\.com/ayjed/ayjed/main/)?'
        pattern += re.escape(path.as_posix()) + r')(?:\?[^"]*)?(?=")'
        text, count = re.subn(pattern, rf"\1?v={digest}", text)
        expected = 2 if filename in {"stats.svg", "top-langs.svg"} else 1
        if count != expected:
            raise ValueError(f"Expected {expected} README references for {filename}, got {count}")

    for path, data in cards.items():
        if path.read_bytes() != data:
            path.write_bytes(data)
    if text.encode() != readme.read_bytes():
        readme.write_bytes(text.encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("filenames", nargs="+")
    update_cards(parser.parse_args().filenames)
