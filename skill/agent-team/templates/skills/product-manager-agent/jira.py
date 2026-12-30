#!/usr/bin/env python3
"""The Product Manager Agent's board, kept in a Jira project.

  jira.py check
      Sign in, find the project, and confirm every column's status exists.
  jira.py list [--column COLUMN] [--json]
      The project's issues, by column.
  jira.py show KEY
      One issue: its summary, type, status, parent and description.
  jira.py create --type TYPE --title TITLE --body-file FILE [--parent KEY]
                 [--labels a,b] [--priority NAME]
      A new issue (Epic, Story, Task, Bug, Subtask), with the file's text as
      its description (Jira wiki markup). Prints its key.
  jira.py edit KEY [--priority NAME] [--title TITLE] [--labels a,b]
                    [--body-file FILE] [--parent KEY]
      Change an issue's priority (on the user's decision), title, labels,
      description (the file's text, Jira wiki markup, replacing it whole) or
      parent (the epic or parent task it sits under).
  jira.py move KEY COLUMN
      Move an issue to a column (backlog, todo, in_progress, in_review,
      blocked, done) or a Jira status name, by the transition that reaches
      it; never by a transition id. Where Backlog means "To Do, in no sprint"
      (jira.json "backlog": "no_sprint"), a move to backlog takes the issue out
      of its sprint, and a move to todo puts it in the board's active sprint.
  jira.py comment KEY --body-file FILE
  jira.py link BLOCKER --blocks KEY  |  jira.py link KEY --relates KEY
  jira.py export [--out PATH]
      The board as Markdown, one section per column (a rehydration copy; Jira
      stays the only home of status).

The project key and the column-to-status map are in jira.json beside this
tool. Credentials come from JIRA_URL, JIRA_EMAIL and JIRA_API_TOKEN in the
environment, or from the env file jira.json names (KEY=value lines; `export`
allowed). They are never printed, are sent only over https, and never
follow a redirect.

Text sent to Jira (titles, descriptions, comments) is checked against the
names in .agent-team/team/names.txt, one per line: an issue names roles,
never people. A match refuses the write (exit 3).

Exit codes: 0 done, 2 usage, 3 refused (a name), 4 Jira said no or can't be
reached. Standard library only; Python 3.9+.
"""

import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
COLUMNS = (("backlog", "Backlog"), ("todo", "To Do"), ("in_progress", "In Progress"),
           ("in_review", "In Review"), ("blocked", "Blocked"), ("done", "Done"))
FIELDS = "summary,status,issuetype,priority,parent,labels"


class JiraError(Exception):
    pass


def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def config():
    with open(os.path.join(HERE, "jira.json"), encoding="utf-8") as f:
        return json.load(f)


def credentials(cfg):
    """URL, email and token: the environment first, then the env file. Never printed."""
    found = {k: os.environ.get(k) for k in ("JIRA_URL", "JIRA_EMAIL", "JIRA_API_TOKEN")}
    env_file = cfg.get("env_file")
    if env_file and not all(found.values()):
        path = env_file if os.path.isabs(env_file) else os.path.join(main_checkout(), env_file)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    m = re.match(r"\s*(?:export\s+)?(JIRA_URL|JIRA_EMAIL|JIRA_API_TOKEN)\s*=\s*(.*?)\s*$", line)
                    if m and not found[m.group(1)]:
                        found[m.group(1)] = m.group(2).strip("'\"")
    missing = [k for k, v in found.items() if not v]
    if missing:
        raise JiraError(f"set {', '.join(missing)} in the environment"
                        + (f" or in {env_file}" if env_file else "") + "; values are never printed")
    return found["JIRA_URL"].rstrip("/"), found["JIRA_EMAIL"], found["JIRA_API_TOKEN"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would carry the token to wherever it points, so it's an error instead."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Jira:
    def __init__(self, cfg):
        self.cfg = cfg
        self.url, email, token = credentials(cfg)
        parts = urllib.parse.urlsplit(self.url)
        if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
            raise JiraError("JIRA_URL must start with https://, so the token is never sent in the clear")
        self.opener = urllib.request.build_opener(NoRedirect)
        self.auth = "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()

    def call(self, method, path, body=None, query=None):
        url = self.url + path + ("?" + urllib.parse.urlencode(query) if query else "")
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Authorization": self.auth, "Accept": "application/json",
                                              "Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as r:
                raw = r.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read() or b"{}")
                why = "; ".join(detail.get("errorMessages", []) + [f"{k}: {v}" for k, v in detail.get("errors", {}).items()])
            except ValueError:
                why = ""
            raise JiraError(f"{method} {path}: HTTP {e.code}{': ' + why if why else ''}")
        except urllib.error.URLError as e:
            raise JiraError(f"can't reach Jira: {e.reason}")

    def search(self, jql):
        issues, token = [], None
        while True:
            q = {"jql": jql, "fields": FIELDS, "maxResults": 100}
            if token:
                q["nextPageToken"] = token
            page = self.call("GET", "/rest/api/3/search/jql", query=q)
            issues += page.get("issues", [])
            token = page.get("nextPageToken")
            if page.get("isLast", True) or not token:
                return issues


def names():
    path = os.path.join(main_checkout(), ".agent-team", "team", "names.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [l.strip() for l in f if l.strip() and not l.startswith("#")]


def check_names(*texts):
    found = sorted({n for n in names() for t in texts
                    if t and re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", t, re.I)})
    if found:
        sys.stderr.write(f"jira.py: refused: the text names {', '.join(found)}; name the role instead "
                         "(the user, the Product Manager Agent, a Builder Agent)\n")
        raise SystemExit(3)


def no_sprint(cfg):
    return cfg.get("backlog") == "no_sprint"


def active_sprint(jira):
    """The board's active sprint ({id, name}), or None."""
    if not jira.cfg.get("board_id"):
        return None
    found = jira.call("GET", f"/rest/agile/1.0/board/{jira.cfg['board_id']}/sprint", query={"state": "active"})
    values = found.get("values") or []
    return {"id": values[0]["id"], "name": values[0].get("name", "")} if values else None


def column_of(cfg, status):
    """The first column whose status this is (Backlog and To Do may share one)."""
    for key, _ in COLUMNS:
        if cfg["statuses"].get(key, "").lower() == (status or "").lower():
            return key
    return None


def card(cfg, issue, base, in_sprint=False):
    f = issue.get("fields", {})
    status = (f.get("status") or {}).get("name")
    column = column_of(cfg, status)
    if no_sprint(cfg) and column in ("backlog", "todo"):     # one status, told apart by the sprint
        column = "todo" if in_sprint else "backlog"
    elif in_sprint and column == "backlog":                  # an issue in a sprint is never backlog
        column = "todo"
    return {"key": issue["key"], "title": f.get("summary", ""), "type": (f.get("issuetype") or {}).get("name"),
            "status": status, "column": column, "priority": (f.get("priority") or {}).get("name"),
            "parent": (f.get("parent") or {}).get("key"), "labels": f.get("labels") or [],
            "in_sprint": in_sprint, "url": f"{base}/browse/{issue['key']}"}


def board(jira):
    cfg = jira.cfg
    issues = jira.search(f'project = "{cfg["key"]}" ORDER BY rank ASC')
    try:
        in_sprint = {i["key"] for i in jira.search(f'project = "{cfg["key"]}" AND sprint in openSprints()')}
    except JiraError:                                      # a project without sprints
        in_sprint = set()
    return [card(cfg, i, jira.url, i["key"] in in_sprint) for i in issues]


def target_status(cfg, column):
    return cfg["statuses"].get(column, column)


def read_file(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def opts(rest, flags, switches=()):
    """--flag value pairs and bare --switches, or None if anything else is there."""
    out, i = {}, 0
    while i < len(rest):
        if rest[i] in switches:
            out[rest[i]] = True
            i += 1
        elif rest[i] in flags and i + 1 < len(rest):
            out[rest[i]] = rest[i + 1]
            i += 2
        else:
            return None
    return out


def run(argv):
    cmd, rest = (argv[0], argv[1:]) if argv else (None, [])
    cfg = config()
    if cmd == "check" and not rest:
        jira = Jira(cfg)
        jira.call("GET", f"/rest/api/2/project/{cfg['key']}")
        have = {s["name"].lower() for t in jira.call("GET", f"/rest/api/2/project/{cfg['key']}/statuses")
                for s in t.get("statuses", [])}
        missing = sorted({v for v in cfg["statuses"].values() if v.lower() not in have})
        if missing:
            print(f"project {cfg['key']}: no status named {', '.join(missing)}; fix board.jira.statuses")
            return 4
        note = ""
        if no_sprint(cfg):
            if not cfg.get("board_id"):
                print("Backlog means \"in no sprint\", so jira.py needs the board: set board.jira.board_id")
                return 4
            jira.call("GET", f"/rest/agile/1.0/board/{cfg['board_id']}")
            sprint = active_sprint(jira)
            note = (f"; Backlog is To Do in no sprint, and the active sprint is {sprint['name']}" if sprint else
                    "; Backlog is To Do in no sprint, and there's no active sprint, so nothing can move to To Do yet")
        print(f"project {cfg['key']}: signed in, every column's status exists{note}")
        return 0
    if cmd == "list":
        o = opts(rest, ("--column",), ("--json",))
        if o is None:
            return None
        cards = board(Jira(cfg))
        if o.get("--column"):
            cards = [c for c in cards if c["column"] == o["--column"]]
        if o.get("--json"):
            print(json.dumps(cards, indent=2))
        else:
            for c in cards:
                print(f"{c['column'] or c['status']}\t{c['key']}\t{c['type']}\t{c['title']}")
        return 0
    if cmd == "show" and len(rest) == 1:
        i = Jira(cfg).call("GET", f"/rest/api/2/issue/{rest[0]}", query={"fields": FIELDS + ",description"})
        f = i.get("fields", {})
        print(f"{i['key']}  {(f.get('issuetype') or {}).get('name')}  {(f.get('status') or {}).get('name')}"
              f"{'  parent ' + f['parent']['key'] if f.get('parent') else ''}\n{f.get('summary', '')}\n\n{f.get('description') or ''}")
        return 0
    if cmd == "create":
        o = opts(rest, ("--type", "--title", "--body-file", "--parent", "--labels", "--priority"))
        if o is None or not {"--type", "--title", "--body-file"} <= set(o):
            return None
        body = read_file(o["--body-file"])
        check_names(o["--title"], body)
        fields = {"project": {"key": cfg["key"]}, "issuetype": {"name": o["--type"]},
                  "summary": o["--title"], "description": body}
        if o.get("--parent"):
            fields["parent"] = {"key": o["--parent"]}
        if o.get("--labels"):
            fields["labels"] = [l.strip() for l in o["--labels"].split(",") if l.strip()]
        if o.get("--priority"):
            fields["priority"] = {"name": o["--priority"]}
        print(Jira(cfg).call("POST", "/rest/api/2/issue", {"fields": fields})["key"])
        return 0
    if cmd == "edit" and rest:
        o = opts(rest[1:], ("--priority", "--title", "--labels", "--body-file", "--parent"))
        if not o:
            return None
        fields = {}
        if "--title" in o:
            check_names(o["--title"])
            fields["summary"] = o["--title"]
        if "--body-file" in o:
            body = read_file(o["--body-file"])
            check_names(body)
            fields["description"] = body
        if "--parent" in o:
            fields["parent"] = {"key": o["--parent"]}
        if "--priority" in o:
            fields["priority"] = {"name": o["--priority"]}
        if "--labels" in o:
            fields["labels"] = [l.strip() for l in o["--labels"].split(",") if l.strip()]
        Jira(cfg).call("PUT", f"/rest/api/2/issue/{rest[0]}", {"fields": fields})
        print(f"{rest[0]}: {', '.join(k.lstrip('-') for k in o)} set")
        return 0
    if cmd == "move" and len(rest) == 2:
        key, column, want = rest[0], rest[1], target_status(cfg, rest[1])
        jira = Jira(cfg)
        sprint = None
        if no_sprint(cfg) and column == "todo":
            sprint = active_sprint(jira)
            if sprint is None:
                print(f"{key}: the board has no active sprint, so nothing can move to To Do; start one in Jira first")
                return 4
        now = ((jira.call("GET", f"/rest/api/2/issue/{key}", query={"fields": "status"}).get("fields") or {})
               .get("status") or {}).get("name", "")
        if now.lower() != want.lower():
            ts = jira.call("GET", f"/rest/api/2/issue/{key}/transitions").get("transitions", [])
            t = next((t for t in ts if (t.get("to") or {}).get("name", "").lower() == want.lower()), None)
            if t is None:
                reach = ", ".join(sorted({(t.get("to") or {}).get("name", "?") for t in ts})) or "nothing"
                print(f"{key}: no transition reaches {want} from here (it can reach {reach})")
                return 4
            jira.call("POST", f"/rest/api/2/issue/{key}/transitions", {"transition": {"id": t["id"]}})
        if no_sprint(cfg) and column == "backlog":
            jira.call("POST", "/rest/agile/1.0/backlog/issue", {"issues": [key]})
            print(f"{key} -> Backlog ({want}, in no sprint)")
        elif sprint:
            jira.call("POST", f"/rest/agile/1.0/sprint/{sprint['id']}/issue", {"issues": [key]})
            print(f"{key} -> To Do ({want}, in {sprint['name']})")
        else:
            print(f"{key} -> {want}")
        return 0
    if cmd == "comment" and len(rest) == 3 and rest[1] == "--body-file":
        body = read_file(rest[2])
        check_names(body)
        Jira(cfg).call("POST", f"/rest/api/2/issue/{rest[0]}/comment", {"body": body})
        print(f"{rest[0]}: comment added")
        return 0
    if cmd == "link" and len(rest) == 3 and rest[1] in ("--blocks", "--relates"):
        kind = "Blocks" if rest[1] == "--blocks" else "Relates"
        # Jira's Blocks link reads "inward blocks outward": the blocker is the inward issue.
        Jira(cfg).call("POST", "/rest/api/2/issueLink",
                       {"type": {"name": kind}, "inwardIssue": {"key": rest[0]}, "outwardIssue": {"key": rest[2]}})
        print(f"{rest[0]} {kind.lower()} {rest[2]}")
        return 0
    if cmd == "export":
        o = opts(rest, ("--out",))
        if o is None:
            return None
        cards = board(Jira(cfg))
        lines = [f"# {cfg['project']} board", "",
                 f"Exported from Jira project {cfg['key']} on {dt.date.today().isoformat()}. "
                 "Jira is the only home of status; this file is a copy.", ""]
        for key, label in COLUMNS:
            mine = [c for c in cards if c["column"] == key]
            lines += [f"## {label}", ""] + [f"- {c['key']} ({c['type']}): {c['title']}" for c in mine] + \
                     (["- (none)"] if not mine else []) + [""]
        text = "\n".join(lines)
        if o.get("--out"):
            with open(o["--out"], "w", encoding="utf-8") as f:
                f.write(text)
            print(f"{len(cards)} issues -> {o['--out']}")
        else:
            print(text, end="")
        return 0
    return None


def main(argv):
    try:
        code = run(argv)
    except JiraError as e:
        sys.stderr.write(f"jira.py: {e}\n")
        return 4
    if code is None:
        sys.stderr.write(__doc__)
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
