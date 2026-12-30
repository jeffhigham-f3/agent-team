#!/usr/bin/env python3
"""The Code Review Agent's review files, and its page.

  review.py start BRANCH --pr URL --sha SHA [--plan WHERE]
      Add a round to .agent-team/team/reviews/<branch-slug>.md (creating the
      file with its header the first time) with the round's fixed headings,
      ready to fill in: Gates, Evidence, Findings and the Verdict line.
      Prints the file's path.
  review.py html [--out PATH]
      The Code Review Agent's page from every review file: totals, each PR with its
      rounds, verdicts and open findings. Written to
      .agent-team/assets/reviews.html from review.html beside this tool.

A review file looks like this; the parser reads these headings and tables,
and anything else in a round is kept as notes:

  # Review: feat/save-cart
  PR: https://github.com/org/repo/pull/40

  ## Round 1 · 2026-10-18 09:30 · a1b2c3d
  - Plan: the PR's `## Approved plan`
  - Code review: high; 4 raised, 3 verified, 1 dropped
  ### Gates
  | Gate | Command | Result |
  ### Evidence
  - ...
  ### Findings
  | # | Where | Issue | Needed | Kind | Status |
  - Verdict: changes needed

Standard library only; Python 3.9+.
"""

import datetime as dt
import importlib.util
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROUND = re.compile(r"^## Round (\d+)(?: · ([^·]+?))?(?: · (\S+))?\s*$")
VERDICTS = ("approved", "changes needed", "escalated")


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def reviews_dir():
    return os.path.join(main_checkout(), ".agent-team", "team", "reviews")


def slug(branch):
    return re.sub(r"[^A-Za-z0-9]+", "-", branch).strip("-").lower()


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def table(lines):
    """Rows of a Markdown table, header and divider dropped."""
    rows = [cells(l) for l in lines if l.strip().startswith("|")]
    return [r for r in rows[2:] if any(r)] if len(rows) >= 2 else []


def verdict_kind(text):
    t = (text or "").lower()
    if t.startswith("approved"):
        return "approved"
    if t.startswith("changes"):
        return "changes"
    if t.startswith("escalated"):
        return "escalated"
    return "pending"


def parse(text, name):
    """One review file -> {branch, pr, rounds[...]}."""
    review = {"branch": name, "pr": None, "rounds": []}
    head = re.search(r"^# Review: (.+)$", text, re.M)
    if head:
        review["branch"] = head.group(1).strip()
    pr = re.search(r"^PR: (\S+)", text, re.M)
    if pr:
        review["pr"] = pr.group(1)
    blocks = re.split(r"(?m)^(?=## Round )", text)
    for block in blocks:
        lines = block.splitlines()
        if not lines:
            continue
        m = ROUND.match(lines[0])
        if not m:
            continue
        rnd = {"n": int(m.group(1)), "at": (m.group(2) or "").strip(), "sha": m.group(3) or "",
               "plan": "", "code_review": "", "verdict": "", "gates": [], "findings": [], "notes": []}
        section, buf = None, {"gates": [], "findings": [], "evidence": []}
        for line in lines[1:]:
            sub = re.match(r"^### (\w+)", line)
            if sub:
                section = sub.group(1).lower()
                continue
            v = re.match(r"^- Verdict: (.+)$", line)
            if v:
                rnd["verdict"] = v.group(1).strip()
                section = None
                continue
            for key, label in (("plan", "Plan"), ("code_review", "Code review")):
                kv = re.match(rf"^- {label}: (.+)$", line)
                if kv:
                    rnd[key] = kv.group(1).strip()
                    break
            else:
                if section in buf:
                    buf[section].append(line)
                elif line.strip() and section:
                    rnd["notes"].append(line.strip())
        rnd["gates"] = [{"gate": r[0], "command": r[1] if len(r) > 1 else "", "result": r[2] if len(r) > 2 else ""}
                        for r in table(buf["gates"])]
        rnd["findings"] = [dict(zip(("n", "where", "issue", "needed", "kind", "status"), (r + [""] * 6)[:6]))
                           for r in table(buf["findings"])]
        rnd["evidence"] = [l.strip()[2:] for l in buf["evidence"] if l.strip().startswith("- ")]
        rnd["kind"] = verdict_kind(rnd["verdict"])
        review["rounds"].append(rnd)
    return review


def load_all():
    folder = reviews_dir()
    if not os.path.isdir(folder):
        return []
    out = []
    for name in sorted(os.listdir(folder)):
        if name.endswith(".md"):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                out.append(parse(f.read(), name[:-3]))
    return out


def start(branch, pr, sha, plan=None):
    folder = reviews_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, slug(branch) + ".md")
    text = open(path, encoding="utf-8").read() if os.path.exists(path) else f"# Review: {branch}\nPR: {pr}\n"
    n = 1 + max((int(m.group(1)) for m in re.finditer(r"(?m)^## Round (\d+)", text)), default=0)
    at = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    block = [f"## Round {n} · {at} · {sha}",
             f"- Plan: {plan or 'the PR' + chr(39) + 's `## Approved plan`'}",
             "- Code review: ",
             "### Gates", "| Gate | Command | Result |", "|---|---|---|",
             "### Evidence",
             "### Findings", "| # | Where | Issue | Needed | Kind | Status |", "|---|---|---|---|---|---|",
             "- Verdict: "]
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.rstrip("\n") + "\n\n" + "\n".join(block) + "\n")
    return path


def load_assets():
    for folder in ("a-team", "team"):
        path = os.path.join(HERE, "..", folder, "assets.py")
        if os.path.exists(path):
            spec = importlib.util.spec_from_file_location("agent_team_assets", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise SystemExit("review.py: assets.py not found beside the team skill")


def main(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else (None, [])
    opts, args = {}, []
    while rest:
        if rest[0].startswith("--") and len(rest) > 1:
            opts[rest[0][2:]] = rest[1]
            rest = rest[2:]
        else:
            args.append(rest.pop(0))
    if cmd == "start" and len(args) == 1 and "pr" in opts and "sha" in opts:
        print(os.path.relpath(start(args[0], opts["pr"], opts["sha"], opts.get("plan")), main_checkout()))
        return 0
    if cmd == "html" and not args:
        assets = load_assets()
        reviews = load_all()
        data = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "reviews": reviews}
        out = assets.render(os.path.join(HERE, "review.html"), data, opts.get("out"), name="reviews", title="Reviews")
        rounds = sum(len(r["rounds"]) for r in reviews)
        print(f"{len(reviews)} PRs, {rounds} rounds -> {os.path.relpath(out, main_checkout())}")
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
