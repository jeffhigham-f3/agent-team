#!/usr/bin/env python3
"""The lead's decision inbox: every decision put to the user, with a stable ID.

The inbox is <main checkout>/.agent-team/team/inbox.md (personal, never
committed), written only by this tool. It has three tables: Open, Answered
and Closed. IDs (D1, D2, ...) are given here, never reused or renumbered.

  inbox.py add "QUESTION" --rec "RECOMMENDATION" --waiting "WHO" [--stop-and-ask]
      Open a decision and print its new ID: one more than the highest ID
      in any table.
  inbox.py answer ID "THE USER'S WORDS"
      Move an open decision to Answered, with the user's words exactly as
      given, and the time.
  inbox.py supersede ID "WHAT SETTLED IT"
      Move an open decision to Closed when events settled it without an
      answer in words (the user started the sessions it asked about, say).
      It never counts as the user's approval: a stop-and-ask decision
      can't be superseded, only answered.
  inbox.py list [--all]
      The open decisions, one per line (ID, question, recommendation,
      waiting, stop-and-ask). --all adds the Answered and Closed tables.
  inbox.py show ID
      One decision, from whichever table holds it, as JSON.
Exit codes: 0 ok; 1 no such open decision; 2 usage error; 4 refused (a
stop-and-ask decision can't be superseded).
Standard library only; Python 3.9+.
"""

import datetime as dt
import json
import os
import re
import subprocess
import sys

TABLES = {
    "Open": ["ID", "Question", "Recommendation", "Waiting", "Stop-and-ask"],
    "Answered": ["ID", "Question", "The user's answer, word for word", "Answered"],
    "Closed": ["ID", "Question", "Settled by", "Closed"],
}
INTRO = ("Kept by the lead with `inbox.py` (`.agent-team/skills/a-team/lead-duties.md`, \"How you report\"). "
         "Every decision put to the user gets an ID (D1, D2, ...) when it first appears and keeps it; "
         "IDs are never reused or renumbered. Edit it only through `inbox.py`. "
         "This file is personal and excluded from git.")
ID = re.compile(r"^D(\d+)$")


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def inbox_path():
    return os.path.join(main_checkout(), ".agent-team", "team", "inbox.md")


def now():
    return dt.datetime.now().replace(second=0, microsecond=0).isoformat(sep=" ")[:16]


def cells(line):
    """A Markdown table row's cells, with escaped pipes restored."""
    inner = line.strip()[1:-1]
    parts, cur, i = [], "", 0
    while i < len(inner):
        if inner[i] == "\\" and i + 1 < len(inner) and inner[i + 1] == "|":
            cur += "|"
            i += 2
            continue
        if inner[i] == "|":
            parts.append(cur.strip())
            cur = ""
        else:
            cur += inner[i]
        i += 1
    parts.append(cur.strip())
    return parts


def esc(text):
    return " ".join(str(text).split()).replace("|", "\\|")


def load(path):
    """Rows per table."""
    tables = {name: [] for name in TABLES}
    if not os.path.exists(path):
        return tables
    current = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            head = re.match(r"^##\s+(\w+)", line)
            if head:
                current = head.group(1) if head.group(1) in TABLES else None
                continue
            if current and line.strip().startswith("|"):
                row = cells(line)
                if row and ID.match(row[0]):
                    width = len(TABLES[current])
                    tables[current].append((row + [""] * width)[:width])
    return tables


def save(path, tables):
    lines = ["# Decision inbox", "", INTRO, ""]
    for name, cols in TABLES.items():
        lines += [f"## {name}", "", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        lines += ["| " + " | ".join(esc(c) for c in row) + " |" for row in tables[name]]
        lines.append("")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.replace(tmp, path)


def next_id(tables):
    nums = [int(ID.match(r[0]).group(1)) for rows in tables.values() for r in rows]
    return f"D{max(nums, default=0) + 1}"


def take_open(tables, did):
    for i, row in enumerate(tables["Open"]):
        if row[0] == did:
            return tables["Open"].pop(i)
    return None


def main(argv):
    if not argv:
        sys.stderr.write(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    opts, args, flags = {}, [], set()
    while rest:
        if rest[0] == "--stop-and-ask" or rest[0] == "--all":
            flags.add(rest.pop(0)[2:])
        elif rest[0].startswith("--") and len(rest) > 1:
            opts[rest[0][2:]] = rest[1]
            rest = rest[2:]
        else:
            args.append(rest.pop(0))
    path = inbox_path()
    tables = load(path)
    if cmd == "add" and len(args) == 1 and "rec" in opts and "waiting" in opts:
        did = next_id(tables)
        tables["Open"].append([did, args[0], opts["rec"], opts["waiting"],
                               "yes" if "stop-and-ask" in flags else "no"])
        save(path, tables)
        print(did)
        return 0
    if cmd in ("answer", "supersede") and len(args) == 2 and ID.match(args[0]):
        did, text = args
        row = next((r for r in tables["Open"] if r[0] == did), None)
        if not row:
            sys.stderr.write(f"inbox.py: {did} isn't an open decision.\n")
            return 1
        if cmd == "supersede" and row[4] == "yes":
            sys.stderr.write(f"inbox.py: {did} is a stop-and-ask decision. It needs the user's answer; "
                             "it can't be closed by events.\n")
            return 4
        take_open(tables, did)
        if cmd == "answer":
            tables["Answered"].append([did, row[1], text, now()])
        else:
            tables["Closed"].append([did, row[1], text, now()])
        save(path, tables)
        print(f"{did} {'answered' if cmd == 'answer' else 'closed: superseded'}")
        return 0
    if cmd == "list" and not args:
        for name in (TABLES if "all" in flags else ["Open"]):
            for row in tables[name]:
                prefix = "" if name == "Open" else f"{name}\t"
                print(prefix + "\t".join(row))
        return 0
    if cmd == "show" and len(args) == 1:
        for name, rows in tables.items():
            for row in rows:
                if row[0] == args[0]:
                    print(json.dumps({"table": name, **dict(zip(TABLES[name], row))}, indent=2))
                    return 0
        return 1
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
