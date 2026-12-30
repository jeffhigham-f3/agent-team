#!/usr/bin/env python3
"""Build, check and log typed team messages against messages.schema.json.

Every operational message between team members is a typed JSON object: an
envelope (version, type, id, team, from, to, item, re, sent, body) plus a
body whose required fields depend on the type. The schema beside this file
is the single source of truth; this tool only applies it.

  msg.py new TYPE --to TITLE [--item ITEM-n | KEY-n] [--re M-…] [--priority urgent]
                  [--ref X]... [--comment TEXT | --comment-file PATH]
                  [--session ID] [--from TITLE] [key=value | key@=PATH ...]
      Build a message from your session (default $CLAUDE_CODE_HOST_SESSION_ID),
      validate it, log it, and print it ready to send: a one-line summary,
      then the JSON in a fenced block. Send that whole block, unedited.
      Values are read as JSON when they parse (true, null, ["a","b"], {...})
      and as plain strings otherwise; a number stays text when the field
      takes text (pr=225, rev=72503046). key@=PATH reads a long value, quotes
      and all, from a file, as text. --from
      names a sender outside the team, allowed only for types whose route
      permits it (a takeover's stand_down_request).
  msg.py check [--from-session ID] [TEXT | --text TEXT]
      Check a received message: the schema, the route (may this sender send
      this type to this receiver?) and membership. Logs it when it passes.
      The text must include the message's ```json block (or be the bare
      JSON); pass the whole message as it arrived, summary line and all.
      TEXT is the message as it arrived, summary line and all: the JSON block
      is found inside it. With no TEXT, the message is read from stdin.
      Exit 0 valid; 5 outside the contract (a non-member's plain text, which
      only the lead engages with); 6 invalid; 7 misrouted.
  msg.py remind              For a UserPromptSubmit hook: reads the hook's JSON
                               on stdin and, when the prompt is a message from
                               another session, prints a reminder to check it.
                               Prints nothing otherwise, and always exits 0.
  msg.py stats [START] [END]   Counts for retros and rollups, from the log.
  msg.py catalog               The message catalog as Markdown.
  msg.py stalled [--agent MIN] [--user MIN] [--json]
      The lead's watch, run on a loop: what has waited too long, from the log.
      A request to an agent open past --agent minutes (default 15) is a nudge
      for the lead to send, once; still open a sweep later, it goes to the
      user. A decision or proposal waiting on the user, or a member waiting
      for its go-ahead, past --user minutes (default 30) goes to the user. A
      plan approval relayed to anyone but the plan's Builder goes at once.
      The user line prints only when its set changes, so a quiet sweep prints
      nothing. What was nudged and reported is kept in .agent-team/team/watch.json.
  msg.py watch [--sweep MIN]
      For the lead's Status update: a ⚠️ line when the watch hasn't swept for
      two sweep intervals (default 20 min each), or never has; nothing when
      it's live. The loop dies with the session that ran it, unnoticed otherwise.
  msg.py open [--title T | --session ID | --team] [--json]
      What's still open, from the log: requests asked of you that you haven't
      answered, and requests you sent that haven't been answered. A request
      type's x-answered-by in the schema names the replies that close it; a
      `received` only acknowledges. Default: this session's member. --team
      lists every active member. On a restart this is half of what you were
      doing; your notes file is the other half.
  msg.py owed-reloads [TITLE]  Reloads sent but not yet answered with a `reloaded`:
                               one line each (member, skill, rev, apply, message id).
                               With TITLE, only that member's.

The log is <main checkout>/.agent-team/team/messages.jsonl (personal). The
validator implements only the JSON Schema subset the schema uses (type,
required, properties, additionalProperties, enum, const, pattern, items,
minItems, maxItems, oneOf, $ref), so nothing has to be installed.
Standard library only; Python 3.9+.
"""

import datetime as dt
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(HERE, "messages.schema.json")

OK, OUTSIDE, INVALID, MISROUTED = 0, 5, 6, 7


# --------------------------------------------------------------------------
# A small JSON Schema validator: just the subset messages.schema.json uses
# --------------------------------------------------------------------------

JSON_TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict, "null": type(None)}


def _is_type(value, name):
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, JSON_TYPES[name])


def validate(value, schema, root, path="$"):
    """Return a list of error strings; empty means valid."""
    errors = []
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            target = target[part]
        return validate(value, target, root, path)
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is_type(value, n) for n in names):
            got = "null" if value is None else "array" if isinstance(value, list) else type(value).__name__
            return [f"{path}: expected {' or '.join(names)}, got {got}"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: must be one of {schema['enum']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append(f"{path}: doesn't match {schema['pattern']}")
    if isinstance(value, str) and len(value) < schema.get("minLength", 0):
        errors.append(f"{path}: must not be empty")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: needs at least {schema['minItems']} item(s)")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: at most {schema['maxItems']} item(s)")
        if "items" in schema:
            for i, item in enumerate(value):
                errors += validate(item, schema["items"], root, f"{path}[{i}]")
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing {key}")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}: unexpected field {key}")
        for key, sub in props.items():
            if key in value:
                errors += validate(value[key], sub, root, f"{path}.{key}")
    if "oneOf" in schema:
        matches = [b for b in schema["oneOf"] if not validate(value, b, root, path)]
        if len(matches) != 1:
            errors.append(f"{path}: must match exactly one message type")
    return errors


# --------------------------------------------------------------------------
# Paths, the schema, the team record, the log
# --------------------------------------------------------------------------

def main_checkout():
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True, check=True).stdout.strip()
    return os.path.dirname(common)


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def load_team():
    path = os.path.join(main_checkout(), ".agent-team", "team", "team.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def log_path():
    return os.path.join(main_checkout(), ".agent-team", "team", "messages.jsonl")


def read_log():
    path = log_path()
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def append_log(direction, msg):
    path = log_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"logged": now(), "direction": direction, "msg": msg}, ensure_ascii=False) + "\n")


def now():
    return dt.datetime.now().replace(microsecond=0).isoformat()


# --------------------------------------------------------------------------
# Routes: who may send which type to whom
# --------------------------------------------------------------------------

def active(team):
    return [m for m in (team or {}).get("members", []) if m["status"] == "active"]


def base(title):
    """A title without its repo prefix, "<repo> · Design Agent" -> "Design Agent"."""
    return (title or "").split(" · ", 1)[-1]


def member_aliases(member):
    return member.get("aliases") or [member["session"]]


def member_by_session(team, session):
    return next((m for m in active(team) if session in member_aliases(m)), None)


def member_by_title(team, title, pool=None):
    """Exact title first; then the title without its repo prefix
    ("Product Manager Agent" for "<repo> · Product Manager Agent").
    The pool is the active members unless given (a stood_down may come from one that just left)."""
    pool = active(team) if pool is None else pool
    exact = next((m for m in pool if m["title"] == title), None)
    if exact:
        return exact
    matches = [m for m in pool if base(m["title"]) == title]
    return matches[0] if len(matches) == 1 else None


def fork_parent(team, title):
    """The active member a title forks: its title plus a suffix, as the app names
    a forked session ("<repo> · Design Agent (…)")."""
    return next((m for m in active(team) if title != m["title"] and title.startswith(m["title"])
                 and title[len(m["title"]):].lstrip()[:1] in ("(", "-", "·", "[")), None)


def just_left(team):
    """Members that have left (not gone): a stood_down they sent before leaving still checks."""
    return [m for m in team.get("members", []) if m.get("status") == "left"]


def my_session_ids(extra=None):
    """Who am I: the desktop host id, Claude Code's session id, or what was passed."""
    ids = [extra or "", os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", ""), os.environ.get("CLAUDE_CODE_SESSION_ID", "")]
    return [i for i in dict.fromkeys(ids) if i]


def lead_member(team):
    """The Lead Agent holding lead duties (only the Lead Agent may)."""
    return next((m for m in active(team) if m["session"] == (team or {}).get("lead") and m["persona"] == "lead"), None)


def hub_member(team):
    pm = next((m for m in active(team) if m["persona"] == "product_manager"), None)
    return pm or lead_member(team)


def matches(token, member, team):
    """Does a route token cover this member (None = a session outside the team)?"""
    if token == "@outside":
        return member is None
    if member is None:
        return False
    if token == "@any":
        return True
    if token == "@lead":
        return member is lead_member(team)
    if token == "@hub":
        return member is hub_member(team)
    return member["persona"] == token


def route_allows(route, sender, receiver, team):
    return (any(matches(t, sender, team) for t in route["from"])
            and any(matches(t, receiver, team) for t in route["to"]))


def open_go_to_pairs(item):
    """Pairs a 'go to X' triage has opened for an item and no UNBLOCKED has closed."""
    pairs = set()
    for entry in read_log():
        m = entry["msg"]
        if m.get("item") != item:
            continue
        if m["type"] == "triage" and m["body"].get("action") == "go_to" and m["body"].get("go_to"):
            pairs.add(frozenset((base(m["to"]), base(m["body"]["go_to"]))))
        if m["type"] == "unblocked":
            pairs = {p for p in pairs if base(m["from"]) not in p}
    return pairs


def is_reply(msg):
    """Does this message answer (via re) a message its receiver sent to its sender?"""
    if not msg.get("re"):
        return False
    return any(e["msg"]["id"] == msg["re"] and e["msg"]["from"] == msg["to"] and e["msg"]["to"] == msg["from"]
               for e in read_log())


def free_route_allows(schema, sender, receiver, team, msg):
    """'@pairs': free text follows any pair another type's route allows, an open
    'go to X' pair, or a reply to a message the receiver sent the sender."""
    for name, d in schema["$defs"].items():
        route = d["x-route"]
        # Reply-only types (received, rejected) go anywhere, so they don't open routes.
        if route["lane"] != "free" and not d.get("x-reply") and route_allows(route, sender, receiver, team):
            return True
    if sender and receiver and frozenset((base(sender["title"]), base(receiver["title"]))) in open_go_to_pairs(msg.get("item")):
        return True
    for pair in schema.get("x-free-pairs", []):
        if sender and receiver and {sender["persona"], receiver["persona"]} == set(pair["between"]):
            return True
    return bool(sender and receiver and is_reply(msg))


# --------------------------------------------------------------------------
# Checking a message
# --------------------------------------------------------------------------

def extract(text):
    """The JSON object in a message: a fenced json block, or the whole text."""
    fenced = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    raw = fenced.group(1) if fenced else text.strip()
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


REMINDER = ("A message from another session arrived. If it's a team message, check it before acting on it: "
            "msg.py check --from-session <the from-session on its cross-session-message tag> "
            "with the message on stdin from a quoted heredoc, never inside quotes on the command line (team skill, Messages).")


def remind(stream):
    """The reminder hook. It never blocks or fails a prompt: any error means no reminder."""
    try:
        prompt = json.load(stream).get("prompt", "")
    except Exception:
        return 0
    if isinstance(prompt, str) and "<cross-session-message" in prompt:
        print(REMINDER)
    return 0


def semantic_errors(msg):
    """Rules a schema subset can't say: per-type x-item/x-re, and triage fields."""
    errors = []
    d = load_schema()["$defs"][msg["type"]]
    if d.get("x-item") == "required" and not msg.get("item"):
        errors.append(f"a {msg['type']} message needs an item")
    if d.get("x-re") == "required" and not msg.get("re"):
        errors.append(f"a {msg['type']} message needs re (the message it answers)")
    if msg["type"] == "relay":
        b = msg["body"]
        if b.get("applies_to") != "instruction" and not b.get("decision_id"):
            errors.append("a relay needs body.decision_id (the inbox entry it answers); only applies_to "
                          "\"instruction\" (a standing instruction or rule from the user) goes without one")
    if msg["type"] == "triage":
        b = msg["body"]
        if b["action"] == "answer" and not (b.get("answer") and b.get("settled_by")):
            errors.append("triage answer needs body.answer and body.settled_by (the D-number, story line, "
                          "spec entry or approved plan that settles it; with nothing to cite, use with_user)")
        if b["action"] == "go_to" and not (b.get("go_to") and b.get("ask")):
            errors.append("triage go_to needs body.go_to and body.ask")
    return errors


def check(text, from_session=None):
    """(exit code, reason, message or None)."""
    schema, team = load_schema(), load_team()
    msg = extract(text)
    session_member = member_by_session(team, from_session) if from_session else None
    if msg is None:
        if from_session and session_member is None:
            return OUTSIDE, "plain text from a session outside the team: outside the contract", None
        if not from_session:
            return OUTSIDE, "plain text with no sender session: outside the contract", None
        return INVALID, ("a member's message must be a typed message (no JSON envelope found; "
                         "pass the whole message, including its ```json block)"), None
    # The envelope first, then the body against its own type, so errors name
    # the exact field; then the whole schema, oneOf included, as a final check.
    envelope = {k: v for k, v in schema.items() if k != "oneOf"}
    errors = validate(msg, envelope, schema)
    if not errors and msg.get("type") in schema["$defs"]:
        errors = validate(msg["body"], schema["$defs"][msg["type"]], schema, "$.body")
    if not errors:
        errors = validate(msg, schema, schema)
    if errors:
        return INVALID, "; ".join(errors), msg
    errors = semantic_errors(msg)
    if errors:
        return INVALID, "; ".join(errors), msg
    if team and msg["team"] != team["team_id"]:
        return INVALID, f"team {msg['team']} isn't this team ({team['team_id']})", msg
    sender, receiver = member_by_title(team, msg["from"]), member_by_title(team, msg["to"])
    if sender is None and msg["type"] == "stood_down":          # sent on the way out, checked after the leave
        sender = member_by_title(team, msg["from"], pool=just_left(team))
    if from_session and sender and from_session not in member_aliases(sender):
        return INVALID, f"from says {msg['from']}, but the sending session isn't that member", msg
    route = schema["$defs"][msg["type"]]["x-route"]
    if sender is None and "@outside" not in route["from"]:
        parent = fork_parent(team, msg["from"])
        if parent:
            return OUTSIDE, (f"{msg['from']} is a fork of {parent['title']}, not a member: its results reach the "
                             f"team through {parent['title']}, which checks them and sends them in its own name "
                             "(team skill, \"Forks\")"), msg
        return OUTSIDE, f"{msg['from']} isn't an active member: outside the contract", msg
    # A reply type (received, rejected) follows its own route, @any to @any:
    # it often answers a message that was never logged, such as a hand-edited one.
    reply_type = schema["$defs"][msg["type"]].get("x-reply")
    allowed = (free_route_allows(schema, sender, receiver, team, msg) if route["lane"] == "free" and not reply_type
               else route_allows(route, sender, receiver, team))
    if not allowed:
        return MISROUTED, f"{msg['type']} from {msg['from']} to {msg['to']} isn't an allowed route", msg
    return OK, "valid", msg


# --------------------------------------------------------------------------
# Building a message
# --------------------------------------------------------------------------

def parse_value(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def takes_text(mtype, key):
    """Does this type's field take a string, and not a number?"""
    prop = load_schema()["$defs"].get(mtype, {}).get("properties", {}).get(key, {})
    kinds = prop.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    return "string" in kinds and not {"number", "integer"} & set(kinds)


def body_value(mtype, key, raw):
    """A key=value pair's value: JSON when it parses, except that a number
    stays the text it was typed as when the field takes text."""
    value = parse_value(raw)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and takes_text(mtype, key):
        return raw
    return value


def next_id():
    today = dt.date.today().strftime("%Y%m%d")
    used = [int(e["msg"]["id"][-4:]) for e in read_log() if e["msg"].get("id", "").startswith(f"M-{today}-")]
    return f"M-{today}-{max(used, default=0) + 1:04d}"


def summary_line(msg, schema):
    template = schema["$defs"][msg["type"]]["x-summary"]

    def field(match):
        key = match.group(1)
        value = msg["body"].get(key[5:]) if key.startswith("body.") else msg.get(key)
        return str(value) if value is not None else "-"
    return re.sub(r"\{([a-z_.]+)\}", field, template)


def build(mtype, to, body, session, item=None, re_id=None, priority=None, refs=None, comment=None, from_title=None):
    schema, team = load_schema(), load_team()
    if mtype not in schema["$defs"]:
        raise SystemExit(f"msg.py: unknown type {mtype!r} (not in this team's catalog)")
    me = next((m for i in my_session_ids(session) for m in [member_by_session(team, i)] if m), None)
    session = member_aliases(me)[0] if me else session
    recipient = member_by_title(team, to)
    if recipient:
        to = recipient["title"]          # the full title, project prefix included
    if me is None:
        # Only a type whose route allows senders from outside the team (a
        # takeover's stand_down_request) can be sent before joining.
        if "@outside" not in schema["$defs"][mtype]["x-route"]["from"] or not from_title:
            raise SystemExit("msg.py: this session isn't an active team member. Join first (team skill); if you "
                             "already joined, pass --session with the id you joined with (team.py whoami). "
                             "A fork of a member's session never joins or sends: hand your results to that member "
                             "(team skill, \"Forks\").")
    sender = me["title"] if me else from_title
    msg = {"v": 1, "type": mtype, "id": next_id(), "team": team["team_id"], "from": sender, "to": to,
           "item": item, "re": re_id, "sent": now(), "body": body}
    default_priority = schema["$defs"][mtype].get("x-priority")
    if priority or default_priority:
        msg["priority"] = priority or default_priority
    if refs:
        msg["refs"] = refs
    if comment:
        msg["comment"] = comment
    code, reason, _ = check("```json\n" + json.dumps(msg) + "\n```", session)
    if code != OK:
        hint = ""
        if "$.body" in reason:                       # a field is missing or the wrong shape: show a body that passes
            hint = f"\n  A {mtype} body that passes: {json.dumps(schema['$defs'][mtype]['x-example'])}"
        raise SystemExit(f"msg.py: not sent: {reason}{hint}")
    return msg, summary_line(msg, schema)


def render_message(msg, summary):
    return f"{summary}\n```json\n{json.dumps(msg, indent=1, ensure_ascii=False)}\n```"


# --------------------------------------------------------------------------
# Stats and the catalog
# --------------------------------------------------------------------------

def stats(start=None, end=None):
    entries = [e for e in read_log() if e["direction"] == "sent"]
    if start:
        entries = [e for e in entries if e["msg"]["sent"][:10] >= start]
    if end:
        entries = [e for e in entries if e["msg"]["sent"][:10] <= end]
    msgs = [e["msg"] for e in entries]
    out = [f"messages: {len(msgs)}"]
    by_type = {}
    for m in msgs:
        by_type[m["type"]] = by_type.get(m["type"], 0) + 1
    out.append("by type: " + ", ".join(f"{k} {v}" for k, v in sorted(by_type.items())))
    # Time blocked: each blocked message to the next unblocked from the same member on the same item.
    open_blocks, waits = {}, []
    for m in sorted(msgs, key=lambda m: m["sent"]):
        key = (m["from"], m.get("item"))
        if m["type"] == "blocked":
            open_blocks[key] = m["sent"]
        elif m["type"] == "unblocked" and key in open_blocks:
            waits.append((dt.datetime.fromisoformat(m["sent"]) - dt.datetime.fromisoformat(open_blocks.pop(key))).total_seconds() / 60)
    out.append(f"blocks: {by_type.get('blocked', 0)}, resolved {len(waits)}, still open {len(open_blocks)}"
               + (f", median {sorted(waits)[len(waits) // 2]:.0f}m to unblock" if waits else ""))
    rounds = {}
    for m in msgs:
        if m["type"] == "review_result":
            rounds[m["body"]["pr"]] = rounds.get(m["body"]["pr"], 0) + 1
    if rounds:
        out.append("review rounds: " + ", ".join(f"{pr.rsplit('/', 1)[-1]} {n}" for pr, n in sorted(rounds.items())))
    asked = {m["id"] for m in msgs if m["type"] == "question"}
    answered = {m["re"] for m in msgs if m["type"] == "answer"}
    out.append(f"questions: {len(asked)}, unanswered {len(asked - answered)}")
    return "\n".join(out)


def catalog(schema=None):
    """The message catalog as Markdown, generated from the schema."""
    schema = schema or load_schema()
    lanes = {"delivery": "Delivery", "review": "Review and merge", "design": "Design",
             "process": "Team process", "free": "Free text"}
    lines = []
    for lane, title in lanes.items():
        rows = [(n, d) for n, d in schema["$defs"].items() if d["x-route"]["lane"] == lane]
        if not rows:
            continue
        lines += [f"**{title}**", "", "| Type | From | To | Body fields (all required; ? means it may be null) | Also needs |",
                  "|---|---|---|---|---|"]
        for name, d in rows:
            fields = []
            for key, sub in d.get("properties", {}).items():
                types = sub.get("type")
                optional = isinstance(types, list) and "null" in types or (None in sub.get("enum", []))
                fields.append(f"`{key}`" + ("?" if optional else ""))
            needs = [w for w, flag in (("item", d.get("x-item") == "required"), ("re", d.get("x-re") == "required")) if flag]
            if d.get("x-priority"):
                needs.append(f"priority {d['x-priority']}")
            if d.get("x-answered-by"):
                needs.append("open until " + " or ".join(f"`{t}`" for t in d["x-answered-by"]))
            route = d["x-route"]
            lines.append(f"| `{name}` | {', '.join(route['from'])} | {', '.join(route['to'])} | "
                         f"{', '.join(fields) or '(none)'} | {', '.join(needs) or '-'} |")
        lines.append("")
    for pair in schema.get("x-free-pairs", []):
        lines.append(f"Free text is also allowed between {' and '.join(pair['between'])}, both ways, "
                     f"copying {pair['copy']}: {pair['why']}.")
    tokens = schema.get("x-route-tokens", {})
    lines.append("Route tokens: " + "; ".join(f"`{k}` {v}" for k, v in tokens.items()) + ". A plain name is that persona.")
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------

def owed_reloads(title=None):
    """`reload` messages with no later `reloaded` from that member for that skill."""
    sent, done = [], {}
    for entry in read_log():
        msg = entry.get("msg") or {}
        if msg.get("type") == "reload" and entry.get("direction") == "sent":
            sent.append(msg)
        elif msg.get("type") == "reloaded":
            key = (base(msg.get("from", "")), (msg.get("body") or {}).get("skill"))
            done[key] = max(done.get(key, ""), msg.get("sent", ""))
    owed = {}
    for msg in sent:
        who, skill = base(msg.get("to", "")), msg["body"].get("skill")
        if title and who != base(title):
            continue
        if done.get((who, skill), "") >= msg.get("sent", ""):
            continue
        owed[(who, skill)] = msg                 # the latest reload of each skill is the one owed
    return [f"{m['to']}\t{m['body']['skill']}\t{m['body']['rev']}\t{m['body'].get('apply', 'now')}\t{m['id']}"
            for m in owed.values()]


def closes(reply, request, answered_by):
    """Does this reply close that request? A reply that names the request in `re`
    closes it whoever it's sent to, if it's a closing type or a `note` (a
    settlement by hand). A reply that names nothing must be a closing type, sent
    to the request's sender, about the same item and after it. A plan approval
    closes a `plan_ready` only when it reaches the Builder that sent the plan."""
    to_requester = base(reply.get("to")) == base(request.get("from"))
    if misrouted_approval(reply, request) and not to_requester:
        return False
    if reply.get("re"):
        return reply["re"] == request["id"] and (reply["type"] in answered_by or reply["type"] == "note")
    return (reply["type"] in answered_by and to_requester and bool(request.get("item"))
            and reply.get("item") == request["item"] and reply.get("sent", "") >= request.get("sent", ""))


def misrouted_approval(reply, request):
    """A plan approval relayed after this plan_ready, to someone other than the Builder that sent it."""
    return (request.get("type") == "plan_ready" and reply.get("type") == "relay"
            and (reply.get("body") or {}).get("applies_to") == "plan_approval"
            and (reply.get("re") == request["id"] or (request.get("item") and reply.get("item") == request["item"]))
            and reply.get("sent", "") >= request.get("sent", "")
            and base(reply.get("to")) != base(request.get("from")))


def done_items(msgs):
    """{item: when it was last marked done or shipped}; a request about it from before then is settled."""
    done = {}
    for m in msgs:
        if m.get("item") and (m.get("type") == "shipped"
                              or (m.get("type") == "state" and (m.get("body") or {}).get("state") == "done")):
            done[m["item"]] = max(done.get(m["item"], ""), m.get("sent", ""))
    return done


def open_requests(schema=None, at=None):
    """Every request in the log with no closing reply: (request, acknowledged)."""
    schema = schema or load_schema()
    by_type = {n: d["x-answered-by"] for n, d in schema["$defs"].items() if d.get("x-answered-by")}
    msgs = {}
    for entry in read_log():                       # a message is logged by its sender and its receiver: once each
        msg = entry.get("msg") or {}
        if msg.get("id"):
            msgs.setdefault(msg["id"], msg)
    replies = [m for m in msgs.values() if m.get("re") or m.get("item")]
    done = done_items(msgs.values())
    out = []
    for req in sorted(msgs.values(), key=lambda m: m.get("sent", "")):
        answered_by = by_type.get(req.get("type"))
        if not answered_by or any(closes(r, req, answered_by) for r in replies if r is not req):
            continue
        if req.get("item") and done.get(req["item"], "") > req.get("sent", ""):
            continue                                       # the item is done or shipped: nothing is waited on
        acked = any(r["type"] == "received" and r.get("re") == req["id"] for r in replies)
        out.append((req, acked))
    return out


def minutes_since(sent, at=None):
    try:
        return ((at or dt.datetime.now()) - dt.datetime.fromisoformat(sent)).total_seconds() / 60
    except (TypeError, ValueError):
        return 0


def waiting_for_go_ahead(team, log):
    """Members whose last word is their join, with no go-ahead relayed since: (member, join sent)."""
    out = []
    lead = lead_member(team)
    for m in active(team):
        if m is lead:
            continue
        mine = [x for x in log if base(x.get("from")) == base(m["title"])]
        joins = [x for x in mine if x.get("type") == "join"]
        if not joins:
            continue
        joined = max(joins, key=lambda x: x.get("sent", ""))
        said_since = any(x.get("sent", "") > joined.get("sent", "") for x in mine)
        go_ahead = any(x.get("type") == "relay" and (x.get("body") or {}).get("applies_to") == "go_ahead"
                       and base(x.get("to")) == base(m["title"]) and x.get("sent", "") >= joined.get("sent", "")
                       for x in log)
        if not said_since and not go_ahead:
            out.append((m, joined.get("sent")))
    return out


def stalled(team, agent_limit=15, user_limit=30, at=None, state=None):
    """What has waited too long: nudges for the lead to send, and the line for the user."""
    state = state if state is not None else {"nudged": {}, "reported": []}
    log = []
    for entry in read_log():
        msg = entry.get("msg") or {}
        if msg.get("id") and all(msg["id"] != x["id"] for x in log):
            log.append(msg)
    lead = lead_member(team)
    lead_title = base(lead["title"]) if lead else "Lead Agent"
    running = {base(m["title"]) for m in active(team)}
    nudges, for_user = [], []
    for req, _ in open_requests(at=at):
        waited = minutes_since(req.get("sent"), at)
        to, label = base(req.get("to")), f"{req['type']} {req.get('item') or ''}".strip()
        wrong = next((r for r in log if misrouted_approval(r, req)), None)
        if wrong:                                             # the approval went to the wrong member
            for_user.append((f"the plan approval for {req.get('item')} was relayed to {base(wrong.get('to'))}, "
                             f"not {base(req.get('from'))}", minutes_since(wrong.get("sent"), at), "misrouted:" + req["id"]))
            continue
        if to == lead_title:                                  # the lead brings it to the user
            if waited >= user_limit:
                for_user.append((f"{label} from {base(req.get('from'))}", waited, req["id"]))
            continue
        if waited < agent_limit:
            continue
        if to not in running:
            for_user.append((f"{label} for {to}, which isn't running", waited, req["id"]))
        elif req["id"] not in state["nudged"]:
            nudges.append({"id": req["id"], "to": to, "from": base(req.get("from")), "type": req["type"],
                           "item": req.get("item"), "minutes": int(waited)})
            state["nudged"][req["id"]] = (at or dt.datetime.now()).isoformat(timespec="seconds")
        elif minutes_since(state["nudged"][req["id"]], at) >= agent_limit:
            for_user.append((f"{label} for {to}, no answer after a nudge", waited, req["id"]))
    for m, joined in waiting_for_go_ahead(team, log):
        waited = minutes_since(joined, at)
        if waited >= user_limit:
            for_user.append((f"{base(m['title'])}'s go-ahead", waited, "go-ahead:" + m["session"]))
    keys = sorted(k for _, _, k in for_user)
    user_line = None
    if for_user and keys != state["reported"]:
        user_line = "⚠️ Waiting on you: " + ", ".join(f"{what} ({int(w)} min)" for what, w, _ in
                                                     sorted(for_user, key=lambda x: -x[1]))
    state["reported"] = keys
    return {"nudges": nudges, "user_line": user_line, "waiting_on_user": [w for w, _, _ in for_user]}, state


def watch_path():
    return os.path.join(main_checkout(), ".agent-team", "team", "watch.json")


def watch_line(sweep_minutes=20, at=None):
    """A ⚠️ line when the watch's loop seems dead: no sweep in two sweep intervals. Empty when it's live."""
    try:
        with open(watch_path(), encoding="utf-8") as f:
            swept = json.load(f).get("swept")
    except (OSError, ValueError):
        swept = None
    if swept and minutes_since(swept, at) < 2 * sweep_minutes:
        return ""
    since = f"since {swept[11:16]} ({int(minutes_since(swept, at))} min)" if swept else "yet in this team"
    return (f"⚠️ The watch hasn't run {since}. Its loop dies with the session that ran it: "
            "give the user the /loop line again (lead duties, \"The watch\").")


def age(sent, at=None):
    try:
        delta = (at or dt.datetime.now()) - dt.datetime.fromisoformat(sent)
    except (TypeError, ValueError):
        return "?"
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes}m" if minutes < 120 else f"{minutes // 60}h" if minutes < 48 * 60 else f"{minutes // 1440}d"


def ledger(title, pending=None):
    """{asked_of_me, waiting_on_others} for one member, from open_requests()."""
    pending = open_requests() if pending is None else pending
    me = base(title)
    row = lambda m, ack, other: {"id": m["id"], "type": m["type"], "item": m.get("item"), "with": base(m.get(other)),
                                 "sent": m.get("sent"), "age": age(m.get("sent")), "acknowledged": ack}
    return {"member": title,
            "asked_of_me": [row(m, a, "from") for m, a in pending if base(m.get("to")) == me],
            "waiting_on_others": [row(m, a, "to") for m, a in pending if base(m.get("from")) == me]}


def ledger_text(entry):
    lines = [entry["member"]]
    for key, label, verb in (("asked_of_me", "Asked of me, not yet answered", "from"),
                             ("waiting_on_others", "Waiting on others", "to")):
        rows = entry[key]
        lines.append(f"  {label}: {len(rows) or 'none'}")
        for r in rows:
            ack = "" if key == "asked_of_me" else ("  (received)" if r["acknowledged"] else "  (not acknowledged)")
            lines.append(f"    {r['id']}  {r['type']}  {r['item'] or '-'}  {verb} {r['with']}  {r['age']}{ack}")
    return "\n".join(lines)


def main(argv):
    if not argv:
        sys.stderr.write(__doc__)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "remind":
        return remind(sys.stdin)
    if cmd == "catalog":
        sys.stdout.write(catalog())
        return 0
    if cmd == "stalled":
        opts, flags, args = {}, set(), list(rest)
        while args:
            arg = args.pop(0)
            if arg in ("--agent", "--user") and args and args[0].isdigit():
                opts[arg] = int(args.pop(0))
            elif arg == "--json":
                flags.add(arg)
            else:
                sys.stderr.write(__doc__)
                return 2
        path = watch_path()
        try:
            with open(path, encoding="utf-8") as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {"nudged": {}, "reported": []}
        result, state = stalled(load_team() or {}, opts.get("--agent", 15), opts.get("--user", 30), state=state)
        state["swept"] = now()                             # so `msg.py watch` can tell a live loop from a dead one
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
        if "--json" in flags:
            print(json.dumps(result, indent=2))
            return 0
        for n in result["nudges"]:
            print(f"Nudge {n['to']}: send it a standup_request about {n['id']} ({n['type']}"
                  f"{', ' + n['item'] if n['item'] else ''}) from {n['from']}, open {n['minutes']} min.")
        if result["user_line"]:
            print(result["user_line"])
        return 0
    if cmd == "watch":
        sweep = int(rest[1]) if len(rest) == 2 and rest[0] == "--sweep" and rest[1].isdigit() else 20
        line = watch_line(sweep)
        if line:
            print(line)
        return 0
    if cmd == "open":
        team, flags, opts, args = load_team() or {}, set(), {}, list(rest)
        while args:
            arg = args.pop(0)
            if arg in ("--title", "--session") and args:
                opts[arg] = args.pop(0)
            else:
                flags.add(arg)
        pending = open_requests()
        if "--team" in flags:
            titles = [m["title"] for m in active(team)]
        else:
            title = opts.get("--title")
            if not title:
                member = next((member_by_session(team, s) for s in my_session_ids(opts.get("--session"))
                               if member_by_session(team, s)), None)
                if not member:
                    sys.stderr.write("msg.py open: this session isn't a member; pass --title or --team\n")
                    return 2
                title = member["title"]
            titles = [title]
        entries = [ledger(t, pending) for t in titles]
        if "--json" in flags:
            print(json.dumps(entries if "--team" in flags else entries[0], indent=2))
        else:
            print("\n\n".join(ledger_text(e) for e in entries))
        return 0
    if cmd == "owed-reloads":
        for line in owed_reloads(rest[0] if rest else None):
            print(line)
        return 0
    if cmd == "stats":
        print(stats(*(rest + [None, None])[:2]))
        return 0
    opts, refs, pairs = {}, [], []
    while rest:
        arg = rest.pop(0)
        if arg == "--ref" and rest:
            refs.append(rest.pop(0))
        elif arg.startswith("--") and rest:
            opts[arg[2:]] = rest.pop(0)
        else:
            pairs.append(arg)
    if cmd == "check":
        text = opts["text"] if "text" in opts else (" ".join(pairs) if pairs else sys.stdin.read())
        code, reason, msg = check(text, opts.get("from-session"))
        if code == OK:
            append_log("received", msg)
        print(f"msg.py check: {reason}" + (f" ({msg['type']} {msg['id']})" if msg and code == OK else ""))
        return code
    if cmd == "new" and pairs:
        mtype, fields = pairs[0], pairs[1:]
        body = {}
        for pair in fields:
            if "=" not in pair:
                raise SystemExit(f"msg.py: expected key=value, got {pair!r}")
            key, raw = pair.split("=", 1)
            if key.endswith("@"):                       # key@=PATH: the value is the file's text
                with open(raw, encoding="utf-8") as f:
                    body[key[:-1]] = f.read().rstrip("\n")
            else:
                body[key] = body_value(mtype, key, raw)
        if "comment-file" in opts:
            with open(opts["comment-file"], encoding="utf-8") as f:
                opts["comment"] = f.read().rstrip("\n")
        session = opts.get("session", "")
        msg, summary = build(mtype, opts.get("to", ""), body, session, opts.get("item"), opts.get("re"),
                             opts.get("priority"), refs or None, opts.get("comment"), opts.get("from"))
        append_log("sent", msg)
        print(render_message(msg, summary))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
