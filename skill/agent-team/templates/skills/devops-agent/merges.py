#!/usr/bin/env python3
"""The DevOps Agent's page: the merge flow, from the team's message log.

  merges.py html [--out PATH]
      Every PR the DevOps Agent was asked to merge, in its current stage:
      waiting, held, blocked, merged with cleanup pending, or done, with
      each PR's events (requested, CI failed, blocked, released, merged,
      cleaned up). Written to .agent-team/assets/merges.html from
      merges.html beside this tool.
  merges.py list
      The same flow as text: one PR per line, with its stage.

The source is .agent-team/team/messages.jsonl: merge_request, merged,
merge_blocked, hold_released, ci_failed and cleanup_done. Nothing is asked
of GitHub, so the page shows what the team knows, as of its last message.

Standard library only; Python 3.9+.
"""

import datetime as dt
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TYPES = ("merge_request", "merged", "merge_blocked", "hold_released", "ci_failed", "cleanup_done")
STAGES = ("waiting", "held", "blocked", "merged", "done")


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def messages():
    """Merge-flow messages in the order they were sent, each once."""
    path = os.path.join(main_checkout(), ".agent-team", "team", "messages.jsonl")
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


def base(title):
    return (title or "").split(" · ", 1)[-1]


def flow():
    """{pr: {...}} from the log: each PR's request, events and stage."""
    prs, by_branch = {}, {}
    for m in messages():
        body, t, at = m.get("body") or {}, m["type"], m.get("sent", "")
        if t == "merge_request":
            pr = prs.setdefault(body.get("pr"), {"pr": body.get("pr"), "events": [], "merged": None, "cleaned": False})
            pr.update({"branch": body.get("branch"), "from": base(m.get("from")), "item": m.get("item"),
                       "requested": at, "reviewed_sha": body.get("reviewed_sha"), "hold_until": body.get("hold_until"),
                       "blocked": None, "held": bool(body.get("hold_until"))})
            by_branch[body.get("branch")] = pr
            pr["events"].append({"at": at, "kind": "requested",
                                 "text": f"requested by {base(m.get('from'))}" + (f", held until {body['hold_until']}" if body.get("hold_until") else "")})
        elif t in ("merged", "merge_blocked", "ci_failed") and body.get("pr") in prs:
            pr = prs[body["pr"]]
            if t == "merged":
                pr.update({"merged": {"at": at, "sha": body.get("merge_sha")}, "blocked": None, "held": False})
                pr["events"].append({"at": at, "kind": "merged", "text": f"merged as {body.get('merge_sha')}"})
            elif t == "merge_blocked":
                pr["blocked"] = {"blocker": body.get("blocker"), "needed": body.get("needed")}
                pr["events"].append({"at": at, "kind": "blocked", "text": f"blocked: {body.get('blocker')}; {body.get('needed')}"})
            else:
                pr["events"].append({"at": at, "kind": "ci", "text": f"CI failed: {body.get('check')}; {body.get('needed')}"})
        elif t == "hold_released":
            for url in body.get("prs") or []:
                if url in prs:
                    prs[url]["held"] = False
                    prs[url]["events"].append({"at": at, "kind": "released", "text": f"hold released: {body.get('condition')}"})
        elif t == "cleanup_done" and body.get("branch") in by_branch:
            pr = by_branch[body["branch"]]
            pr["cleaned"] = True
            pr["events"].append({"at": at, "kind": "cleaned", "text": "cleaned up: " + ", ".join(body.get("removed") or [])
                                 + (f"; kept {body['kept']}" if body.get("kept") else "")})
    for pr in prs.values():
        pr["stage"] = ("done" if pr["merged"] and pr["cleaned"] else "merged" if pr["merged"]
                       else "blocked" if pr.get("blocked") else "held" if pr.get("held") else "waiting")
    return prs


def load_assets():
    for folder in ("a-team", "team"):
        path = os.path.join(HERE, "..", folder, "assets.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("agent_team_assets", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise SystemExit("merges.py: assets.py not found beside the team skill")


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else (None, [])
    opts = dict(zip(rest[0::2], rest[1::2])) if len(rest) % 2 == 0 else None
    if cmd == "list" and not rest:
        for pr in sorted(flow().values(), key=lambda p: STAGES.index(p["stage"])):
            print(f"{pr['stage']}\t{pr['pr']}\t{pr.get('branch') or '-'}")
        return 0
    if cmd == "html" and opts is not None and set(opts) <= {"--out"}:
        prs = list(flow().values())
        data = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "stages": list(STAGES), "prs": prs}
        out = load_assets().render(os.path.join(HERE, "merges.html"), data, opts.get("--out"), name="merges", title="Merge Flow")
        counts = {s: sum(1 for p in prs if p["stage"] == s) for s in STAGES}
        print(f"{len(prs)} PRs ({', '.join(f'{n} {s}' for s, n in counts.items() if n)}) -> "
              f"{os.path.relpath(out, main_checkout())}")
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
