#!/usr/bin/env python3
"""Shared parts of every agent's page: one visual asset per agent, generated
from its own Markdown or CSV state and published with the Artifact tool.

  assets.py link NAME [URL]
      With URL, record NAME's published link (the first publish). Without
      it, print the link, or exit 1 if there's none yet, so the agent knows
      to publish a new page instead of republishing.
  assets.py links
      Every recorded page, one per line: name, link, last recorded.

Pages and their links live in <main checkout>/.agent-team/assets/ (personal,
never committed); the links are in links.md. A generator calls render() with
its own template, which takes the shared theme at /*THEME*/, its data at
/*DATA*/null and, optionally, a title at __TITLE__.

Standard library only; Python 3.9+.
"""

import datetime as dt
import json
import os
import re
import subprocess
import sys

# Every page's colours, in both themes, so the agents' pages look like one set.
THEME = """
:root {
  --paper: #f4f6f9; --sheet: #ffffff; --ink: #141822; --ink-2: #444b5c; --ink-3: #737b8e; --rule: #dde2ea;
  --accent: #2b45c9; --accent-soft: #e6eafb;
  --wait: #9a5300; --wait-soft: #fff1df; --done: #0d6b3c; --done-soft: #e3f6ea; --risk: #a02513; --risk-soft: #fdecea;
  --closed: #6b7280; --closed-soft: #eef0f3;
  --f-display: "Bricolage Grotesque", "Avenir Next", system-ui, sans-serif;
  --f-body: "IBM Plex Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
  --f-mono: "IBM Plex Mono", ui-monospace, "SF Mono", Menlo, monospace;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --paper: #0f121a; --sheet: #171b26; --ink: #eef1f7; --ink-2: #bcc3d2; --ink-3: #8a93a6; --rule: #2a3040;
  --accent: #8ea0ff; --accent-soft: #232a4a;
  --wait: #ffb15c; --wait-soft: #2e2214; --done: #5fd896; --done-soft: #12291d; --risk: #ff8e8e; --risk-soft: #2c1214;
  --closed: #9aa1ae; --closed-soft: #222631; color-scheme: dark; } }
:root[data-theme="dark"] {
  --paper: #0f121a; --sheet: #171b26; --ink: #eef1f7; --ink-2: #bcc3d2; --ink-3: #8a93a6; --rule: #2a3040;
  --accent: #8ea0ff; --accent-soft: #232a4a;
  --wait: #ffb15c; --wait-soft: #2e2214; --done: #5fd896; --done-soft: #12291d; --risk: #ff8e8e; --risk-soft: #2c1214;
  --closed: #9aa1ae; --closed-soft: #222631; color-scheme: dark; }
* { box-sizing: border-box; }
body { background: var(--paper); color: var(--ink); font: 15px/1.55 var(--f-body); }
.wrap { max-width: 1040px; margin: 0 auto; padding-block: 40px 64px;
  padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px));
  display: grid; gap: 32px; }
a { color: var(--accent); }
a:focus-visible, button:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
header .eyebrow { font: 600 12px/1 var(--f-mono); letter-spacing: .08em; text-transform: uppercase; color: var(--accent); }
header h1 { margin: 10px 0 6px; font: 800 clamp(32px, 6vw, 48px)/1 var(--f-display); letter-spacing: -.02em; text-wrap: balance; }
header p { margin: 0; color: var(--ink-3); font-size: 14px; }
h2 { margin: 0 0 14px; font: 600 22px/1.2 var(--f-display); }
.summary { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 1px; background: var(--rule);
  border: 1px solid var(--rule); border-radius: 14px; overflow: hidden; }
.stat { background: var(--sheet); padding: 18px 20px; display: grid; gap: 4px; }
.stat b { font: 800 30px/1 var(--f-display); font-variant-numeric: tabular-nums; }
.stat span { font-size: 13px; color: var(--ink-3); }
.stat.wait b { color: var(--wait); } .stat.done b { color: var(--done); } .stat.risk b { color: var(--risk); }
.tag { font: 600 11px var(--f-mono); letter-spacing: .04em; text-transform: uppercase; border-radius: 6px; padding: 3px 7px; white-space: nowrap; }
.empty { color: var(--ink-3); background: var(--sheet); border: 1px dashed var(--rule); border-radius: 12px; padding: 16px 20px; }
"""
FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;'
         '12..96,800&family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:ital,wght@0,400;0,600;1,400&display=swap">')


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def root():
    return os.path.join(main_checkout(), ".agent-team", "assets")


def render(template, data, out=None, name="page", title=None):
    """Write one page from a template beside its generator. Returns its path."""
    with open(template, encoding="utf-8") as f:
        page = f.read()
    page = page.replace("/*FONTS*/", FONTS).replace("/*THEME*/", THEME)
    if title is not None:
        from html import escape
        page = page.replace("__TITLE__", escape(title))
    page = page.replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = out or os.path.join(root(), f"{name}.html")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    return out


def links_path():
    return os.path.join(root(), "links.md")


def read_links():
    """{name: (link, recorded)} from links.md."""
    out = {}
    if os.path.exists(links_path()):
        with open(links_path(), encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^\| ([\w-]+) \| (\S+) \| ([^|]+) \|$", line.strip())
                if m and m.group(1) != "Page":
                    out[m.group(1)] = (m.group(2), m.group(3).strip())
    return out


def set_link(name, link):
    links = read_links()
    links[name] = (link, dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
    lines = ["# Published pages", "",
             "Each agent's page and the link it was published at, so republishing keeps the link. "
             "Written by `assets.py link`; personal and excluded from git.", "",
             "| Page | Link | Recorded |", "|---|---|---|"]
    lines += [f"| {n} | {u} | {t} |" for n, (u, t) in sorted(links.items())]
    os.makedirs(root(), exist_ok=True)
    with open(links_path(), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main(argv):
    if argv[:1] == ["links"]:
        for n, (u, t) in sorted(read_links().items()):
            print(f"{n}\t{u}\t{t}")
        return 0
    if argv[:1] == ["link"] and len(argv) in (2, 3) and re.fullmatch(r"[\w-]+", argv[1]):
        if len(argv) == 3:
            set_link(argv[1], argv[2])
            print(f"{argv[1]} -> {argv[2]}")
            return 0
        link = read_links().get(argv[1])
        if not link:
            return 1
        print(link[0])
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
