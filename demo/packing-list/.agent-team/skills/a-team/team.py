#!/usr/bin/env python3
"""The team record: who is on the one team, and who holds lead duties.

Membership is explicit. A session is on the team only after it joins, and
everything that involves "the team" (standups, retros, broadcasts, branch
checks, handoffs) reads the active members here, never the session list.

  team.py whoami [--ref REF]
      This session's ids, as JSON: the desktop app's host session id, Claude
      Code's own session id, and the ListAgents ref if given. Every tool
      resolves "who am I" this way.
  team.py join PERSONA [--session ID] [--ref REF] [--item ITEM]
      Join the team. The session's ids are found as whoami does (--session
      adds one more); all of them are stored as the member's aliases, so a
      message carrying any of them maps to this member.
      Titles carry the repo's name ("<repo> · Lead Agent"), so sessions from
      different repos never share a title. PERSONA is one of: lead,
      product_manager, design, devops, reviewer, builder.
      - One team per repo. The repo is its remote ("github.com/owner/repo"),
        or the main checkout's path when there is no remote. Every copy's
        team is listed in ~/.agent-team/teams.json, and a second clone of a
        repo whose team is live in another copy is refused (exit 4).
        Worktrees share their main checkout's team, so they're never refused.
      - If there's no team yet, only lead may join, and joining creates it,
        with a new team id.
      - Every other persona needs an active Lead Agent: only the Lead Agent
        holds lead duties.
      - Single-instance personas (all but builder) are refused while another
        active session holds them.
      - Builders get the next free "Builder Agent N" title.
      - Lead duties go to the Lead Agent when it joins. When it leaves, no
        one holds them until a Lead Agent joins again.
      Rejoining with the same session is harmless, and updates the item when
      --item names a new one. A member marked gone or left that rejoins
      from the same session gets its old record, seat and title back.
      Prints the result as JSON.
  team.py leave --session ID
  team.py mark-gone TITLE_OR_PERSONA
      Take a member off the team (status "left" or "gone"). When the Lead
      Agent goes, no one holds lead duties until a Lead Agent joins again.
  team.py register
      Add the repo to an older team record and claim it in the machine-wide
      list. `/agent-team update` runs it; join does the same on its own. Lists
      members to retitle on their next join, and, separately, "unfindable"
      members: recorded only under a ListAgents ref, so they can't be found
      again and are stale seats.
  team.py name [group]   The team's alias, id and repo, on one line; with
                         "group", the name of its sidebar group.
  team.py alias NAME
      Set the team's alias: its friendly name ("Web Team"). A team has
      none until it's set, here or by the install's team.alias answer. It
      must be unique on this machine, ignoring case (exit 4 names the team
      holding it). Session titles keep the repo prefix; the alias never
      renames them. The sidebar group is "<alias> (<team id>)", or the bare
      team id while there's no alias.
  team.py restart --live "REF REF ..."
      After the team's sessions have closed (an app restart, a new day): free
      the seats of members that are really gone, in two runs, keeping the
      team id, alias and history. A session that resumes keeps its session
      ids but gets a new ListAgents ref, so a ref alone can't tell.
      - First run: members with one of the live refs among their ids stay.
        The rest are listed as "pending" and nothing is marked yet: send
        each a standup_request.
      - Second run, after one standup round: a pending member heard from
        since the first run (any message received from it) stays; the rest
        are marked gone.
      Run only on the user's yes, typed in the session that will lead.
  team.py members        Active members, one per line, with their ids.
  team.py handoff [--session ID] [--item ITEM] [--branch B] [--pr URL]
      Write this member's shift handoff to .agent-team/team/handoffs/ from
      two sources, never from memory: what msg.py open lists (asked of it,
      waiting on others) and its notes file, .agent-team/team/notes/<member>.md.
      Prints the file's path, for the `handoff` message.
  team.py unannounced [--grace SECONDS]
      For the lead's standup: active members, other than the lead, that
      haven't been heard from since they joined: no message of any type from
      them has been received (a "received" entry in
      .agent-team/team/messages.jsonl, which msg.py check writes). Once
      SECONDS have passed since joining (default 120), a member whose join
      was logged as sent is "undelivered" (it never arrived), and one with no
      join at all is "unannounced". Before that, it's "pending": its join is
      probably on its way. A member whose join was sent is "unchecked"
      instead of "undelivered" when the lead has logged no receipt of any
      message since that member joined: the join most likely arrived, and
      the lead hasn't been running msg.py check. Prints JSON.
  team.py version        The Agent Team version this project runs (recorded
      by the installer), the latest one available, and the changelog
      entries for each version in between. Prints JSON. Exit 0 when
      current, 1 when an update is available.
  team.py lead           The member holding lead duties (exit 1 if none).
  team.py need ROLE [--for "WHAT WAS ASKED"]
                         Is the role a request needs on the team? Exit 0 and its
                         title when it's running. Otherwise exit 1, printing the
                         warning to show the operator, word for word: whether to
                         start it (installed) or add it (/agent-team update).
                         ROLE is a persona or a plain name: pm, designer,
                         github, release, review.
  team.py roles          Every role: running, installed but not running, or
                         not installed.
  team.py is-member ID   Exit 0 if that session is an active member, else 1.
  team.py show           The whole record, as JSON.

Exit codes: 0 ok; 1 a "no" answer; 3 refused because no lead is available;
4 refused because the persona is already held, or the repo's team lives in
another copy; 2 usage error.

The record lives in <main checkout>/.agent-team/team/team.json, which is
personal and never committed. It's written only here, atomically, so it is
always valid JSON. The machine-wide list lives in $AGENT_TEAM_HOME, or
~/.agent-team when that isn't set. Standard library only; Python 3.9+.
"""

import datetime as dt
import json
import os
import re
import secrets
import subprocess
import sys

TITLES = {
    "lead": "Lead Agent",
    "product_manager": "Product Manager Agent",
    "design": "Design Agent",
    "devops": "DevOps Agent",
    "reviewer": "Code Review Agent",
    "builder": "Builder Agent",
}
LEADERS = ("lead",)                     # only the Lead Agent starts a team or holds lead duties
REF = re.compile(r"^[0-9a-f]{6}$")      # a ListAgents ref: short, and changes when the app restarts
# Where a session can find its own ids, in order of preference.
SESSION_ENV = ("CLAUDE_CODE_HOST_SESSION_ID", "CLAUDE_CODE_SESSION_ID")


def session_ids(extra=()):
    """This session's ids: the desktop host id, Claude Code's session id, then
    anything passed in (a --session or a ListAgents --ref). Empty ones drop."""
    ids = list(extra) + [os.environ.get(k, "") for k in SESSION_ENV]   # an explicit id wins
    return [i for i in dict.fromkeys(ids) if i]


class Refused(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def root(checkout=None):
    """The project's .agent-team folder, in the main checkout: every file the framework keeps."""
    return os.path.join(checkout or main_checkout(), ".agent-team")


def record_path(checkout=None):
    return os.path.join(root(checkout), "team", "team.json")


def registry_path():
    home = os.environ.get("AGENT_TEAM_HOME") or os.path.join(os.path.expanduser("~"), ".agent-team")
    return os.path.join(home, "teams.json")


def answer(checkout, *keys):
    """One saved install answer, or None."""
    try:
        with open(os.path.join(root(checkout), "answers.json"), encoding="utf-8") as f:
            value = json.load(f)
        for k in keys:
            value = value[k]
        return value or None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remote_name(checkout):
    """The working remote the install was set up with, else origin."""
    return answer(checkout, "git", "remote") or "origin"


def repo_identity(checkout):
    """The repo a checkout belongs to: its remote as "host/owner/repo", so
    every clone agrees, or the checkout's own path when it has no remote."""
    url = subprocess.run(["git", "-C", checkout, "config", "--get", f"remote.{remote_name(checkout)}.url"],
                         capture_output=True, text=True).stdout.strip()
    m = re.match(r"^(?:[a-z+]+://)?(?:[^@/]+@)?([^/:]+)(?::\d+)?[:/]+(.+?)(?:\.git)?/*$", url)
    if not m:
        return os.path.realpath(checkout)
    return f"{m.group(1).split(':')[0].lower()}/{m.group(2)}"


def repo_name(repo):
    return repo.rstrip("/").rsplit("/", 1)[-1]


def claim_repo(team, checkout):
    """Record this copy as the home of its repo's team, unless another copy
    of the same repo already holds a live team (one team per repo)."""
    path = registry_path()
    registry = load(path) or {"repos": {}}
    entry = registry["repos"].get(team["repo"])
    here = os.path.realpath(checkout)
    if entry and entry["checkout"] != here:
        other = load(record_path(entry["checkout"])) if os.path.isdir(entry["checkout"]) else None
        if other and active(other):
            raise Refused(4, f"{team['repo']} already has a team ({entry['team_id']}) in {entry['checkout']}. "
                             "One team per repo: run the agents in that copy, or in a worktree of it.")
    registry["repos"][team["repo"]] = {"checkout": here, "team_id": team["team_id"], "alias": team.get("alias"),
                                       "updated": now()}
    save(path, registry)


def backfill(team, checkout, project=None):
    """Give a record made by an older team.py its repo and project."""
    team.setdefault("repo", repo_identity(checkout))
    team.setdefault("project", project or repo_name(team["repo"]))
    team.setdefault("alias", answer(checkout, "team", "alias"))


def group_name(team):
    """The desktop app's sidebar group for this team: "<alias> (<team id>)",
    or the bare team id until an alias is set."""
    return f"{team['alias']} ({team['team_id']})" if team.get("alias") else team["team_id"]


def alias_holder(alias, repo):
    """The other team on this machine already using this alias, if any."""
    registry = load(registry_path()) or {"repos": {}}
    return next(((r, e) for r, e in registry["repos"].items()
                 if r != repo and (e.get("alias") or "").casefold() == alias.casefold()), None)


def now():
    return dt.datetime.now().replace(microsecond=0).isoformat()


# The roles a request can need, by persona, and the plain names an agent may use.
ROLE_NAMES = {"lead": "lead", "product_manager": "product_manager", "pm": "product_manager",
              "product-manager": "product_manager", "design": "design", "designer": "design",
              "devops": "devops", "release": "devops",
              "reviewer": "reviewer", "review": "reviewer", "code_review": "reviewer",
              "code-review": "reviewer", "builder": "builder"}


def skill_name(persona):
    if persona == "reviewer":           # its skill is named for the work
        return "a-team-code-review-agent"
    return "a-team-" + persona.replace("_", "-") + "-agent"


def role_state(team, persona, checkout=None):
    """('running', member), ('installed', None) or ('missing', None)."""
    member = next((m for m in active(team or {}) if m["persona"] == persona), None)
    if member:
        return "running", member
    installed = os.path.isdir(os.path.join(root(checkout), "skills", skill_name(persona)))
    return ("installed" if installed else "missing"), None


def release_on(checkout=None):
    """Whether the install turned on the DevOps Agent's release work."""
    path = os.path.join(root(checkout), "answers.json")
    try:
        with open(path, encoding="utf-8") as f:
            answers = json.load(f)
    except (OSError, ValueError):
        return False
    return bool((answers.get("release") or {}).get("enabled"))


def need_warning(persona, state, why):
    role = TITLES[persona]
    reason = f": {why}" if why else ""
    start = (f"Start it with /{skill_name(persona)}." if state == "installed" else
             "This team doesn't have one: add it with /agent-team update.")
    return f"⚠️ Needs the {role}{reason}. {start} Or tell me to go ahead without it, for this request only."


def load(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, team):
    """Write to a temporary file, then rename over the record, so a crash
    mid-write can never leave a half-written team.json."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(team, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def active(team):
    return [m for m in team["members"] if m["status"] == "active"]


def slug(title):
    """'<repo> · Builder Agent 1' -> 'builder-agent-1': a member's file name."""
    return re.sub(r"[^a-z0-9]+", "-", base_title(title).lower()).strip("-")


def notes_path(member, checkout=None):
    return os.path.join(root(checkout), "team", "notes", slug(member["title"]) + ".md")


def write_handoff(team, member, item=None, branch=None, pr=None, checkout=None):
    """The shift handoff, built from the message log and the member's notes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("agent_team_msg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "msg.py"))
    msg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(msg)
    entry = msg.ledger(member["title"])
    notes = notes_path(member, checkout)
    stamp = dt.datetime.now()
    lines = [f"# Shift handoff: {member['title']}", "",
             f"Written {stamp:%Y-%m-%d %H:%M} by `team.py handoff`, from the message log and this member's notes file.", "",
             "## In flight",
             f"- Item: {item or member.get('item') or 'none'}"]
    if branch:
        lines.append(f"- Branch: {branch}")
    if pr:
        lines.append(f"- PR: {pr}")
    for key, label, verb in (("asked_of_me", "Asked of me, not yet answered", "from"),
                             ("waiting_on_others", "Waiting on others", "to")):
        lines += ["", f"## {label}"]
        rows = entry[key]
        lines += [f"- {r['id']} `{r['type']}` {r['item'] or '-'}, {verb} {r['with']}, {r['age']} old"
                  + ("" if key == "asked_of_me" else (", received" if r["acknowledged"] else ", not acknowledged"))
                  for r in rows] or ["- none"]
    lines += ["", "## Notes"]
    if os.path.exists(notes):
        with open(notes, encoding="utf-8") as f:
            lines.append(f.read().strip() or "(the notes file is empty)")
    else:
        lines.append(f"(no notes file at {os.path.relpath(notes, checkout or main_checkout())})")
    folder = os.path.join(root(checkout), "team", "handoffs")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{slug(member['title'])}-{stamp:%Y-%m-%d}.md")
    if os.path.exists(path):
        path = path[:-3] + f"-{stamp:%H%M%S}.md"
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def aliases(member):
    return member.get("aliases") or [member["session"]]


def find_active(team, session):
    """The active member any of whose ids is this one."""
    return next((m for m in active(team) if session in aliases(m)), None)


def lead_member(team):
    """The active Lead Agent holding lead duties."""
    return next((m for m in active(team) if m["session"] == team.get("lead") and m["persona"] in LEADERS), None)


def titled(team, base):
    """A persona title with the project in front, so titles are unique across projects."""
    return f"{team['project']} · {base}" if team.get("project") else base


def base_title(title):
    """A title without its repo prefix."""
    return title.split(" · ", 1)[-1]


def pass_lead_on(team, leaving):
    """When the Lead Agent leaves, no one takes lead duties over: the team
    waits for a Lead Agent to join again."""
    if team.get("lead") == leaving["session"]:
        team["lead"] = None
    return None


def join(team, persona, ids, item=None, project=None, checkout=None):
    if persona not in TITLES:
        raise Refused(2, f"unknown persona {persona!r}; one of {', '.join(TITLES)}")
    events = []
    if team is None:
        if persona not in LEADERS:
            raise Refused(3, "There's no team yet, and only the Lead Agent can start one. "
                             "Start the Lead Agent first (/a-team-lead-agent).")
        team = {"team_id": "team-" + secrets.token_hex(4), "created": now(), "lead": None, "members": []}
        events.append(f"created {team['team_id']}")

    checkout = checkout or main_checkout()
    backfill(team, checkout, project)
    claim_repo(team, checkout)
    if not ids:
        raise Refused(2, "no session id found; pass --session, or --ref with this session's ListAgents ref")
    session = ids[0]
    mine = next((m for i in ids for m in [find_active(team, i)] if m), None)
    if mine and mine["persona"] == persona:
        mine["aliases"] = list(dict.fromkeys(aliases(mine) + ids))   # learn any new alias
        events = ["already a member"]
        if item and item != mine.get("item"):
            events.append(f"item {mine.get('item') or 'none'} -> {item}")
            mine["item"] = item
        want = titled(team, base_title(mine["title"]))
        if mine["title"] != want:                                      # a title from before repo prefixes
            mine["title"] = want
            events.append(f"retitled to {want}: rename this session to match")
        return team, mine, events
    if mine:
        raise Refused(4, f"This session is already on the team as {mine['title']}.")
    # The same session, marked gone or left (a restart that came too early): its old seat back.
    former = next((m for m in reversed(team["members"]) if m["status"] != "active" and m["persona"] == persona
                   and set(aliases(m)) & set(ids)), None)

    if persona not in LEADERS and lead_member(team) is None:
        raise Refused(3, "No Lead Agent is on the team, and the Lead Agent orchestrates it, so no one else "
                         "can join. Start the Lead Agent first (/a-team-lead-agent).")

    if persona == "builder":
        taken = {m["title"] for m in active(team) if m["persona"] == "builder"}
        n = 1
        while titled(team, f"Builder Agent {n}") in taken:
            n += 1
        title = titled(team, f"Builder Agent {n}")
        if former and titled(team, base_title(former["title"])) not in taken:
            title = titled(team, base_title(former["title"]))
    else:
        holder = next((m for m in active(team) if m["persona"] == persona), None)
        if holder:
            raise Refused(4, held_message(team, holder))
        title = titled(team, TITLES[persona])

    if former and (persona != "builder" or titled(team, base_title(former["title"])) == title):
        member = former
        member.update({"title": title, "aliases": list(dict.fromkeys(aliases(former) + ids)), "joined": now(),
                       "status": "active", "item": item or former.get("item", ""), "cwd": os.getcwd()})
        member.pop("left", None)
        events.append(f"rejoined your old seat as {title}")
    else:
        member = {"persona": persona, "title": title, "session": session, "aliases": ids, "joined": now(),
                  "status": "active", "item": item or "", "cwd": os.getcwd()}
        team["members"].append(member)

    # The lead is recorded by the member's own session id. A rejoined seat keeps
    # its old id, which may differ from the id this join arrived with.
    if persona == "lead":
        previous = lead_member(team)
        team["lead"] = member["session"]
        if previous and previous is not member:
            events.append(f"lead duties moved from {previous['title']} to {title}")
    return team, member, events


def held_message(team, holder):
    """Why a persona can't be joined, and how to tell whether its holder is
    still around. Only the user decides that it's gone."""
    lines = [f"{TITLES[holder['persona']]} is already held by {holder['title']} "
             f"(ids {', '.join(aliases(holder))}, joined {holder['joined']})."]
    if holder.get("cwd"):
        lines.append(f"It joined from {holder['cwd']}.")
    if " · " not in holder["title"]:
        lines.append("Its title has no repo prefix, so a ListAgents session with that bare title may belong to "
                     "another repo. Never take that one to be this holder, and never suggest running a persona "
                     "command in it.")
    if all(REF.match(i) for i in aliases(holder)):
        lines.append("It was recorded only under a ListAgents ref, before team.py stored lasting ids, and a ref "
                     "changes when the app restarts. So unless a session titled exactly "
                     f"{titled(team, base_title(holder['title']))!r} shows up, it can't be found again: treat it "
                     "as not found, and ask the user.")
    lines.append("If this session is a fork of that member's session, it doesn't join: it's that member's "
                 "assistant, and its results go back through that member (team skill, \"Forks\").")
    lines.append("It's live only if ListAgents shows a session titled exactly "
                 f"{titled(team, base_title(holder['title']))!r}, or one whose ref is among its ids "
                 "(a ref changes when the app restarts). If none does, it may be gone, but only the user "
                 f"can say so: on their yes, run `team.py mark-gone \"{holder['title']}\"`, then join again.")
    return " ".join(lines)


def take_off(team, member, status):
    member["status"] = status
    member["left"] = now()
    was_lead = team.get("lead") == member["session"]
    pass_lead_on(team, member)
    if was_lead:
        return ["no Lead Agent is on the team now: no one else can join until one does"]
    return []


JOIN_GRACE = 120   # seconds a new member gets to send its join message


def heard_from(checkout, since=""):
    """The latest time each member (by title without the repo) was received
    from since `since`, from the message log."""
    out = {}
    log = os.path.join(root(checkout), "team", "messages.jsonl")
    if os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    msg = entry["msg"]
                except (ValueError, KeyError, TypeError):
                    continue
                sent = msg.get("sent", "")
                if entry.get("direction") == "received" and sent >= since:
                    who = base_title(msg.get("from", ""))
                    out[who] = max(out.get(who, ""), sent)
    return out


def version_key(v):
    return tuple(int(p) for p in v.split(".")) if re.fullmatch(r"\d+\.\d+\.\d+", v or "") else (-1,)


def changelog_versions(text):
    """{version: [entry titles]} from CHANGELOG.md's "## X.Y.Z (date)" sections."""
    out, current = {}, None
    for line in text.splitlines():
        head = re.match(r"^## (\d+\.\d+\.\d+)\b", line)
        if head:
            current = head.group(1)
            out[current] = []
        elif line.startswith("## "):
            current = None
        elif current and line.startswith("- "):
            title = re.match(r"^- \*\*(.+?)\*\*", line)
            out[current].append((title.group(1) if title else line[2:]).rstrip(":. "))
    return out


def version_report(checkout):
    """What this project runs, what's available, and what's in between."""
    state_file = os.path.join(root(checkout), "state.json")
    state = {}
    if os.path.exists(state_file):
        with open(state_file, encoding="utf-8") as f:
            state = json.load(f)
    framework = state.get("framework", {})
    installed, fw_root = framework.get("version"), framework.get("root")
    if not (fw_root and os.path.exists(os.path.join(fw_root, "skill", "agent-team", "VERSION"))):
        # Installs from before versions, or a root recorded through the link: follow the skill's link.
        link = os.path.join(checkout, ".claude", "skills", "agent-team")
        fw_root = os.path.dirname(os.path.dirname(os.path.realpath(link))) if os.path.exists(link) else None
    available, entries = None, {}
    if fw_root and os.path.exists(os.path.join(fw_root, "skill", "agent-team", "VERSION")):
        with open(os.path.join(fw_root, "skill", "agent-team", "VERSION"), encoding="utf-8") as f:
            available = f.read().strip()
        log = os.path.join(fw_root, "CHANGELOG.md")
        if os.path.exists(log):
            with open(log, encoding="utf-8") as f:
                entries = changelog_versions(f.read())
    missing = [{"version": v, "changes": entries[v]} for v in sorted(entries, key=version_key, reverse=True)
               if version_key(v) > version_key(installed) and (not available or version_key(v) <= version_key(available))]
    return {"installed": installed, "available": available,
            "current": bool(installed and available and version_key(installed) >= version_key(available)),
            "missing": missing}


def unannounced(team, checkout, grace=JOIN_GRACE, at=None):
    """Active members, other than the lead, whose join hasn't been received
    since they joined: undelivered (logged as sent only) or unannounced (not
    sent) once the grace has passed, pending before. Undelivered becomes
    unchecked when the lead has logged no receipt at all since the join."""
    seen = {"sent": {}, "received": {}}       # sent: joins only; received: any message
    lead = next((m for m in active(team) if m["session"] == team.get("lead")), None)
    lead_who = base_title(lead["title"]) if lead else None
    lead_checked = ""                         # the newest message the lead logged as received
    log = os.path.join(root(checkout), "team", "messages.jsonl")
    if os.path.exists(log):
        with open(log, encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    msg, direction = entry["msg"], entry.get("direction")
                except (ValueError, KeyError, TypeError):
                    continue
                who = base_title(msg.get("from", ""))
                if direction == "received" or (direction == "sent" and msg.get("type") == "join"):
                    seen[direction][who] = max(seen[direction].get(who, ""), msg.get("sent", ""))
                if direction == "received" and lead_who and base_title(msg.get("to", "")) == lead_who:
                    lead_checked = max(lead_checked, msg.get("sent", ""))
    at = at or dt.datetime.now()
    out = {"unannounced": [], "undelivered": [], "unchecked": [], "pending": []}
    for m in active(team):
        who = base_title(m["title"])
        if m["session"] == team.get("lead") or seen["received"].get(who, "") >= m["joined"]:
            continue
        age = (at - dt.datetime.strptime(m["joined"], "%Y-%m-%dT%H:%M:%S")).total_seconds()
        if age <= grace:
            out["pending"].append(m["title"])
        elif seen["sent"].get(who, "") >= m["joined"]:
            out["undelivered" if lead_checked >= m["joined"] else "unchecked"].append(m["title"])
        else:
            out["unannounced"].append(m["title"])
    return out


def main(argv):
    path = record_path()
    team = load(path)
    if not argv:
        sys.stderr.write(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    opts, args = {}, []
    while rest:
        if rest[0].startswith("--") and len(rest) > 1:
            opts[rest[0][2:]] = rest[1]
            rest = rest[2:]
        else:
            args.append(rest.pop(0))
    try:
        if cmd == "whoami":
            print(json.dumps({"ids": session_ids([opts["ref"]] if "ref" in opts else [])}))
            return 0
        if cmd == "join" and args:
            extra = [opts[k] for k in ("session", "ref") if k in opts]
            team, member, events = join(team, args[0], session_ids(extra), opts.get("item"), opts.get("project"))
            save(path, team)
            print(json.dumps({"team_id": team["team_id"], "alias": team["alias"], "group": group_name(team),
                              "title": member["title"],
                              "lead": (lead_member(team) or {}).get("title"), "events": events}, indent=2))
            return 0
        if cmd in ("leave", "mark-gone"):
            if team is None:
                raise Refused(1, "There's no team.")
            if cmd == "leave":
                member = next((m for i in session_ids([opts["session"]] if "session" in opts else [])
                               for m in [find_active(team, i)] if m), None)
            elif cmd == "mark-gone" and args:
                key = args[0]
                member = next((m for m in active(team)
                               if key in (m["title"], base_title(m["title"]), m["persona"]) or key in aliases(m)), None)
            else:
                raise Refused(2, __doc__)
            if member is None:
                raise Refused(1, "No active member matches.")
            events = take_off(team, member, "left" if cmd == "leave" else "gone")
            save(path, team)
            print(json.dumps({"title": member["title"], "status": member["status"], "events": events}, indent=2))
            return 0
        if cmd == "register":
            if team is None:
                raise Refused(1, "There's no team yet.")
            checkout = main_checkout()
            backfill(team, checkout, opts.get("project"))
            wanted = answer(checkout, "team", "alias")             # a changed team.alias answer applies here
            if wanted and wanted != team.get("alias"):
                other = alias_holder(wanted, team["repo"])
                if other:
                    raise Refused(4, f"{wanted!r} is already the alias of {other[1]['team_id']} ({other[0]}). "
                                     "Change the team.alias answer.")
                team["alias"] = wanted
            claim_repo(team, checkout)
            save(path, team)
            unfindable = [m["title"] for m in active(team) if all(REF.match(i) for i in aliases(m))]
            retitle = [m["title"] for m in active(team)
                       if m["title"] != titled(team, base_title(m["title"])) and m["title"] not in unfindable]
            print(json.dumps({"team_id": team["team_id"], "alias": team["alias"], "repo": team["repo"],
                              "project": team["project"],
                              "retitle_on_next_join": retitle, "unfindable": unfindable}, indent=2))
            return 0
        if cmd == "name":
            if team is None:
                raise Refused(1, "There's no team yet.")
            backfill(team, main_checkout())
            if "group" in args:
                print(group_name(team))
            else:
                print(f"{team['alias'] or 'no alias'} ({team['team_id']}, {team['repo']})")
            return 0
        if cmd == "alias" and args:
            if team is None:
                raise Refused(1, "There's no team yet.")
            checkout = main_checkout()
            backfill(team, checkout)
            alias = " ".join(args).strip()
            if not alias:
                raise Refused(2, "The alias can't be empty.")
            other = alias_holder(alias, team["repo"])
            if other:
                raise Refused(4, f"{other[1].get('alias')!r} is already the alias of {other[1]['team_id']} "
                                 f"({other[0]}, in {other[1]['checkout']}). Pick another.")
            before, team["alias"] = team.get("alias"), alias
            claim_repo(team, checkout)
            save(path, team)
            print(json.dumps({"team_id": team["team_id"], "alias": alias, "was": before,
                              "group": group_name(team)}, indent=2))
            return 0
        if cmd == "restart":
            if team is None:
                raise Refused(1, "There's no team.")
            live = set((opts.get("live") or "").replace(",", " ").split())
            unmatched = [m for m in active(team) if not live & set(aliases(m))]
            pending = team.get("restart")
            if not pending:
                if unmatched:                          # first run: mark nobody yet; resumed sessions get new refs
                    team["restart"] = {"started": now(), "pending": [m["title"] for m in unmatched]}
                    save(path, team)
                print(json.dumps({"team_id": team["team_id"], "alias": team.get("alias"),
                                  "pending": [m["title"] for m in unmatched], "marked_gone": [],
                                  "next": ("Each pending member may have resumed under a new ref. Send each a "
                                           "standup_request, and run restart again after one standup round."
                                           if unmatched else "Every member is live.")}, indent=2))
                return 0
            heard = heard_from(main_checkout(), pending["started"])
            gone, kept, events = [], [], []
            for m in unmatched:
                if base_title(m["title"]) in heard:
                    kept.append(m["title"])
                else:
                    events += take_off(team, m, "gone")
                    gone.append(m["title"])
            team.pop("restart", None)
            save(path, team)
            print(json.dumps({"team_id": team["team_id"], "alias": team.get("alias"), "marked_gone": gone,
                              "kept_heard_from": kept, "still_active": [m["title"] for m in active(team)],
                              "events": events}, indent=2))
            return 0
        if cmd == "handoff":
            if team is None:
                raise Refused(1, "There's no team.")
            member = next((m for i in session_ids([opts["session"]] if "session" in opts else [])
                           for m in [find_active(team, i)] if m), None)
            if member is None:
                raise Refused(1, "This session isn't an active member; pass --session.")
            print(os.path.relpath(write_handoff(team, member, opts.get("item"), opts.get("branch"), opts.get("pr")),
                                  main_checkout()))
            return 0
        if cmd == "members":
            for m in active(team or {"members": []}):
                flag = " (lead duties)" if team and team.get("lead") == m["session"] else ""
                print(f"{m['title']}\t{','.join(aliases(m))}\t{m['item']}{flag}")
            return 0
        if cmd in ("pause", "resume") and team:
            if cmd == "pause":
                if not args:
                    raise Refused(2, "team.py pause needs a reason")
                team["paused"] = {"since": now(), "reason": " ".join(args)}
            else:
                team.pop("paused", None)
            save(path, team)
            print(json.dumps({"team_id": team["team_id"], "paused": team.get("paused")}, indent=2))
            return 0
        if cmd == "paused":
            pause = (team or {}).get("paused")
            if not pause:
                return 1
            print(f"paused since {pause['since']}: {pause['reason']}")
            return 0
        if cmd == "version":
            report = version_report(main_checkout())
            print(json.dumps(report, indent=2))
            return 0 if report["current"] else 1
        if cmd == "unannounced":
            grace = int(opts.get("grace", JOIN_GRACE))
            print(json.dumps(unannounced(team or {"members": []}, main_checkout(), grace), indent=2))
            return 0
        if cmd == "lead":
            holder = lead_member(team) if team else None
            if not holder:
                return 1
            print(f"{holder['title']}\t{holder['session']}")
            return 0
        if cmd == "need" and len(args) == 1:
            persona = ROLE_NAMES.get(args[0].lower())
            if not persona:
                raise Refused(2, f"unknown role {args[0]!r}; one of {', '.join(sorted(set(ROLE_NAMES)))}")
            state, member = role_state(team, persona)
            if args[0].lower() == "release" and not release_on():
                reason = f": {opts['for']}" if opts.get("for") else ""
                print(f"⚠️ Needs the DevOps Agent's release work{reason}. This team hasn't turned it on: add it "
                      "with /agent-team update (release.enabled). Or tell me to go ahead without it, for this "
                      "request only.")
                return 1
            if state == "running":
                print(member["title"])
                return 0
            print(need_warning(persona, state, opts.get("for", "")))
            return 1
        if cmd == "roles" and not args:
            for persona in TITLES:
                state, member = role_state(team, persona)
                label = {"running": "running", "installed": "installed, not running", "missing": "not installed"}[state]
                print(f"{label}\t{member['title'] if member else TITLES[persona]}"
                      + (f"\t/{skill_name(persona)}" if state == "installed" else ""))
            return 0
        if cmd == "is-member" and args:
            return 0 if team and find_active(team, args[0]) else 1
        if cmd == "show":
            print(json.dumps(team, indent=2))
            return 0 if team else 1
        raise Refused(2, __doc__)
    except Refused as r:
        sys.stderr.write(f"team.py: {r}\n")
        return r.code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
