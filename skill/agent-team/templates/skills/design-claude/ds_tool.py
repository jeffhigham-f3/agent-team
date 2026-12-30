#!/usr/bin/env python3
"""Fingerprint and diff copies of a Claude Design design system.

Used when Claude Design is the source of truth for design values and the
repo keeps a pinned, read-only copy. Both commands work on plain folders, so
they apply equally to the committed copy and to a fresh read of the
published system saved in a scratch folder.

  ds_tool.py fingerprint DIR
      Print JSON with two fingerprints:
        "all"     every file (what PULL.json records; "behind" means this differs)
        "values"  only what a build consumes: token values, and every file that
                  isn't prose (Markdown) or the system's own index metadata.
                  A republish that changes only README text or lastChange keeps
                  the same "values" fingerprint.
      and the hash of each file.

  ds_tool.py diff OLD_DIR NEW_DIR
      Print a Markdown change summary for a pull PR: tokens added, removed and
      changed (before -> after), then other files added, removed or changed,
      by name only. The last line is "value changes: yes" or "value changes: no".
      Exit status 0 either way.

  ds_tool.py contrast DIR TEXT BG [TEXT BG ...]
      Print a Markdown table of WCAG 2.x contrast ratios for each named pair
      of colour tokens, in every theme: the ratio, and pass or FAIL against
      4.5:1 (body text) and 3:1 (large text and UI parts). Reads hex, rgb()
      and {alias} values; alpha is ignored, and anything else is reported as
      unreadable rather than guessed.

Standard library only; Python 3.9+.
"""

import hashlib
import json
import os
import sys

# Files that never count as a value change: prose, and the copy's own records.
INDEX_FILES = {"design-system.json", "PULL.json"}
# Token fields that describe a token rather than define it.
NON_VALUE_KEYS = {"usage", "description", "lastChange", "meta"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def files_in(root):
    """Every file under root, relative, sorted; PULL.json is the copy's own record."""
    out = []
    for dirpath, _, names in os.walk(root):
        for name in names:
            rel = os.path.relpath(os.path.join(dirpath, name), root).replace(os.sep, "/")
            if rel != "PULL.json":
                out.append(rel)
    return sorted(out)


def find_tokens(root):
    """tokens.json at the root of the copy, or under project/ as in the artifact."""
    for rel in ("tokens.json", "project/tokens.json"):
        if os.path.exists(os.path.join(root, rel)):
            return rel
    return None


def flatten(node, prefix=""):
    """Token JSON -> {path: value}. List items with a "name" are keyed by name,
    so reordering tokens isn't a change; descriptive fields are dropped."""
    flat = {}
    if isinstance(node, dict):
        for key, value in node.items():
            if key in NON_VALUE_KEYS:
                continue
            flat.update(flatten(value, f"{prefix}.{key}" if prefix else key))
    elif isinstance(node, list):
        for i, value in enumerate(node):
            if isinstance(value, dict) and "name" in value:
                # A named token: key it by name, and keep everything but the name.
                rest = {k: v for k, v in value.items() if k != "name"}
                flat.update(flatten(rest, f"{prefix}[{value['name']}]"))
            else:
                flat.update(flatten(value, f"{prefix}[{i}]"))
    else:
        flat[prefix] = node
    return flat


def load_tokens(root):
    rel = find_tokens(root)
    if not rel:
        return {}
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        return flatten(json.load(f))


def counts_as_value(rel):
    name = rel.rsplit("/", 1)[-1]
    return not (rel.endswith(".md") or name in INDEX_FILES or name == "tokens.json")


def fingerprint(root):
    hashes = {}
    for rel in files_in(root):
        with open(os.path.join(root, rel), "rb") as f:
            hashes[rel] = sha(f.read())
    every = sha(json.dumps(hashes, sort_keys=True).encode())
    values = {"tokens": load_tokens(root),
              "files": {rel: h for rel, h in hashes.items() if counts_as_value(rel)}}
    return {"all": every[:16], "values": sha(json.dumps(values, sort_keys=True).encode())[:16], "files": hashes}


def diff(old_root, new_root):
    lines = []
    old_t, new_t = load_tokens(old_root), load_tokens(new_root)
    added = sorted(set(new_t) - set(old_t))
    removed = sorted(set(old_t) - set(new_t))
    changed = sorted(k for k in set(old_t) & set(new_t) if old_t[k] != new_t[k])
    lines.append("### Tokens")
    if not (added or removed or changed):
        lines.append("No token values changed.")
    for k in changed:
        lines.append(f"- changed `{k}`: `{old_t[k]}` -> `{new_t[k]}`")
    for k in added:
        lines.append(f"- added `{k}`: `{new_t[k]}`")
    for k in removed:
        lines.append(f"- removed `{k}` (was `{old_t[k]}`)")

    old_f, new_f = fingerprint(old_root)["files"], fingerprint(new_root)["files"]
    others = []
    for rel in sorted(set(old_f) | set(new_f)):
        if rel.rsplit("/", 1)[-1] == "tokens.json":
            continue
        if rel not in old_f:
            others.append((rel, "added"))
        elif rel not in new_f:
            others.append((rel, "removed"))
        elif old_f[rel] != new_f[rel]:
            others.append((rel, "changed"))
    lines.append("")
    lines.append("### Other files")
    if not others:
        lines.append("No other files changed.")
    for rel, what in others:
        lines.append(f"- {what}: `{rel}`")

    value_change = bool(added or removed or changed) or any(counts_as_value(rel) for rel, _ in others)
    lines.append("")
    lines.append(f"value changes: {'yes' if value_change else 'no'}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Contrast: WCAG 2.x ratios for named text/background colour token pairs
# --------------------------------------------------------------------------

def color_tokens(root):
    """{name: {theme: value}} for the Design System type's color family."""
    rel = find_tokens(root)
    if not rel:
        return {}, []
    with open(os.path.join(root, rel), encoding="utf-8") as f:
        color = json.load(f).get("color", {})
    themes = [t["id"] for t in color.get("themes", [])] or ["default"]
    out = {}
    for tok in color.get("tokens", []):
        value = tok.get("value")
        # A plain string is the first theme's value; a missing theme inherits the first.
        per = value if isinstance(value, dict) else {themes[0]: value}
        out[tok["name"]] = {th: per.get(th, per.get(themes[0])) for th in themes}
    return out, themes


def parse_color(value, tokens, theme, depth=0):
    """'#rgb', '#rrggbb(aa)', 'rgb(...)', 'rgba(...)' or a '{token}' alias ->
    (r, g, b) in 0..255, or None when it can't be read. Alpha is ignored."""
    if not isinstance(value, str) or depth > 8:
        return None
    v = value.strip().lower()
    if v.startswith("{") and v.endswith("}"):
        target = tokens.get(value.strip()[1:-1])
        return parse_color(target.get(theme) if target else None, tokens, theme, depth + 1)
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        if len(h) in (6, 8):
            try:
                return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
            except ValueError:
                return None
        return None
    if v.startswith("rgb"):
        inner = v[v.find("(") + 1:v.rfind(")")].replace(",", " ").replace("/", " ").split()
        try:
            return tuple(float(x[:-1]) * 2.55 if x.endswith("%") else float(x) for x in inner[:3])
        except ValueError:
            return None
    return None


def luminance(rgb):
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(root, pairs):
    tokens, themes = color_tokens(root)
    lines = ["| Text | Background | Theme | Ratio | AA text (4.5) | AA large text and UI (3.0) |",
             "|---|---|---|---|---|---|"]
    for fg, bg in pairs:
        for theme in themes:
            a = parse_color(tokens.get(fg, {}).get(theme), tokens, theme)
            b = parse_color(tokens.get(bg, {}).get(theme), tokens, theme)
            if a is None or b is None:
                missing = fg if a is None else bg
                lines.append(f"| `{fg}` | `{bg}` | {theme} | can't read `{missing}` | - | - |")
                continue
            hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
            ratio = (hi + 0.05) / (lo + 0.05)
            lines.append(f"| `{fg}` | `{bg}` | {theme} | {ratio:.2f}:1 | "
                         f"{'pass' if ratio >= 4.5 else 'FAIL'} | {'pass' if ratio >= 3.0 else 'FAIL'} |")
    return "\n".join(lines)


def main(argv):
    if len(argv) >= 4 and argv[0] == "contrast" and len(argv[2:]) % 2 == 0:
        pairs = list(zip(argv[2::2], argv[3::2]))
        print(contrast(argv[1], pairs))
        return 0
    if len(argv) == 2 and argv[0] == "fingerprint":
        print(json.dumps(fingerprint(argv[1]), indent=2, sort_keys=True))
        return 0
    if len(argv) == 3 and argv[0] == "diff":
        print(diff(argv[1], argv[2]))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
