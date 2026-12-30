#!/usr/bin/env python3
"""The DevOps Agent's page: each release, what's in it, and how far it has got.

  releases.py html [--out PATH]
      Every release and hotfix the DevOps Agent was asked for: its
      proposal (version, kind, items, what's left out), each step it reported
      (prepared, tagged, uploaded, patched, promoted), per platform, and its
      over-the-air patches. Written to .agent-team/assets/releases.html from
      releases.html beside this tool.
  releases.py list
      The same as text: one release per line, with its furthest step.

The sources: the message log (release_request, release_proposal, released)
and the release notes in .agent-team/release/<version>.md.

Standard library only; Python 3.9+.
"""

import datetime as dt
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TYPES = ("release_request", "release_proposal", "released")
STEPS = ("proposed", "prepared", "tagged", "uploaded", "promoted")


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


def base(version):
    """'1.4.0+42' and '1.4.0' are one release."""
    return re.sub(r"\+.*$", "", version or "")


def releases():
    out, asked = {}, []
    get = lambda v: out.setdefault(base(v), {"version": base(v), "build": None, "kind": None, "reasons": "",
                                             "items": [], "left_out": [], "known_issues": None, "proposed": None,
                                             "steps": [], "platforms": {}, "patches": {}, "notes": False})
    for m in messages():
        body, t, at = m.get("body") or {}, m["type"], m.get("sent", "")
        if t == "release_request":
            asked.append({"at": at, "kind": body.get("kind"), "asked": body.get("asked")})
        elif t == "release_proposal":
            r = get(body.get("version"))
            build = re.search(r"\+(.+)$", body.get("version") or "")
            r.update({"build": build.group(1) if build else r["build"], "kind": body.get("kind"),
                      "reasons": body.get("reasons", ""), "items": body.get("items") or [],
                      "left_out": body.get("left_out") or [], "known_issues": body.get("known_issues"), "proposed": at})
            r["steps"].append({"at": at, "step": "proposed", "platform": None, "detail": body.get("reasons", "")})
        elif t == "released":
            version, step, platform = body.get("version") or "", body.get("step"), body.get("platform")
            patch = re.search(r"-patch\.(\d+)$", version)
            r = get(re.sub(r"-patch\.\d+$", "", version))
            r["steps"].append({"at": at, "step": step, "platform": platform, "detail": body.get("detail", ""),
                               "patch": int(patch.group(1)) if patch else None})
            if patch:
                p = r["patches"].setdefault(patch.group(1), {"n": int(patch.group(1)), "steps": []})
                p["steps"].append({"at": at, "step": step, "platform": platform, "detail": body.get("detail", "")})
            elif platform and step in STEPS:
                now = r["platforms"].get(platform)
                if now is None or STEPS.index(step) >= STEPS.index(now):
                    r["platforms"][platform] = step
    for r in out.values():
        r["notes"] = os.path.exists(os.path.join(root(), "release", f"{r['version']}.md"))
        done = [s["step"] for s in r["steps"] if s["step"] in STEPS and not s.get("patch")]
        r["stage"] = max(done, key=STEPS.index) if done else "proposed"
        if r["platforms"]:                                  # live only when every platform is: the slowest one counts
            r["stage"] = min(r["platforms"].values(), key=STEPS.index)
        r["patches"] = sorted(r["patches"].values(), key=lambda p: p["n"])
    return sorted(out.values(), key=lambda r: [int(x) if x.isdigit() else x for x in re.split(r"[.]", r["version"])],
                  reverse=True), asked


def load_assets():
    for folder in ("a-team", "team"):
        path = os.path.join(HERE, "..", folder, "assets.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("agent_team_assets", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise SystemExit("releases.py: assets.py not found beside the team skill")


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else (None, [])
    opts = dict(zip(rest[0::2], rest[1::2])) if len(rest) % 2 == 0 else None
    if cmd == "list" and not rest:
        for r in releases()[0]:
            plats = ", ".join(f"{p} {s}" for p, s in sorted(r["platforms"].items())) or "-"
            print(f"{r['version']}\t{r['stage']}\t{plats}\t{len(r['patches'])} patches")
        return 0
    if cmd == "html" and opts is not None and set(opts) <= {"--out"}:
        items, asked = releases()
        data = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "releases": items, "asked": asked,
                "steps": list(STEPS)}
        out = load_assets().render(os.path.join(HERE, "releases.html"), data, opts.get("--out"), name="releases",
                                   title="Releases")
        print(f"{len(items)} releases -> {os.path.relpath(out, main_checkout())}")
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
