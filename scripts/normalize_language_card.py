#!/usr/bin/env python3
"""Give the generated language card the same canvas as the stats card."""

from __future__ import annotations

import argparse
import re
import xml.etree.ElementTree as ET
from pathlib import Path

SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)


def normalize(path: Path, width: int = 500, height: int = 255) -> None:
    tree = ET.parse(path)
    root = tree.getroot()
    if root.tag != f"{{{SVG}}}svg":
        raise ValueError("input is not an SVG document")
    if not list(root):
        raise ValueError("SVG has no card content")
    language_cards = [node for node in root.iter() if node.get("data-testid") == "lang-items"]
    if len(language_cards) != 1:
        raise ValueError("expected one generated language legend")
    spacing = {25: 45, 50: 90, 75: 135}
    changed = {value: 0 for value in spacing}
    already_spaced = {value: 0 for value in spacing.values()}
    for node in language_cards[0].iter():
        transform = node.get("transform", "")
        match = re.fullmatch(r"translate\(0,\s*(25|50|75)\)", transform)
        labels = [child for child in node.iter() if child.get("data-testid") == "lang-name"]
        if match and len(labels) == 1:
            original = int(match.group(1))
            node.set("transform", f"translate(0, {spacing[original]})")
            changed[original] += 1
        spaced_match = re.fullmatch(r"translate\(0,\s*(45|90|135)\)", transform)
        if spaced_match and len(labels) == 1:
            already_spaced[int(spaced_match.group(1))] += 1
    if any(changed.values()) and any(already_spaced.values()):
        raise ValueError("language legend contains mixed compact and spaced rows")
    row_counts = already_spaced if any(already_spaced.values()) else {
        spacing[value]: count for value, count in changed.items()
    }
    if any(count > 2 for count in row_counts.values()):
        raise ValueError(f"unexpected language legend row layout: {row_counts}")
    if not any(row_counts.values()) and len([node for node in language_cards[0].iter() if node.get("data-testid") == "lang-name"]) > 2:
        raise ValueError(f"unexpected language legend row layout: {changed}")
    styles = [node for node in root.iter(f"{{{SVG}}}style")]
    if len(styles) != 1 or styles[0].text is None:
        raise ValueError("expected one generated style block")
    styles[0].text = styles[0].text.replace("#ddd;", "#30363D;").replace(
        'font: 400 11px "Segoe UI", Ubuntu, Sans-Serif;',
        'font: 400 13px "Segoe UI", Ubuntu, Sans-Serif;',
    )
    if 'font: 400 13px "Segoe UI", Ubuntu, Sans-Serif;' not in styles[0].text:
        raise ValueError("generated language legend font rule was not found")
    root.set("width", str(width))
    root.set("height", str(height))
    root.set("viewBox", f"0 0 {width} {height}")
    backgrounds = [node for node in root.iter(f"{{{SVG}}}rect") if node.get("data-testid") == "card-bg"]
    if len(backgrounds) != 1:
        raise ValueError("expected one generated card background")
    backgrounds[0].set("height", "99%")
    tree.write(path, encoding="utf-8", xml_declaration=False)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", type=Path)
    args = parser.parse_args()
    normalize(args.svg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
