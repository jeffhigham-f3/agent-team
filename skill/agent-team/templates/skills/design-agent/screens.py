#!/usr/bin/env python3
"""The Design Agent's page: each design request, from brief to approval to QA.

  screens.py html [--out PATH]
      Every item the Design Agent was asked to design or check, with its
      screens and stage (requested, briefed, approved, in QA, QA passed,
      QA differences), its brief, its approved reference and PR, and its
      QA result, plus the design system's current-or-behind line. Written
      to .agent-team/assets/screens.html from screens.html beside this tool.
  screens.py list
      The same as text: one item per line, with its stage and screens.

The sources: the message log (design_request, design_approved,
design_qa_request, design_qa_result), the briefs in .agent-team/design/briefs/,
and .agent-team/design/system-status.json when the design system is pulled.

Standard library only; Python 3.9+.
"""

import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TYPES = ("design_request", "design_approved", "design_qa_request", "design_qa_result")
STAGES = ("requested", "briefed", "approved", "in_qa", "qa_passed", "qa_differences")


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def root():
    return os.path.join(main_checkout(), ".agent-team")


def messages():
    path = os.path.join(root(), "team", "messages.jsonl")
    seen = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    msg = json.loads(line)["msg"]
                except (ValueError, KeyError, TypeError):
                    continue
                if msg.get("type") in TYPES and msg.get("id"):
                    seen.setdefault(msg["id"], msg)
    return sorted(seen.values(), key=lambda m: m.get("sent", ""))


def brief(item):
    """The brief's title and first lines, or None."""
    path = os.path.join(root(), "design", "briefs", f"{item}.md")
    if not item or not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        lines = [l.rstrip() for l in f]
    title = next((l[2:].strip() for l in lines if l.startswith("# ")), item)
    body = [l for l in lines if l.strip() and not l.startswith("#")][:4]
    return {"title": title, "lines": body}


def designs():
    """{item: {...}} from the log and the briefs."""
    items, qa_by_id = {}, {}
    get = lambda key: items.setdefault(key, {"item": key, "screens": [], "events": [], "approved": None,
                                              "qa": None, "pr": None, "waiting": None})
    for m in messages():
        body, t, at = m.get("body") or {}, m["type"], m.get("sent", "")
        key = m.get("item") or body.get("story_path") or m["id"]
        if t == "design_qa_result" and m.get("re") in qa_by_id:
            key = qa_by_id[m["re"]]
        d = get(key)
        for s in body.get("screens") or []:
            if s not in d["screens"]:
                d["screens"].append(s)
        if t == "design_request":
            d.update({"requested": at, "waiting": body.get("waiting"), "states": body.get("states") or [],
                      "story": body.get("story_path")})
            d["events"].append({"at": at, "kind": "requested", "text": f"requested, for {body.get('waiting') or 'the team'}"})
        elif t == "design_approved":
            d["approved"] = {"at": at, "reference": body.get("reference"), "pr": body.get("pr")}
            d["events"].append({"at": at, "kind": "approved", "text": "approved: " + (body.get("reference") or "")})
        elif t == "design_qa_request":
            qa_by_id[m["id"]] = key
            d["pr"] = body.get("pr")
            d["qa"] = {"at": at, "result": None, "differences": []}
            d["events"].append({"at": at, "kind": "qa", "text": f"design QA asked for {body.get('pr')}"})
        elif t == "design_qa_result":
            d["qa"] = {"at": at, "result": body.get("result"), "differences": body.get("differences") or []}
            d["events"].append({"at": at, "kind": "qa_" + (body.get("result") or ""), "text": f"design QA: {body.get('result')}"})
    for d in items.values():
        d["brief"] = brief(d["item"])
        qa = d["qa"]
        d["stage"] = ("qa_passed" if qa and qa["result"] == "passed" else "qa_differences" if qa and qa["result"]
                      else "in_qa" if qa else "approved" if d["approved"] else "briefed" if d["brief"] else "requested")
    return items


def system_status():
    path = os.path.join(root(), "design", "system-status.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        return None


def load_assets():
    for folder in ("a-team", "team"):
        path = os.path.join(HERE, "..", folder, "assets.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("agent_team_assets", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise SystemExit("screens.py: assets.py not found beside the team skill")


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else (None, [])
    opts = dict(zip(rest[0::2], rest[1::2])) if len(rest) % 2 == 0 else None
    if cmd == "list" and not rest:
        for d in sorted(designs().values(), key=lambda d: STAGES.index(d["stage"])):
            print(f"{d['stage']}\t{d['item']}\t{', '.join(d['screens']) or '-'}")
        return 0
    if cmd == "html" and opts is not None and set(opts) <= {"--out"}:
        items = list(designs().values())
        data = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "items": items, "system": system_status()}
        out = load_assets().render(os.path.join(HERE, "screens.html"), data, opts.get("--out"), name="screens", title="Design")
        print(f"{len(items)} items -> {os.path.relpath(out, main_checkout())}")
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
