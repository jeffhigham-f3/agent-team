#!/usr/bin/env python3
"""Draw the README's images: the banner, the org chart and the agents' avatars.

  python3 docs/images/build.py [OUT_DIR]

The robots are read from presentation/index.html, which is the artwork's one
home. The banner and the org chart come in a light and a dark version, which
the README picks between by the reader's GitHub theme. A test checks that the
committed files match this script's output, so run it after changing either.
Text uses system fonts: GitHub shows an SVG as an image, which can't load any.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PRESENTATION = os.path.join(HERE, "..", "..", "presentation", "index.html")
SANS = "system-ui, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
AVATARS = ("you", "lead", "pm", "builder", "code-review", "devops", "design")
THEMES = {      # the presentation's own light and dark colours
    "light": {"bg": "#fbf6ed", "card": "#ffffff", "line": "#d2d1d4", "ink": "#000000", "ink2": "#413a4d",
              "accent": "#1d4ed8", "tint": "#dbeafe", "you": "#1d4ed8", "on_you": "#ffffff"},
    "dark": {"bg": "#05141c", "card": "#0a2330", "line": "#2b4654", "ink": "#f4f2f6", "ink2": "#b7b2c4",
             "accent": "#60a5fa", "tint": "#1b3a5c", "you": "#60a5fa", "on_you": "#05141c"},
}
# key, name, what it does, tag
LEADS = (("lead", "Lead Agent", "Runs the team", "required"),
         ("pm", "Product Manager", "Runs the work on items", "core"))
TEAM = (("builder", "Builder Agents", "One per item", "core"),
        ("design", "Design Agent", "Designs the UI", "optional"),
        ("code-review", "Code Review Agent", "Reviews every PR", "optional"),
        ("devops", "DevOps Agent", "Merges and releases", "optional"))


def artwork():
    """{key: the avatar's inner SVG}, from the presentation's agent cards."""
    with open(PRESENTATION, encoding="utf-8") as f:
        html = f.read()
    found = {}
    for key in AVATARS:
        m = re.search(r'<svg class="avatar" [^>]*>\s*(<clipPath id="c-%s">.*?)</svg>' % key, html, re.S)
        found[key] = m.group(1).strip()
    return found


def svg(width, height, label, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" role="img" aria-label="{label}">\n{body}\n</svg>\n')


def robot(art, key, x, y, size):
    return f'<g transform="translate({x} {y}) scale({size / 64:g})">{art[key]}</g>'


def text(x, y, words, size, fill, weight=400, anchor="start", font=SANS, spacing=0):
    return (f'<text x="{x}" y="{y}" font-family="{font}" font-size="{size}" font-weight="{weight}" '
            f'letter-spacing="{spacing}" text-anchor="{anchor}" fill="{fill}">{words}</text>')


def banner(art, c):
    out = [f'<rect width="1200" height="380" rx="24" fill="{c["bg"]}"/>',
           text(64, 92, "CLAUDE CODE SKILL", 17, c["accent"], 600, font=MONO, spacing=2),
           text(60, 178, "Agent Team", 84, c["ink"], 800, spacing=-3),
           text(64, 236, "A team of Claude Code agents for your project.", 25, c["ink2"]),
           text(64, 272, "They do the work. You make the decisions.", 25, c["ink2"]),
           text(64, 326, "/agent-team", 23, c["accent"], 600, font=MONO)]
    for i, key in enumerate(("lead", "pm", "design")):
        out.append(robot(art, key, 726 + i * 124, 76, 104))
    for i, key in enumerate(("builder", "code-review", "devops")):
        out.append(robot(art, key, 726 + i * 124, 200, 104))
    return svg(1200, 380, "Agent Team: a team of Claude Code agents for your project. They do the work, "
                          "you make the decisions.", "\n".join(out))


def org_chart(art, c):
    w, h = 184, 178
    lines = f'fill="none" stroke="{c["accent"]}" stroke-width="2"'
    lead_x, team_x = (308, 692), tuple(206 + i * 196 for i in range(4))
    out = [f'<rect width="1000" height="660" rx="24" fill="{c["bg"]}"/>',
           f'<path d="M500 172V200M308 200H692M308 200V228M692 200V228" {lines}/>',
           f'<path d="M308 406V434M692 406V434M206 434H794" {lines}/>',
           f'<path d="{"".join(f"M{x} 434V460" for x in team_x)}" {lines}/>',
           f'<path d="M400 317H600" stroke="{c["accent"]}" stroke-width="4"/>',
           text(500, 306, "work together", 14, c["accent"], anchor="middle", font=MONO),
           f'<rect x="400" y="24" width="200" height="148" rx="16" fill="{c["you"]}"/>',
           robot(art, "you", 466, 38, 68),
           text(500, 130, "You", 18, c["on_you"], 700, "middle"),
           text(500, 153, "Make the decisions", 14, c["on_you"], anchor="middle")]
    boxes = [(x, 228, *p) for x, p in zip(lead_x, LEADS)] + [(x, 460, *p) for x, p in zip(team_x, TEAM)]
    for x, y, key, name, does, tag in boxes:
        solid = tag == "required"
        out += [f'<rect x="{x - w // 2}" y="{y}" width="{w}" height="{h}" rx="16" fill="{c["card"]}" '
                f'stroke="{c["line"]}"/>',
                robot(art, key, x - 32, y + 12, 64),
                text(x, y + 100, name, 17, c["ink"], 700, "middle"),
                text(x, y + 123, does, 14, c["ink2"], anchor="middle"),
                f'<rect x="{x - 42}" y="{y + 138}" width="84" height="24" rx="12" '
                f'fill="{c["accent"] if solid else c["tint"]}"/>',
                text(x, y + 154, tag, 13, c["on_you"] if solid else c["accent"], 600, "middle", MONO)]
    return svg(1000, 660, "Org chart. You make the decisions. The Lead Agent and the Product Manager Agent work "
                          "together and report to you. Below them: the Builder, Design, Code Review and DevOps "
                          "agents.", "\n".join(out))


def main(out_dir=HERE):
    art = artwork()
    files = {f"avatar-{k}.svg": svg(64, 64, f"The {k} avatar", art[k]) for k in AVATARS if k != "you"}
    for theme, colours in THEMES.items():
        files[f"banner-{theme}.svg"] = banner(art, colours)
        files[f"org-chart-{theme}.svg"] = org_chart(art, colours)
    for name, body in files.items():
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
            f.write(body)
    print(f"{len(files)} images written to {os.path.relpath(out_dir)}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
