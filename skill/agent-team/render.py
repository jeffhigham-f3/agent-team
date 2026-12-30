#!/usr/bin/env python3
"""Render the agent team into a target git project.

Usage:
  render.py --answers ANSWERS.json --target REPO [--dry-run] [--json]

It reads the interview answers, derives the template context, and renders
every template listed in templates/manifest.json into the target's main
checkout. Every output is personal: the paths are added to the target's
.git/info/exclude, never to .gitignore.

It never clobbers your edits. The last rendered content of every managed file,
and of every CLAUDE.local.md section, is recorded (as a hash) in
.agent-team/state.json. On a re-run:
  - unchanged since the last render  -> replaced with the new rendering
  - edited since the last render     -> left alone; the new rendering is
                                        written beside it as <file>.agent-team-new
  - existed before the first install -> treated as edited (never overwritten)
Files in mode "once" (the roster) are created if missing and never touched
again. Templates whose agent is no longer selected are reported, not deleted.

Retrofit: a first render into a project that already has its own agent setup
(a CLAUDE.local.md, a persona skill, or .agent-team/team/ files, with no
state.json yet). The plan then:
  - says so ("retrofit");
  - lists every heading the project's own CLAUDE.local.md text shares with a
    section this render would add ("duplicate"), so each rule gets one home;
  - lists each of the project's own sections whose heading or first lines use
    a framework section's topic keywords ("overlap": possibly the same rule
    under another heading, for review; it never blocks the write). A section
    is named only on a keyword in the heading, or two in the first lines;
    a single body keyword is a "possible overlap" with no section named;
  - backs up CLAUDE.local.md, .claude/skills and the settings to
    .agent-team/backup/<time>/ before writing ("backup").
A write with duplicates left is refused (exit 3) unless --allow-duplicates.

Preflight, on every run, so a collision with the project's own files shows
in the plan before anything is written:
  - "tracked": an output path is tracked by git. Blocks the write (exit 4):
    hiding a tracked file from git doesn't untrack it, so agents' edits would
    show in the project's diffs.
  - "committed-local": the project commits files under .agent-team/, where
    the framework keeps its state. Blocks the write.
  - "rule-conflict": a heading or topic in the committed CLAUDE.md matches a
    framework section, so agents would read two versions of one rule.
    Reported only; the installer never edits CLAUDE.md.
  - "skill-clash": a skill of the same name exists in ~/.claude/skills.
    Reported only.

Standard library only.
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "templates")
# Everything the framework writes into a project lives under one folder, hidden
# from git with one exclude line. Claude Code finds each skill through a symlink
# in .claude/skills/, which is the only place it looks.
ROOT_REL = ".agent-team"
SKILLS_REL = os.path.join(ROOT_REL, "skills")
LINK_DIR = os.path.join(".claude", "skills")
STATE_REL = os.path.join(ROOT_REL, "state.json")
ANSWERS_REL = os.path.join(ROOT_REL, "answers.json")
# The framework repo, VERSION's and CHANGELOG.md's home. Resolved through the
# project's skill link, which points into it, so the path is the repo's own.
FRAMEWORK_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(HERE)))


def framework_version():
    """The framework's version, from skill/agent-team/VERSION."""
    with open(os.path.join(HERE, "VERSION"), encoding="utf-8") as f:
        return f.read().strip()
NEW_SUFFIX = ".agent-team-new"

DEFAULT_STOP_AND_ASK = [
    "dependencies (adding, removing or upgrading)",
    "data migrations or schema",
    "authentication, authorization or access control",
    "CI/CD workflows",
    "anything that writes to production or to an external service",
    "any call to a live paid or metered external API, or any use of a production key or credential",
]
DEFAULT_NEVER_RELAY = [
    "deleting a branch, worktree or file",
    "a force-push",
    "any write to a production system",
]
MERGE_FLAGS = {"merge": "--merge", "squash": "--squash", "rebase": "--rebase"}
# Every persona the interview can select; each defaults to installed, except
# those a team opts into.
AGENTS = ("lead", "product_manager", "design", "devops", "builder", "reviewer")
OPT_IN = ()
# Effort levels the code-review skill accepts (the Code Review Agent's review depth).
REVIEW_LEVELS = ("low", "medium", "high", "xhigh", "max")
DESIGN_TOOLS = ("claude-design", "none")
QA_PLATFORMS = ("ios", "android", "web")
SYSTEM_SOURCES = ("repo", "claude-design", "none")


# The board's columns, and the Jira status each maps to unless the answers say
# otherwise. Backlog and To Do may share one Jira status.
JIRA_COLUMNS = (("backlog", "Backlog"), ("todo", "To Do"), ("in_progress", "In Progress"),
                ("in_review", "In Review"), ("blocked", "Blocked"), ("done", "Done"))
JIRA_STATUSES = {"backlog": "Backlog", "todo": "To Do", "in_progress": "In Progress",
                 "in_review": "In Review", "blocked": "Blocked", "done": "Done"}


# --------------------------------------------------------------------------
# Template engine: {{key}}, {{#if key}}…{{else}}…{{/if}}, {{#unless key}}…{{/unless}}
# Keys are flat dotted names looked up in the context. Unknown keys are errors,
# so a typo in a template fails loudly instead of rendering blank.
# --------------------------------------------------------------------------

TOKEN = re.compile(r"\{\{\s*(#if|#unless|else|/if|/unless)?\s*([\w.]*)\s*\}\}")


class TemplateError(ValueError):
    pass


def truthy(value):
    if isinstance(value, str):
        return value.strip().lower() not in ("", "none", "no", "false", "n/a")
    return bool(value)


def _parse(text, pos=0, closer=None):
    """Parse text into a node list. Returns (nodes, pos_after, ended_by)."""
    nodes = []
    while True:
        m = TOKEN.search(text, pos)
        if not m:
            if closer:
                raise TemplateError(f"missing {{{{{closer}}}}}")
            nodes.append(("text", text[pos:]))
            return nodes, len(text), None
        nodes.append(("text", text[pos:m.start()]))
        kind, key = m.group(1), m.group(2)
        pos = m.end()
        if kind in ("#if", "#unless"):
            if not key:
                raise TemplateError(f"{kind} without a key at offset {m.start()}")
            want = "/if" if kind == "#if" else "/unless"
            body, pos, ended = _parse(text, pos, want)
            other = []
            if ended == "else":
                other, pos, ended = _parse(text, pos, want)
                if ended == "else":
                    raise TemplateError(f"two {{{{else}}}} in one {kind} {key}")
            nodes.append((kind, key, body, other))
        elif kind == "else":
            if not closer:
                raise TemplateError(f"stray {{{{else}}}} at offset {m.start()}")
            return nodes, pos, "else"
        elif kind in ("/if", "/unless"):
            if kind != closer:
                raise TemplateError(f"unexpected {{{{{kind}}}}} at offset {m.start()}")
            return nodes, pos, kind
        else:
            if not key:
                raise TemplateError(f"empty {{{{}}}} at offset {m.start()}")
            nodes.append(("var", key))


def _lookup(ctx, key):
    if key not in ctx:
        raise TemplateError(f"unknown template key: {key}")
    return ctx[key]


def _emit(nodes, ctx):
    out = []
    for node in nodes:
        if node[0] == "text":
            out.append(node[1])
        elif node[0] == "var":
            value = _lookup(ctx, node[1])
            out.append("" if value is None else str(value))
        else:
            kind, key, body, other = node
            cond = truthy(_lookup(ctx, key))
            if kind == "#unless":
                cond = not cond
            out.append(_emit(body if cond else other, ctx))
    return "".join(out)


def render_text(text, ctx):
    nodes, _, _ = _parse(text)
    return _emit(nodes, ctx)


# --------------------------------------------------------------------------
# Context
# --------------------------------------------------------------------------

def flatten(obj, prefix=""):
    flat = {}
    for k, v in obj.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            flat.update(flatten(v, key + "."))
        else:
            flat[key] = v
    return flat


def _ticks(items):
    return [f"`{i}`" for i in items]


def _join_or(items):
    items = list(items)
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + " or " + items[-1]


def _join_and(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _list(value):
    if value is None:
        return []
    if isinstance(value, str):
        return [] if not truthy(value) else [value]
    return [v for v in value if truthy(v)]


def load_msg_module():
    """msg.py, loaded from the templates, so the catalog has one implementation."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent_team_msg", os.path.join(TEMPLATES, "skills", "team", "msg.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def item_pattern(ctx):
    key = ctx.get("board.jira_project") if truthy(ctx.get("board.jira")) else "ITEM"
    return f"^{re.escape(key)}-[0-9]+$"


def message_schema(ctx):
    """The message schema for this team: types whose x-when settings are all
    on. A type that can't apply here (no Design Agent, or a design-system push
    when Claude Design owns the values) is left out, so msg.py rejects it."""
    with open(os.path.join(TEMPLATES, "skills", "team", "messages.schema.json"), encoding="utf-8") as f:
        schema = json.load(f)
    keep = [n for n, d in schema["$defs"].items() if all(truthy(ctx.get(k, False)) for k in d.get("x-when", []))]
    schema["$defs"] = {n: schema["$defs"][n] for n in keep}
    schema["properties"]["type"]["enum"] = keep
    schema["oneOf"] = [b for b in schema["oneOf"] if b["properties"]["type"]["const"] in keep]
    # An item is named the way the board names it: ITEM-12 on a local board,
    # the Jira key (APP-12) on a Jira board.
    schema["properties"]["item"]["pattern"] = item_pattern(ctx)
    schema["x-free-pairs"] = [p for p in schema.get("x-free-pairs", [])
                              if all(truthy(ctx.get(k, False)) for k in p.get("when", []))]
    return schema


def derive(answers, target):
    """Answers (nested) -> flat template context with derived keys."""
    a = flatten(answers)
    get = lambda k, d=None: a.get(k, d)
    ctx = dict(a)

    name = get("project.name") or os.path.basename(target)
    ctx["project.name"] = name
    ctx["project.slug"] = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    ctx["project.main_checkout"] = target

    # No personal names anywhere: skills say "the user", and the people who
    # decide product and design are roles ("the user", "the designer").
    # CLAUDE.local.md is the user's own file, written in the first person, so
    # it gets a "me" form of each role.
    for area in ("product", "design"):
        role = (get(f"deciders.{area}") or "the user").strip()
        ctx[f"deciders.{area}"] = role
        ctx[f"deciders.{area}_me"] = "me" if role.lower() == "the user" else role
        ctx[f"deciders.{area}_my"] = "my" if role.lower() == "the user" else role + "'s"   # "Priority is my call"
    # When one role decides both, sentences name it once instead of "the user and the user".
    ctx["deciders.same"] = ctx["deciders.product"].lower() == ctx["deciders.design"].lower()
    # Rule files: name CLAUDE.md only when the project has one.
    ctx["rules.claude_md"] = truthy(get("rules.claude_md", os.path.exists(os.path.join(target, "CLAUDE.md"))))
    ctx["rules.files"] = "CLAUDE.md and CLAUDE.local.md" if ctx["rules.claude_md"] else "CLAUDE.local.md"

    for agent in AGENTS:
        ctx[f"agents.{agent}"] = truthy(get(f"agents.{agent}", agent not in OPT_IN))
    ctx["release.enabled"] = truthy(get("release.enabled", False))
    ctx["rm.release"] = ctx["agents.devops"] and ctx["release.enabled"]   # the DevOps Agent's release work
    # The Lead Agent orchestrates the team, and only it holds lead duties:
    # without it no other agent can join, so an install must include it.
    if not ctx["agents.lead"]:
        raise ValueError("the Lead Agent is required: it orchestrates the team, and no other agent can join "
                         "without it (agents.lead must be on)")
    # The core team is Lead, Product Manager and Builder: recommended, not required.
    ctx["core.missing"] = [n for k, n in (("product_manager", "the Product Manager Agent"), ("builder", "the Builder Agent"))
                           if not ctx[f"agents.{k}"]]
    ctx["team.enabled"] = True
    # The message catalog is generated from the schema at install time, so the
    # skill text can never drift from the contract msg.py enforces.
    root = os.path.join(target, ROOT_REL)
    ctx["paths.root"], ctx["paths.root_rel"] = root, ROOT_REL
    ctx["paths.skills"], ctx["paths.skills_rel"] = os.path.join(root, "skills"), SKILLS_REL
    for sub in ("team", "design", "assets"):
        ctx[f"paths.{sub}"] = os.path.join(root, sub)
        ctx[f"paths.{sub}_rel"] = os.path.join(ROOT_REL, sub)
    ctx["messages.tool"] = os.path.join(root, "skills", "a-team", "msg.py")
    # The delivery hub: status, blocks and plans go here. The PM coordinates
    # delivery; without one, the lead does.
    ctx["hub.name"] = "the Product Manager Agent" if ctx["agents.product_manager"] else "the lead"
    ctx["team.tool"] = os.path.join(root, "skills", "a-team", "team.py")
    ctx["inbox.tool"] = os.path.join(root, "skills", "a-team", "inbox.py")
    ctx["intro.tool"] = os.path.join(root, "skills", "a-team-agent-introduction", "intro.py")

    ctx["git.remote"] = get("git.remote") or "origin"
    branch = get("git.default_branch") or "main"
    ctx["git.default_branch"] = branch
    ctx["git.gh_account"] = get("git.gh_account") or ""
    prefixes = _list(get("git.branch_prefixes")) or ["feat/", "fix/", "docs/", "chore/", "refactor/"]
    ctx["git.feature_prefix"] = prefixes[0]
    ctx["git.prefix_inline"] = ", ".join(_ticks(p + "<slug>" for p in prefixes))
    style = (get("git.merge_style") or "squash").lower()
    if style not in MERGE_FLAGS:
        raise ValueError(f"git.merge_style must be one of {sorted(MERGE_FLAGS)}")
    ctx["git.merge_style"] = style
    ctx["git.merge_flag"] = MERGE_FLAGS[style]
    never = _list(get("git.never_push")) or [branch]
    ctx["git.never_push_inline"] = _join_or(_ticks(never))

    wt_dir = get("worktrees.dir") or f"../{os.path.basename(target)}-worktrees"
    ctx["worktrees.dir"] = wt_dir
    ctx["worktrees.setup"] = get("worktrees.setup") or ""
    ctx["ci.runs"] = (get("git.ci") or "runs") != "none"
    copy = _list(get("worktrees.copy")) or ["CLAUDE.local.md", ".claude/settings.local.json"]
    ctx["worktrees.copy_inline"] = _join_and(_ticks(copy))
    device = _list(get("worktrees.copy_for_device_check"))
    ctx["worktrees.device_check_inline"] = _join_and(_ticks(device)) if device else "any untracked env files the run needs"

    gates = [(label, get(f"gates.{key}")) for key, label in
             (("lint", "Lint"), ("test", "Test"), ("format", "Format"), ("extra", "Other"))]
    lines = [f"  - {label}: `{cmd}`" for label, cmd in gates if truthy(cmd)]
    ctx["gates.list"] = "\n".join(lines) if lines else "  - (no gates configured; ask the user)"

    # The board is generated by board.py from mock-issue item files; no GitHub dependency.
    ctx["docs.board"] = get("docs.board") or "docs/product/BOARD.md"
    # Absolute, because the PM runs it from inside a docs worktree, where the
    # excluded skill folder doesn't exist.
    ctx["docs.board_tool"] = os.path.join(root, "skills", "a-team-product-manager-agent", "board.py")
    for key in ("spec", "decisions", "stories"):
        ctx[f"docs.{key}"] = get(f"docs.{key}") or "none"
        ctx[f"docs.has_{key}"] = truthy(ctx[f"docs.{key}"])
    # The PM's personas list is always a repo doc; a file board adds one file per item.
    ctx["docs.personas"] = get("docs.personas") or "docs/product/PERSONAS.md"
    items = get("docs.items_dir") or "docs/product/items/"
    ctx["docs.items_dir"] = items if items.endswith("/") else items + "/"
    ctx["docs.has_repo_docs"] = True

    # The lead's watch on stalled waits: limits in minutes, and how often it sweeps.
    for key, default in (("agent_minutes", 15), ("user_minutes", 30), ("sweep_minutes", 20)):
        value = get(f"watch.{key}")
        ctx[f"watch.{key}"] = int(value) if str(value or "").isdigit() and int(value) > 0 else default

    # Releases (the DevOps Agent's release work): what a release changes in the repo,
    # and how its tags are named. A tag is the release; there are no release branches.
    ctx["release.version_file"] = get("release.version_file") or "pubspec.yaml"
    ctx["release.changelog"] = get("release.changelog") or "CHANGELOG.md"
    ctx["release.tag_prefix"] = get("release.tag_prefix") or "v"
    ctx["paths.release"] = os.path.join(root, "release")
    ctx["paths.release_rel"] = os.path.join(ROOT_REL, "release")
    # A mobile app's store builds (fastlane lanes per platform) and over-the-air
    # hotfixes (Shorebird). Each is optional; the skill names only what's set.
    platforms = [p.lower() for p in _list(get("release.platforms"))]
    ctx["release.ios"], ctx["release.android"] = "ios" in platforms, "android" in platforms
    ctx["release.mobile"] = ctx["release.ios"] or ctx["release.android"]
    ctx["release.ios_lane"] = get("release.fastlane.ios_test_lane") or "beta"
    ctx["release.android_lane"] = get("release.fastlane.android_test_lane") or "internal"
    ctx["release.fastlane"] = ctx["release.mobile"] and (get("release.build") or "fastlane") == "fastlane"
    ota = (get("release.ota") or "none").lower()
    if ota not in ("shorebird", "none"):
        raise ValueError("release.ota must be shorebird or none")
    ctx["release.shorebird"] = ctx["release.mobile"] and ota == "shorebird"
    env = _list(get("release.env_files"))
    ctx["release.env_inline"] = _join_and(_ticks(env)) if env else "the git-ignored files the lanes read"
    ctx["rm.shorebird"] = ctx["rm.release"] and ctx["release.shorebird"]
    ctx["release.sdk_files_json"] = json.dumps(_list(get("release.sdk_files")))
    ctx["release.ota_tool"] = os.path.join(root, "skills", "a-team-devops-agent", "ota_check.py")

    # Where the board lives: the local file board (board.py), or a Jira project
    # (jira.py). Either way only the Product Manager Agent writes status.
    kind = (get("board.kind") or "local").lower()
    if kind not in ("local", "jira"):
        raise ValueError("board.kind must be local or jira")
    ctx["board.local"], ctx["board.jira"] = kind == "local", kind == "jira"
    ctx["pm.board_local"] = ctx["agents.product_manager"] and ctx["board.local"]
    ctx["pm.board_jira"] = ctx["agents.product_manager"] and ctx["board.jira"]
    ctx["board.jira_project"] = get("board.jira.project") or ""
    if ctx["board.jira"] and not ctx["board.jira_project"]:
        raise ValueError("board.kind jira needs board.jira.project (the project key, such as APP)")
    statuses = dict(JIRA_STATUSES)
    statuses.update({k: get(f"board.jira.statuses.{k}") for k in JIRA_STATUSES if get(f"board.jira.statuses.{k}")})
    # Backlog is its own status, or "To Do in no sprint", told apart by the
    # sprint on the board board.jira.board_id.
    backlog = (get("board.jira.backlog") or "status").lower()
    if backlog not in ("status", "no_sprint"):
        raise ValueError("board.jira.backlog must be status or no_sprint")
    ctx["board.jira_backlog"] = backlog
    ctx["board.jira_no_sprint"] = ctx["board.jira"] and backlog == "no_sprint"
    board_id = get("board.jira.board_id")
    ctx["board.jira_board_id"] = json.dumps(int(board_id) if str(board_id or "").isdigit() else None)
    if backlog == "no_sprint":
        statuses["backlog"] = statuses["todo"]
        if ctx["board.jira"] and ctx["board.jira_board_id"] == "null":
            raise ValueError("board.jira.backlog no_sprint needs board.jira.board_id (the Jira board's number)")
    ctx["board.jira_statuses_json"] = json.dumps(statuses)
    ctx["board.jira_statuses_inline"] = "; ".join(f"{label}: `{statuses[key]}`" for key, label in JIRA_COLUMNS)
    ctx["board.jira_env_file"] = get("board.jira.env_file") or ""
    ctx["board.jira_tool"] = os.path.join(root, "skills", "a-team-product-manager-agent", "jira.py")
    ctx["item.example"] = (ctx["board.jira_project"] if ctx["board.jira"] else "ITEM") + "-n"
    ctx["docs.edit_rules"] = get("docs.edit_rules") or (
        "the board may be edited directly for status changes; new or reworded items, "
        "the spec and the decisions log are propose-only")

    # Design: Claude Design is the only supported tool. Its how-to lives in the
    # design-claude tool skill, so another tool later is another tool skill.
    tool = (get("design.tool") or "none").lower()
    if tool not in DESIGN_TOOLS:
        raise ValueError(f"design.tool must be one of {list(DESIGN_TOOLS)}")
    ctx["design.tool"] = tool
    if tool == "none":
        ctx["agents.design"] = False   # no design tool, no Design Agent
    ctx["design.claude"] = ctx["agents.design"] and tool == "claude-design"
    ctx["design.tool_name"] = "Claude Design" if tool == "claude-design" else "the design tool"
    ctx["design.claude.design_system"] = get("design.claude.design_system") or "none"
    ctx["design.has_system"] = truthy(ctx["design.claude.design_system"])
    mirror = get("design.mirror_dir") or "none"
    ctx["design.has_mirror"] = truthy(mirror)
    ctx["design.mirror_dir"] = mirror if mirror.endswith("/") or not ctx["design.has_mirror"] else mirror + "/"
    ctx["design.tokens_source"] = get("design.tokens_source") or "none"
    # Which side owns the design values. "repo": the repo's token file is the
    # source, pushed to Claude Design after a merge. "claude-design": the
    # Claude Design system is the source, and the repo keeps a pinned,
    # read-only copy that the Design Agent pulls.
    source = (get("design.system_source")
              or ("repo" if truthy(ctx["design.tokens_source"])
                  else "claude-design" if ctx["design.has_system"] else "none")).lower()
    if source not in SYSTEM_SOURCES:
        raise ValueError(f"design.system_source must be one of {list(SYSTEM_SOURCES)}")
    ctx["design.system_source"] = source
    ctx["design.has_tokens"] = ctx["agents.design"] and source == "repo" and truthy(ctx["design.tokens_source"])
    # Pulling needs an actual design system to pull from.
    ctx["design.pulls"] = ctx["design.claude"] and source == "claude-design" and ctx["design.has_system"]
    copy_dir = get("design.system_copy_dir") or "design-system/"
    ctx["design.system_copy_dir"] = copy_dir if copy_dir.endswith("/") else copy_dir + "/"
    quiet = get("design.pull_quiet_minutes")
    ctx["design.pull_quiet_minutes"] = 10 if quiet in (None, "") else int(quiet)
    ctx["design.tool_dir"] = os.path.join(root, "skills", "a-team-design-claude")
    ctx["design.registry"] = get("design.registry") or "none"
    ctx["design.has_registry"] = truthy(ctx["design.registry"])

    for key in ("plan_first", "one_at_a_time", "start_paused"):
        ctx[f"process.{key}"] = truthy(get(f"process.{key}", True))

    # Platforms for the Builder's app check (simulators, emulators, local browser).
    platforms = [p.lower() for p in _list(get("qa.platforms"))]
    unknown = [p for p in platforms if p not in QA_PLATFORMS]
    if unknown:
        raise ValueError(f"qa.platforms must be drawn from {list(QA_PLATFORMS)}; got {unknown}")
    for p in QA_PLATFORMS:
        ctx[f"qa.{p}"] = p in platforms
    ctx["qa.enabled"] = bool(platforms)
    names = {"ios": "iOS", "android": "Android", "web": "web"}
    ctx["qa.platforms_inline"] = _join_and(names[p] for p in QA_PLATFORMS if p in platforms)

    level = (get("review.level") or "medium").lower()
    if level not in REVIEW_LEVELS:
        raise ValueError(f"review.level must be one of {list(REVIEW_LEVELS)}")
    ctx["review.level"] = level

    stops = DEFAULT_STOP_AND_ASK + _list(get("stop_and_ask.extra"))
    ctx["stop_and_ask.list"] = "\n".join(f"- {s}" for s in stops)
    relays = DEFAULT_NEVER_RELAY + _list(get("never_relay.extra"))
    ctx["never_relay.inline"] = "; ".join(relays)

    # Generated last: it depends on the agents and design settings above.
    ctx["messages.catalog"] = load_msg_module().catalog(message_schema(ctx)).rstrip()
    ctx["always"] = True
    return ctx


# --------------------------------------------------------------------------
# Target project
# --------------------------------------------------------------------------

def git(target, *args):
    return subprocess.run(["git", "-C", target, *args], capture_output=True,
                          text=True, check=True).stdout.strip()


def check_main_checkout(target):
    git_dir = os.path.realpath(os.path.join(target, git(target, "rev-parse", "--git-dir")))
    common = os.path.realpath(os.path.join(target, git(target, "rev-parse", "--git-common-dir")))
    if git_dir != common:
        raise SystemExit("target is a linked worktree; run against the main checkout")
    top = os.path.realpath(git(target, "rev-parse", "--show-toplevel"))
    if top != os.path.realpath(target):
        raise SystemExit(f"target must be the repo root ({top})")
    return common


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def load_state(target):
    path = os.path.join(target, STATE_REL)
    if os.path.exists(path):
        return json.loads(read(path))
    return {"files": {}, "sections": {}}


# --------------------------------------------------------------------------
# Planning: compute every action before touching the disk
# --------------------------------------------------------------------------

class Plan:
    def __init__(self):
        self.actions = []   # dicts: path, action, detail, content, (mode)
        self.state = {"files": {}, "sections": {}}
        self.claude_local = {}
        self.retrofit = False

    def add(self, **kw):
        self.actions.append(kw)


def plan_file(plan, target, state, rel, content, mode="managed", executable=False):
    path = os.path.join(target, rel)
    recorded = state["files"].get(rel)
    if not os.path.exists(path):
        plan.add(path=rel, action="create", content=content, executable=executable)
        plan.state["files"][rel] = sha(content)
        return
    current = read(path)
    if mode == "once":
        plan.add(path=rel, action="keep", detail="created once; maintained by the Lead Agent")
        plan.state["files"][rel] = recorded or sha(current)
        return
    if current == content:
        plan.add(path=rel, action="unchanged")
        plan.state["files"][rel] = sha(content)
    elif recorded and sha(current) == recorded:
        plan.add(path=rel, action="update", content=content, executable=executable)
        plan.state["files"][rel] = sha(content)
    else:
        why = "edited since the last render" if recorded else "existed before agent-team"
        plan.add(path=rel + NEW_SUFFIX, action="conflict", content=content,
                 detail=f"{rel} {why}; new version written beside it")
        plan.state["files"][rel] = recorded or ""


BEGIN = "<!-- agent-team:begin {} -->"
END = "<!-- agent-team:end {} -->"
SECTION_RE = re.compile(r"<!-- agent-team:begin ([\w-]+) -->\n(.*?)<!-- agent-team:end \1 -->\n?", re.S)


def plan_claude_local(plan, target, state, spec, ctx):
    rel = spec["out"]
    path = os.path.join(target, rel)
    current = read(path) if os.path.exists(path) else None
    existing = {m.group(1): m for m in SECTION_RE.finditer(current or "")}

    wanted = []
    for sec in spec["sections"]:
        if truthy(ctx.get(sec["when"], False)):
            body = render_text(read(os.path.join(TEMPLATES, sec["template"])), ctx).rstrip() + "\n"
            wanted.append((sec["id"], body))

    new_text = current if current is not None else render_text(spec["title"], ctx) + "\n"
    conflicts, changed = [], []
    for sid, body in wanted:
        block = BEGIN.format(sid) + "\n" + body + END.format(sid) + "\n"
        recorded = state["sections"].get(sid)
        if sid in existing:
            inner = existing[sid].group(2)
            if inner == body:
                plan.state["sections"][sid] = sha(body)
                continue
            if recorded and sha(inner) == recorded:
                new_text = new_text.replace(existing[sid].group(0), block)
                changed.append(sid)
                plan.state["sections"][sid] = sha(body)
            else:
                conflicts.append(sid)
                plan.state["sections"][sid] = recorded or ""
        else:
            new_text = new_text.rstrip("\n") + "\n\n" + block
            changed.append(sid)
            plan.state["sections"][sid] = sha(body)
    stale = [sid for sid in existing if sid not in dict(wanted)]

    plan.claude_local = {"current": current, "proposed": new_text, "wanted": wanted,
                         "keywords": {sec["id"]: sec.get("keywords", []) for sec in spec["sections"]}}
    if current is None:
        plan.add(path=rel, action="create", content=new_text, detail="sections: " + ", ".join(changed))
    elif changed:
        plan.add(path=rel, action="update", content=new_text, detail="sections: " + ", ".join(changed))
    elif not conflicts:
        plan.add(path=rel, action="unchanged")
    if conflicts:
        proposed = new_text
        for sid, body in wanted:
            if sid in conflicts:
                block = BEGIN.format(sid) + "\n" + body + END.format(sid) + "\n"
                proposed = proposed.replace(existing[sid].group(0), block)
        plan.add(path=rel + NEW_SUFFIX, action="conflict", content=proposed,
                 detail="sections edited since the last render: " + ", ".join(conflicts))
    for sid in stale:
        plan.add(path=rel, action="stale", detail=f"section '{sid}' is no longer selected; left in place")


def plan_settings(plan, target, hooks, ctx):
    """Merge each selected hook into settings.local.json, once per event."""
    rel = os.path.join(".claude", "settings.local.json")
    path = os.path.join(target, rel)
    data = json.loads(read(path)) if os.path.exists(path) else {}
    added = []
    for hook in hooks:
        command = render_text(hook["command"], dict(ctx, **{"messages.tool": shlex.quote(ctx["messages.tool"])}))
        new_events = []
        for event in hook["events"]:
            groups = data.setdefault("hooks", {}).setdefault(event, [])
            present = any(h.get("command") == command for g in groups for h in g.get("hooks", []))
            if not present:
                groups.append({"hooks": [{"type": "command", "command": command}]})
                new_events.append(event)
        if new_events:
            added.append(f"{hook['detail']} on {', '.join(new_events)}")
    if added:
        plan.add(path=rel, action="merge" if os.path.exists(path) else "create",
                 content=json.dumps(data, indent=2) + "\n",
                 detail="add " + "; ".join(added))
    else:
        plan.add(path=rel, action="unchanged", detail="hooks already present")


def plan_excludes(plan, common_dir, lines):
    path = os.path.join(common_dir, "info", "exclude")
    current = read(path).splitlines() if os.path.exists(path) else []
    # A directory line may already be present without its slash. A link line
    # (no slash: git treats a symlink as a file) must match exactly.
    missing = [l for l in lines if l not in current and not (l.endswith("/") and l.rstrip("/") in current)]
    if missing:
        plan.add(path=".git/info/exclude", action="append", content="\n".join(missing) + "\n",
                 detail=", ".join(missing), abspath=path)
    else:
        plan.add(path=".git/info/exclude", action="unchanged")


HEADING_RE = re.compile(r"^(#{2,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)
BACKUP_DIR = os.path.join(ROOT_REL, "backup")
STATE_DIRS = (ROOT_REL,)
USER_SKILLS = os.path.join(os.path.expanduser("~"), ".claude", "skills")   # tests point this elsewhere
BLOCKING = ("tracked", "committed-local")                                  # preflight kinds that refuse the write


def _norm(heading):
    return re.sub(r"[^a-z0-9]+", " ", heading.lower()).strip()


def is_retrofit(target, manifest):
    """A first render into a project that already has its own agent setup."""
    if os.path.exists(os.path.join(target, STATE_REL)):
        return False
    if os.path.exists(os.path.join(target, "CLAUDE.local.md")):
        return True
    links = {skill_folder(f["out"]) for f in manifest["files"] if f["out"].startswith(SKILLS_REL + "/")}
    if any(os.path.lexists(os.path.join(target, LINK_DIR, name)) for name in links):
        return True
    team = os.path.join(target, ROOT_REL, "team")
    return os.path.isdir(team) and any(os.listdir(team))


def skill_folder(out):
    """'.agent-team/skills/a-team-x/SKILL.md' -> 'a-team-x'."""
    return out[len(SKILLS_REL) + 1:].split("/")[0]


def plan_links(plan, target, folders):
    """One relative symlink in .claude/skills/ per skill folder, which is how
    Claude Code finds the skill. A real folder there is left alone and reported.
    Returns the exclude lines the links need (no slash: a link is a file to git)."""
    lines = []
    for name in sorted(folders):
        rel = os.path.join(LINK_DIR, name)
        path = os.path.join(target, rel)
        want = os.path.join("..", "..", SKILLS_REL, name)
        lines.append("/" + rel)
        if os.path.islink(path):
            if os.readlink(path) == want:
                plan.add(path=rel, action="unchanged", detail="link")
            else:
                plan.add(path=rel, action="relink", target=want, detail=f"pointed at {os.readlink(path)}")
        elif os.path.lexists(path):
            plan.add(path=rel + NEW_SUFFIX, action="conflict", target=want,
                     detail=f"{rel} is a real folder of the project's own; the skill is linked beside it")
            lines.append("/" + rel + NEW_SUFFIX)
        else:
            plan.add(path=rel, action="link", target=want, detail=f"-> {want}")
    return lines


def duplicate_headings(plan, text=None):
    """The project's own headings that a framework section also uses. The text
    is the project's CLAUDE.local.md by default; CLAUDE.md for rule conflicts."""
    cl = plan.claude_local
    if text is None:
        text = cl.get("current")
    if not text:
        return []
    framework = {}
    for sid, body in cl["wanted"]:
        for m in HEADING_RE.finditer(body):
            framework.setdefault(_norm(m.group(2)), (sid, m.group(0).strip()))
    own_text = SECTION_RE.sub("", text)
    found = []
    for m in HEADING_RE.finditer(own_text):
        key = _norm(m.group(2))
        if key in framework:
            after = [l.strip() for l in own_text[m.end():].splitlines() if l.strip()][:1]
            found.append({"heading": m.group(0).strip(), "section": framework[key][0],
                          "first_line": after[0] if after else ""})
    return found


def plan_retrofit(plan):
    plan.retrofit = True
    plan.add(path=".", action="retrofit",
             detail="this project already has its own agent setup; nothing of it is overwritten")
    stamp = dt.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    plan.add(path=os.path.join(BACKUP_DIR, stamp) + "/", action="backup",
             detail="CLAUDE.local.md, .claude/skills and the settings, copied before anything is written")
    plan_duplicates(plan)


def likely_overlaps(plan, exact, text=None):
    """The project's own sections, not already exact duplicates, whose heading or
    first two lines use a framework section's topic keywords."""
    cl = plan.claude_local
    if text is None:
        text = cl.get("current")
    if not text:
        return []
    wanted = {sid for sid, _ in cl["wanted"]}
    patterns = {sid: [re.compile(r"(?<![\w-])" + re.escape(k) + r"s?(?![\w-])", re.I) for k in kws]
                for sid, kws in cl["keywords"].items() if sid in wanted and kws}
    own_text = SECTION_RE.sub("", text)
    heads = list(HEADING_RE.finditer(own_text))
    found = []
    for i, m in enumerate(heads):
        if _norm(m.group(2)) in exact:
            continue
        body = own_text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(own_text)]
        lines = [l.strip() for l in body.splitlines() if l.strip()]
        head, text = m.group(2), " ".join(lines[:2])
        score = {}
        for sid, pats in patterns.items():
            in_head = sum(1 for pat in pats if pat.search(head))
            in_text = sum(1 for pat in pats if pat.search(text))
            if in_head or in_text:
                score[sid] = (in_head, in_text)
        if not score:
            continue
        best = max(score, key=lambda sid: (2 * score[sid][0] + score[sid][1], score[sid][0]))
        in_head, in_text = score[best]
        named = best if in_head or in_text >= 2 else None    # one body keyword alone names no section
        found.append({"heading": m.group(0).strip(), "section": named, "first_line": lines[0] if lines else ""})
    return found


def plan_duplicates(plan):
    exact = set()
    for d in duplicate_headings(plan):
        exact.add(_norm(d["heading"].lstrip("#")))
        plan.add(path="CLAUDE.local.md", action="duplicate",
                 detail=f"your '{d['heading']}' (\"{d['first_line'][:60]}\") covers the same ground as the "
                        f"framework's '{d['section']}' section; give the rule one home before writing")
    for d in likely_overlaps(plan, exact):
        what = f"the framework's '{d['section']}' section" if d["section"] else "a framework section (possible overlap)"
        plan.add(path="CLAUDE.local.md", action="overlap",
                 detail=f"your '{d['heading']}' (\"{d['first_line'][:60]}\") may cover the same rule as {what}; review it")


def plan_rule_conflicts(plan, target):
    """Rules in the committed CLAUDE.md that a framework section covers too.
    Reported only: CLAUDE.md is the project's, and the installer never edits it."""
    path = os.path.join(target, "CLAUDE.md")
    if not os.path.exists(path):
        return
    text = read(path)
    exact = set()
    for d in duplicate_headings(plan, text):
        exact.add(_norm(d["heading"].lstrip("#")))
        plan.add(path="CLAUDE.md", action="rule-conflict",
                 detail=f"its '{d['heading']}' (\"{d['first_line'][:60]}\") and the framework's '{d['section']}' "
                        f"section both state a rule on this; agents read both files, so make them agree")
    for d in likely_overlaps(plan, exact, text):
        if not d["section"]:
            continue                                      # a single body keyword in CLAUDE.md is noise
        plan.add(path="CLAUDE.md", action="rule-conflict",
                 detail=f"its '{d['heading']}' (\"{d['first_line'][:60]}\") may state a rule the framework's "
                        f"'{d['section']}' section also covers; check they agree")


def tracked_paths(target):
    """Every path git tracks in the target, or None when git can't say."""
    try:
        out = subprocess.run(["git", "-C", target, "ls-files", "-z"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return {p for p in out.split("\0") if p}


def plan_lead_notes(plan, ctx):
    """Notes on the core team (Lead, PM and Builder): a missing core agent is recommended."""
    for name in ctx.get("core.missing", []):
        plan.add(path=".", action="note",
                 detail=f"⚠️ {name} isn't selected: the core team is the Lead, the Product Manager and a Builder; "
                        "without it, agents warn when a request needs it")


def plan_preflight(plan, target):
    """Collisions with the project's own files: tracked outputs, a committed
    state folder, and same-name skills on this machine."""
    tracked = tracked_paths(target)
    outputs = [a["path"][:-len(NEW_SUFFIX)] if a["path"].endswith(NEW_SUFFIX) else a["path"]
               for a in plan.actions
               if a["action"] in ("create", "update", "conflict", "keep", "unchanged", "merge", "mkdir", "stale", "link", "relink")
               and not a["path"].startswith(".git/")]
    if tracked is not None:
        for rel in outputs + ["CLAUDE.local.md", os.path.join(".claude", "settings.local.json")]:
            rel = rel.rstrip("/")
            hits = [t for t in tracked if t == rel or t.startswith(rel + "/")]
            if hits:
                plan.add(path=rel, action="tracked",
                         detail=f"tracked by git ({hits[0]}{', …' if len(hits) > 1 else ''}); hiding it wouldn't "
                                f"untrack it, so agents' edits would show in the project's diffs")
        for d in STATE_DIRS:
            hits = sorted(t for t in tracked if t.startswith(d + "/"))
            if hits and not any(a["path"] == d or a["path"].startswith(d + "/") for a in plan.actions if a["action"] == "tracked"):
                plan.add(path=d + "/", action="committed-local",
                         detail=f"the project commits files here ({hits[0]}{', …' if len(hits) > 1 else ''}), but the "
                                f"framework keeps personal state in this folder and hides all of it from git")
    names = sorted({a["path"].split("/")[2].replace(NEW_SUFFIX, "") for a in plan.actions
                    if a["action"] in ("link", "relink", "conflict", "unchanged") and a["path"].startswith(LINK_DIR + "/")})
    for name in names:
        if os.path.isdir(os.path.join(USER_SKILLS, name)):
            plan.add(path=os.path.join("~", ".claude", "skills", name), action="skill-clash",
                     detail="a skill of the same name is installed for your whole account; the project's copy and "
                            "this one compete for the same command")


def build_plan(answers, target):
    common_dir = check_main_checkout(target)
    manifest = json.loads(read(os.path.join(TEMPLATES, "manifest.json")))
    ctx = derive(answers, target)
    state = load_state(target)
    plan = Plan()
    excludes = list(manifest["exclude_always"])
    folders = set()
    on = lambda key: truthy(ctx.get(key, False))
    for f in manifest["files"]:
        if not on(f["when"]):
            if os.path.exists(os.path.join(target, f["out"])):
                plan.add(path=f["out"], action="stale", detail="its agent is no longer selected; left in place")
            continue
        content = render_text(read(os.path.join(TEMPLATES, f["template"])), ctx)
        plan_file(plan, target, state, f["out"], content, f.get("mode", "managed"))
        if f["out"].startswith(SKILLS_REL + "/"):
            folders.add(skill_folder(f["out"]))

    for g in manifest.get("generated", []):
        if on(g["when"]):
            content = json.dumps(GENERATORS[g["generator"]](ctx), indent=2) + "\n"
            plan_file(plan, target, state, g["out"], content)
            folders.add(skill_folder(g["out"]))

    for c in manifest["copy"]:
        if on(c["when"]):
            plan_file(plan, target, state, c["out"], read(os.path.join(TEMPLATES, c["src"])), executable=True)
            folders.add(skill_folder(c["out"]))

    excludes += plan_links(plan, target, folders)

    plan_claude_local(plan, target, state, manifest["claude_local"], ctx)

    hooks = [h for h in manifest["hooks"] if on(h["when"])]
    if hooks:
        plan_settings(plan, target, hooks, ctx)

    for d in manifest["dirs"]:
        if on(d["when"]) and not os.path.isdir(os.path.join(target, d["path"])):
            plan.add(path=d["path"] + "/", action="mkdir")

    plan_excludes(plan, common_dir, list(dict.fromkeys(excludes)))
    if is_retrofit(target, manifest):
        plan_retrofit(plan)
    else:
        plan_duplicates(plan)                             # reported on every run; only a retrofit is held back
    plan_rule_conflicts(plan, target)
    plan_preflight(plan, target)
    plan_lead_notes(plan, ctx)
    return plan, ctx


GENERATORS = {"message_schema": message_schema}


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------

# What an update can change, and so what a backup copies. Never all of .claude/:
# it can hold worktrees with their dependencies and build output (gigabytes).
BACKUP_RELS = ("CLAUDE.local.md", os.path.join(".claude", "skills"), os.path.join(".claude", "settings.json"),
               os.path.join(".claude", "settings.local.json"), ROOT_REL)


def backup(target, dest):
    """Copy the project's own agent setup aside, keeping symlinks as links.
    Two runs in the same second would share a stamp: the second gets "-2"."""
    dest, base_dest, n = dest.rstrip("/"), dest.rstrip("/"), 2
    while os.path.exists(dest):
        dest, n = f"{base_dest}-{n}", n + 1
    os.makedirs(dest)
    for rel in BACKUP_RELS:
        src = os.path.join(target, rel)
        if os.path.isdir(src):
            ignore = shutil.ignore_patterns("backup") if rel == ROOT_REL else None   # never copy the backups themselves
            shutil.copytree(src, os.path.join(dest, rel), symlinks=True, ignore=ignore)
        elif os.path.exists(src):
            os.makedirs(os.path.dirname(os.path.join(dest, rel)) or dest, exist_ok=True)
            shutil.copy2(src, os.path.join(dest, rel))


def apply(plan, target):
    for a in plan.actions:                              # the backup comes before any write
        if a["action"] == "backup":
            backup(target, os.path.join(target, a["path"]))
    for a in plan.actions:
        kind = a["action"]
        if kind in ("unchanged", "keep", "stale", "retrofit", "duplicate", "overlap", "backup",
                    "note", "rule-conflict", "skill-clash"):
            continue
        if kind == "mkdir":
            os.makedirs(os.path.join(target, a["path"]), exist_ok=True)
            continue
        if kind in ("link", "relink"):
            path = os.path.join(target, a["path"])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.islink(path):
                os.unlink(path)
            os.symlink(a["target"], path)
            continue
        if kind == "conflict" and "target" in a:              # a link beside the project's own folder
            path = os.path.join(target, a["path"])
            if not os.path.islink(path):
                os.symlink(a["target"], path)
            continue
        if kind == "append":
            path = a["abspath"]
            os.makedirs(os.path.dirname(path), exist_ok=True)
            existing = read(path) if os.path.exists(path) else ""
            with open(path, "a", encoding="utf-8") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(a["content"])
            continue
        path = os.path.join(target, a["path"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(a["content"])
        if a.get("executable"):
            os.chmod(path, 0o755)
    state_path = os.path.join(target, STATE_REL)
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    # The version this install now runs, and where the framework lives, so
    # team.py version can compare it with what's available.
    plan.state["framework"] = {"version": framework_version(), "root": FRAMEWORK_ROOT}
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(plan.state, f, indent=2, sort_keys=True)
        f.write("\n")


def summary(plan):
    width = max((len(a["action"]) for a in plan.actions), default=0)
    lines = []
    for a in plan.actions:
        line = f"{a['action']:<{width}}  {a['path']}"
        if a.get("detail"):
            line += f"  ({a['detail']})"
        lines.append(line)
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--answers", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true", help="print the plan as JSON")
    p.add_argument("--show-sections", action="store_true",
                   help="also print the CLAUDE.local.md text this run would write (always on in a retrofit)")
    p.add_argument("--allow-duplicates", action="store_true",
                   help="write a retrofit even though duplicate headings remain")
    args = p.parse_args(argv)

    target = os.path.realpath(args.target)
    answers_text = read(args.answers)
    plan, _ = build_plan(json.loads(answers_text), target)
    if args.json:
        print(json.dumps([{k: v for k, v in a.items() if k not in ("content", "abspath")}
                          for a in plan.actions], indent=2))
    else:
        installed = load_state(target).get("framework", {}).get("version", "none recorded")
        print(f"Agent Team {framework_version()} (this install: {installed})\n")
        print(summary(plan))
    if args.show_sections or plan.retrofit:
        for a in plan.actions:
            if a["path"].startswith("CLAUDE.local.md") and a.get("content") is not None:
                print(f"\n----- {a['path']} ({a['action']}) -----\n{a['content']}", end="")
    duplicates = [a for a in plan.actions if a["action"] == "duplicate"]
    blocking = [a for a in plan.actions if a["action"] in BLOCKING]
    if not args.dry_run:
        if blocking:
            print(f"\nNot written: {len(blocking)} path(s) collide with files the project tracks "
                  "(see the 'tracked' and 'committed-local' lines). Untrack or move them first.", file=sys.stderr)
            return 4
        if duplicates and plan.retrofit and not args.allow_duplicates:
            print(f"\nNot written: {len(duplicates)} duplicate heading(s) in CLAUDE.local.md. Give each rule one "
                  "home first (see the installer's retrofit steps), or pass --allow-duplicates.", file=sys.stderr)
            return 3
        apply(plan, target)
        kept = os.path.join(target, ANSWERS_REL)             # the install keeps the answers it was rendered from
        if os.path.realpath(args.answers) != os.path.realpath(kept):
            os.makedirs(os.path.dirname(kept), exist_ok=True)
            with open(kept, "w", encoding="utf-8") as f:
                f.write(answers_text)
    return 1 if any(a["action"] == "conflict" for a in plan.actions) else 0


if __name__ == "__main__":
    sys.exit(main())
