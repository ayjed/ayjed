"""Responsive drawing layouts for the upstream stats, languages and streak SVGs."""

import html
import xml.etree.ElementTree as ET

FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", "Noto Sans", Helvetica, Arial, sans-serif'
ET.register_namespace("", "http://www.w3.org/2000/svg")


def markup(node: ET.Element) -> str:
    return ET.tostring(node, encoding="unicode").strip()


def panel(source: str, body: str, css: str, *, streak: bool = False) -> str:
    """Use intrinsic card sizes so GitHub can wrap the two half-width cards."""
    root = ET.fromstring(source)
    width, height = ("100%", 160) if streak else ("100%", 224)
    fallback = "GitHub Streak Statistics" if streak else "Most Used Languages"
    title = html.escape(root.findtext("{*}title") or fallback)
    description = root.findtext("{*}desc") or " ".join(" ".join(node.itertext()).strip() for node in root.iterfind(".//{*}text"))
    styles = root.findtext("{*}style") or ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" role="img" aria-labelledby="title" data-layout="fluid">
<title id="title">{title}</title>
<desc>{html.escape(description)}</desc>
<style>
{styles.strip()}
    text {{ font-family: {FONT}; }}
    .card-bg {{ width: calc(100% - 1px); }}
{css}
</style>
<rect class="card-bg" x=".5" y=".5" height="{height - 1}" rx="8" fill="#161B22" stroke="#30363D"/>
{body}
</svg>
"""


def streak_card(source: str) -> str:
    root = ET.fromstring(source)
    labels = list(root.iterfind(".//{*}text"))
    if len(labels) != 9:
        raise ValueError("Unexpected streak fields")
    ring = root.find(".//{*}circle")
    if ring is None or root.find(".//{*}mask") is None:
        raise ValueError("Missing streak ring or mask")
    ring.set("cx", "0")
    fire = root.findall(".//{*}path")[-1]
    # Keep the upstream flame, mask and count animation centred as a unit.
    body = [
        markup(root.find(".//{*}mask")).replace('cx="247.5"', 'cx="0"').replace('cy="32"', 'cy="19"').replace('<rect ', '<rect x="-247.5" '),
        '<g stroke="#30363D"><line x1="33.333%" x2="33.333%" y1="28" y2="132"/>'
        '<line x1="66.667%" x2="66.667%" y1="28" y2="132"/></g>',
    ]
    for column, (number, label, date) in enumerate(((0, 1, 2), (5, 3, 4), (6, 7, 8))):
        body.append(f'<svg x="{(column + .5) * 100 / 3:g}%" overflow="visible">')
        if column == 1:
            body.extend([
                '<g class="ring"><g mask="url(#mask_out_ring_behind_fire)">',
                markup(ring), '</g>',
                '<g transform="translate(0 7)" style="opacity:0; animation:fadein .5s .6s forwards">',
                markup(fire), '</g></g>',
            ])
        for index, kind, y in ((number, "count", 64), (label, "caption", 110), (date, "dates", 135)):
            node = labels[index]
            node.text = (node.text or "").strip()
            node.set("class", kind)
            node.set("y", str(y))
            if kind == "caption":
                node.set("class", "caption full")
                body.append(markup(node))
                node.set("class", "caption split")
                first, last = node.text.split(" ", 1)
                node.text = first
                node.set("y", "96")
                body.append(markup(node))
                node.text = last
                node.set("y", "109")
            if kind == "dates" and " - " in node.text:
                first, last = node.text.split(" - ", 1)
                node.set("class", "dates wide")
                body.append(markup(node))
                node.set("class", "dates narrow")
                node.set("y", "128")
                node.text = first
                body.append(markup(node))
                node.set("y", "143")
                node.text = "– " + last
            body.append(markup(node))
        body.append("</svg>")
    return panel(source, "\n".join(body), """
    .narrow, .split { display: none; }
    .ring { transform: translateY(1px) scale(.94); }
    @media(max-width: 510px) {
        .wide { display: none; }
        .narrow { display: inline; }
        .ring { transform: translateY(17px) scale(.71); }
        .dates { font-size: 11px; }
        .caption { font-size: 11.5px; }
        .count { font-size: 23px; }
    }
    @media(max-width: 365px) {
        .caption { font-size: 11px; }
        .full { display: none; }
        .split { display: inline; }
        .ring { transform: translateY(24px) scale(.56); }
    }
    @media(max-width: 290px) {
        .caption { font-size: 10.5px; }
        .dates { font-size: 10px; }
        .count { font-size: 20px; }
    }""", streak=True)


def half_card(source: str, *, languages: bool) -> str:
    root = ET.fromstring(source)
    heading = root.find(".//*[@data-testid='header']")
    if heading is None:
        raise ValueError("Missing generated card heading")
    heading.set("x", "17")
    heading.set("y", "29")
    body = [markup(heading)]
    css = """
    .header { font-size: 15px; }
    """
    if languages:
        items = root.find(".//*[@data-testid='lang-items']")
        if items is None or items.find("{*}g") is None:
            raise ValueError("Missing language legend")
        legend = items.find("{*}g")
        columns = list(legend)
        if len(columns) != 2:
            raise ValueError("Unexpected language columns")
        items.remove(legend)
        body.append('<svg x="5%" width="90%" y="48" height="7" viewBox="0 0 450 8" preserveAspectRatio="none">')
        body.extend(markup(child) for child in items)
        body.append("</svg>")
        for x, col in zip((5, 54), columns):
            body.append(f'<svg x="{x}%" y="75" overflow="visible">')
            for i, row in enumerate(col):
                row.set("transform", f"translate(0 {i * 38})")
                body.append(markup(row))
            body.append("</svg>")
        css += """
    .lang-name { font-size: 13px; }

    @media(max-width: 345px) { .lang-name { font-size: 12px; } }
    @media(max-width: 280px) { .lang-name { font-size: 10.5px; } }"""
    else:
        rank = root.find(".//*[@data-testid='rank-circle']")
        if rank is None:
            raise ValueError("Missing generated grade")
        rank.set("transform", "translate(10 -8)")
        body.extend(['<svg x="81%" class="grade" overflow="visible">', markup(rank), '</svg>'])
        rows = root.findall(".//{*}g[@class='stagger']")
        if not rows:
            raise ValueError("Missing GitHub statistics")
        spacing = min(26, 148 / max(1, len(rows) - 1))
        for i, row in enumerate(rows):
            row.set("transform", f"translate(15 {54 + i * spacing:g})")
            label, number = row.findall("{*}text")
            label.set("x", "22")
            number.set("x", "59%")
            number.set("text-anchor", "end")
            number.set("class", "stat amount")
            body.append(markup(row))
        css += """
    .stat { font-size: 12.5px; font-weight: 400; }
    .amount { font-weight: 600; }
    .grade > g { transform: translate(10px,112px); }
    @media(max-width: 391px) {
        .grade > g { transform: translate(6vw,26px) scale(.49) translate(10px,-8px); }
        .amount { transform: translateX(29%); }
    }
    @media(max-width: 277px) {
        .stat { font-size: 11px; }
        .header { font-size: 14px; }
    }"""
    return panel(source, "\n".join(body), css)


def layout(filename: str, source: str) -> str:
    if 'data-layout="fluid"' in source:
        return source
    if filename == "streak.svg":
        return streak_card(source)
    if filename in {"stats.svg", "top-langs.svg"}:
        return half_card(source, languages=filename == "top-langs.svg")
    return source
