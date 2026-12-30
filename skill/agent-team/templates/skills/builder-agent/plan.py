#!/usr/bin/env python3
"""The Builder's plan file, and the Builder's page.

  plan.py new ITEM --branch BRANCH [--title TITLE]
      Write .agent-team/team/plans/<ITEM>.md with the fixed headings: the
      item and title, Branch and Status lines, a Criteria table, Screens,
      Tests, Decisions and History. Refuses if the plan already exists.
  plan.py approve ITEM --words WORDS
      Set the plan's Status to approved and add the user's words to its History.
  plan.py revise ITEM --why WHY
      Set the plan's Status to revised, waiting for approval again, and say why.
  plan.py show ITEM
      Print the plan's path and Status, for a restarted Builder.
  plan.py html [--out PATH]
      Every plan with its criteria and their evidence, its review rounds and
      its PR's progress from the log. Written to .agent-team/assets/builds.html
      from plan.html beside this tool.
  plan.py list
      The same as text: one plan per line, with its stage and branch.

The sources: the plans, the evidence folders (.agent-team/team/evidence/<item>/,
file names only: screenshots are never published), the review files
(.agent-team/team/reviews/<branch-slug>.md) and the message log.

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
TYPES = ("assign", "plan_ready", "state", "review_request", "review_result", "merge_request",
         "merged", "merge_blocked", "ci_failed", "hold_released", "cleanup_done")
STAGES = ("planning", "building", "pr_open", "changes", "reviewed", "merging", "blocked", "merged", "done")


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def team_dir(*parts):
    return os.path.join(main_checkout(), ".agent-team", "team", *parts)


def plan_path(item):
    if not re.fullmatch(r"[A-Za-z0-9._-]+", item or ""):
        raise SystemExit(f"plan.py: {item!r} isn't an item id")
    return team_dir("plans", f"{item}.md")


def now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def new(item, branch, title=None):
    path = plan_path(item)
    if os.path.exists(path):
        raise SystemExit(f"plan.py: {os.path.relpath(path, main_checkout())} already exists")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = "\n".join([
        f"# {item}: {title or 'what it delivers'}",
        f"- Branch: {branch}",
        "- Status: draft",
        "",
        "## Criteria",
        "| # | Criterion | How it's met | How it's checked | Evidence |",
        "|---|---|---|---|---|",
        "",
        "## Screens",
        "",
        "## Tests",
        "",
        "## Decisions",
        "",
        "## History",
        f"- {now()} · written",
        ""])
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def set_status(item, status, line):
    path = plan_path(item)
    if not os.path.exists(path):
        raise SystemExit(f"plan.py: no plan for {item}; start one with `plan.py new`")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    text = re.sub(r"(?m)^- Status: .*$", f"- Status: {status}", text, count=1)
    if not re.search(r"(?m)^## History", text):
        text = text.rstrip("\n") + "\n\n## History\n"
    text = text.rstrip("\n") + f"\n- {now()} · {line}\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def parse(text, item):
    """One plan file -> {item, title, branch, status, criteria, screens, tests, decisions, history}."""
    plan = {"item": item, "title": item, "branch": "", "status": "draft", "criteria": [],
            "screens": [], "tests": [], "decisions": [], "history": []}
    head = re.search(r"^# (.+)$", text, re.M)
    if head:
        plan["title"] = head.group(1).strip()
    for key in ("branch", "status"):
        m = re.search(rf"^- {key.title()}: (.*)$", text, re.M)
        if m:
            plan[key] = m.group(1).strip()
    for block in re.split(r"(?m)^(?=## )", text):
        lines = block.splitlines()
        name = lines[0][3:].strip().lower() if lines and lines[0].startswith("## ") else None
        if name == "criteria":
            rows = [cells(l) for l in lines[1:] if l.strip().startswith("|")][2:]
            for r in rows:
                if not any(r):
                    continue
                r = (r + [""] * 5)[:5]
                plan["criteria"].append({"n": r[0], "criterion": r[1], "met": r[2], "checked": r[3],
                                         "evidence": [e.strip() for e in r[4].split(",") if e.strip()]})
        elif name in ("screens", "tests", "decisions", "history"):
            plan[name] = [l.strip()[2:] for l in lines[1:] if l.strip().startswith("- ")]
    return plan


def plans():
    folder = team_dir("plans")
    out = []
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.endswith(".md"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    out.append(parse(f.read(), name[:-3]))
    return out


def messages():
    path = team_dir("messages.jsonl")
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


def flow(plan_list):
    """Each plan's PR progress from the log: {item: {pr, events, last}}."""
    by_item = {p["item"]: {"pr": None, "events": [], "kinds": []} for p in plan_list}
    by_pr, by_branch = {}, {p["branch"]: p["item"] for p in plan_list if p["branch"]}
    for m in messages():
        body, t, at = m.get("body") or {}, m["type"], m.get("sent", "")
        pr = body.get("pr")
        item = m.get("item") or by_pr.get(str(pr)) or by_branch.get(body.get("branch"))
        if item not in by_item:
            continue
        f = by_item[item]
        if pr and str(pr).startswith("http"):
            f["pr"] = f["pr"] or pr
            by_pr[str(pr)] = item
        kind, text = t, t.replace("_", " ")
        if t == "plan_ready":
            text = "plan sent for approval: " + (body.get("summary") or "")
        elif t == "state":
            kind, text = "state_" + str(body.get("state")), "state: " + str(body.get("state")).replace("_", " ")
        elif t == "review_request":
            text = f"review asked at {body.get('head_sha')}"
        elif t == "review_result":
            kind = "review_" + ("approved" if body.get("verdict") == "approved" else "changes")
            text = f"review: {str(body.get('verdict')).replace('_', ' ')} at {body.get('sha')}"
        elif t == "merge_blocked":
            text = f"merge blocked ({body.get('blocker')}): {body.get('needed')}"
        elif t == "ci_failed":
            text = f"CI failed ({body.get('check')}): {body.get('needed')}"
        elif t == "merged":
            text = f"merged at {body.get('merge_sha')}"
        elif t == "cleanup_done":
            text = "cleaned up: " + ", ".join(body.get("removed") or [])
        f["events"].append({"at": at, "kind": kind, "text": text})
        f["kinds"].append(kind)
    return by_item


def stage(plan, f):
    kinds = f["kinds"]
    if "cleanup_done" in kinds:
        return "done"
    if "merged" in kinds:
        return "merged"
    last = next((k for k in reversed(kinds) if k in ("merge_blocked", "ci_failed", "merge_request", "review_request",
                                                     "review_approved", "review_changes", "hold_released")), None)
    if last in ("merge_blocked", "ci_failed"):
        return "blocked"
    if "merge_request" in kinds:
        return "merging"
    if last == "review_approved":
        return "reviewed"
    if last == "review_changes":
        return "changes"
    if f["pr"] or "state_pr_open" in kinds:
        return "pr_open"
    return "building" if plan["status"].startswith("approved") else "planning"


def load_review_module():
    for folder in ("a-team-code-review-agent",):
        path = os.path.join(HERE, "..", folder, "review.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("agent_team_review", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    return None


def review(branch, module):
    if not branch or module is None:
        return None
    path = team_dir("reviews", module.slug(branch) + ".md")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        r = module.parse(f.read(), branch)
    return [{"n": x["n"], "at": x["at"], "sha": x["sha"], "kind": x["kind"], "verdict": x["verdict"],
             "open": sum(1 for g in x["findings"] if g["kind"].lower().startswith("block")
                         and not g["status"].lower().startswith("fixed"))} for x in r["rounds"]]


def evidence(item):
    folder = team_dir("evidence", item)
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def builds():
    plan_list, module = plans(), load_review_module()
    flows = flow(plan_list)
    for p in plan_list:
        f = flows[p["item"]]
        files = evidence(p["item"])
        for c in p["criteria"]:
            c["evidence"] = [{"name": e, "file": bool(re.search(r"\.(png|jpe?g|gif|webp)$", e, re.I)),
                              "present": e in files} for e in c["evidence"]]
        p.update({"pr": f["pr"], "events": f["events"], "stage": stage(p, f), "evidence_files": files,
                  "rounds": review(p["branch"], module)})
    return plan_list


def load_assets():
    for folder in ("a-team", "team"):
        path = os.path.join(HERE, "..", folder, "assets.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("agent_team_assets", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise SystemExit("plan.py: assets.py not found beside the team skill")


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else (None, [])
    item, rest = (rest[0], rest[1:]) if cmd in ("new", "approve", "revise", "show") and rest else (None, rest)
    opts = dict(zip(rest[0::2], rest[1::2])) if len(rest) % 2 == 0 else None
    rel = lambda p: os.path.relpath(p, main_checkout())
    if opts is None:
        pass
    elif cmd == "new" and item and "--branch" in opts and set(opts) <= {"--branch", "--title"}:
        print(rel(new(item, opts["--branch"], opts.get("--title"))))
        return 0
    elif cmd == "approve" and item and set(opts) == {"--words"}:
        print(rel(set_status(item, "approved", "approved: " + opts["--words"])))
        return 0
    elif cmd == "revise" and item and set(opts) == {"--why"}:
        print(rel(set_status(item, "revised, waiting for approval", "revised: " + opts["--why"])))
        return 0
    elif cmd == "show" and item and not opts:
        path = plan_path(item)
        if not os.path.exists(path):
            print(f"no plan for {item}")
            return 1
        with open(path, encoding="utf-8") as f:
            p = parse(f.read(), item)
        print(f"{rel(path)}\tStatus: {p['status']}\tBranch: {p['branch'] or '-'}")
        return 0
    elif cmd == "list" and not opts:
        for p in sorted(builds(), key=lambda p: STAGES.index(p["stage"])):
            print(f"{p['stage']}\t{p['item']}\t{p['branch'] or '-'}\t{p['pr'] or '-'}")
        return 0
    elif cmd == "html" and set(opts) <= {"--out"}:
        items = builds()
        data = {"generated": now(), "plans": items, "stages": list(STAGES)}
        out = load_assets().render(os.path.join(HERE, "plan.html"), data, opts.get("--out"), name="builds", title="Builds")
        print(f"{len(items)} plans -> {rel(out)}")
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
