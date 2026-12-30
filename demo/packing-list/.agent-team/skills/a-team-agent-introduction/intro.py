#!/usr/bin/env python3
"""Print a persona's introduction card: a framed ASCII robot, its name, the
repo and team id, its job in one line, and its status.

  intro.py card [--session ID] [--status TEXT] [--color auto|always|never]
      This session's card, from the team record (team.py's session ids, or
      --session). Exits 3 if this session isn't an active member: join first.
      --status replaces the default "waiting for your go-ahead".
  intro.py preview [PERSONA|all] [--project NAME] [--color auto|always|never]
      Cards for any persona, without a team, to see what they look like.
      PERSONA is lead, product_manager, design, devops, reviewer or builder. The default is all.

The card is plain ASCII, at most 60 columns wide, so it reads the same in any
terminal, font or chat. Colour is an extra: the basic 16 ANSI colours, added
only when --color always, or when --color auto (the default) and stdout is a
terminal, NO_COLOR is unset and TERM isn't "dumb". Output captured by a tool,
or shown in a chat, therefore stays plain.

Standard library only; Python 3.9+.
"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

# Art: six lines, at most 13 columns. {…} marks the eyes, drawn brighter.
ART = {
    "lead": [
        "      o      ",
        "    __|__    ",
        "   | {o o} |   ",
        "   |  -  |   ",
        "   |_____|   ",
        "    /| |\\    ",
    ],
    "product_manager": [
        "   o     o   ",
        "    \\   /    ",
        "   .-'-'-.   ",
        "  ( {^   ^} )  ",
        "  |   -   |  ",
        "  '-------'  ",
    ],
    "builder": [
        "             ",
        "  .---------.",
        "  | {[]   []} |",
        "  |    -    |",
        "  '---------'",
        "    /|   |\\  ",
    ],
    "reviewer": [
        "     \\_/     ",
        "      |      ",
        "    .---.    ",
        "    | {O} |    ",
        "    | - |    ",
        "    '---'    ",
    ],
    "devops": [
        "      o      ",
        "     _|__    ",
        "    /    \\   ",
        "   / {====} \\  ",
        "   \\  --  /  ",
        "    \\____/   ",
    ],
    "design": [
        "     \\_/     ",
        "      |      ",
        "   .-'''-.   ",
        "  ( {o   o} )  ",
        "  |   -   |  ",
        "  '-------'  ",
    ],
}

NAME = {
    "lead": "LEAD AGENT", "product_manager": "PRODUCT MANAGER AGENT", "design": "DESIGN AGENT",
    "devops": "DEVOPS AGENT", "reviewer": "CODE REVIEW AGENT", "builder": "BUILDER AGENT",
}

JOB = {
    "lead": "Runs the team. Your one inbox.",
    "product_manager": "Writes the stories and runs the board.",
    "builder": "Plans and builds one item. Opens the PR.",
    "reviewer": "Reviews every PR against its plan.",
    "devops": "Merges PRs, and ships releases on your ask.",
    "design": "Briefs, first drafts and design QA.",
}

# Basic 16-colour SGR codes only: every colour terminal has these.
COLOR = {"lead": "34", "product_manager": "33", "builder": "32", "reviewer": "35",
         "devops": "36", "design": "31"}
EYES, BOLD, DIM, WAIT, GO, RESET = "96", "1", "2", "33", "32", "0"

WIDTH = 60           # the whole card, frame included
TEXT_COL = 17        # where the text column starts inside the frame
DEFAULT_STATUS = "waiting for your go-ahead"


def use_color(mode, stream=sys.stdout):
    if mode == "always":
        return True
    if mode == "never":
        return False
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return hasattr(stream, "isatty") and stream.isatty()


def ascii_only(text):
    return text.replace("·", "/").encode("ascii", "replace").decode("ascii")


def fit(text, width):
    text = ascii_only(text)
    return text if len(text) <= width else text[: width - 3] + "..."


def card(persona, title, place, status=DEFAULT_STATUS, color=False):
    """The card's lines. `title` is the persona title without the repo, e.g.
    "Builder Agent 2"; `place` is the repo and team, e.g. "my-app / team-…"."""
    def paint(code, text):
        return f"\033[{code}m{text}\033[{RESET}m" if color and text.strip() else text

    inner = WIDTH - 4                                  # "| " + content + " |"
    text_w = inner - TEXT_COL + 2
    name = fit(title.upper(), text_w)
    lines_text = ["", name, fit(place, text_w), "-" * min(34, text_w), fit(JOB[persona], text_w),
                  fit("Status: " + status, text_w)]
    rows = []
    for art, text in zip(ART[persona], lines_text):
        a, plain = "", ""
        rest = art
        while rest:                                    # split the eyes out of the art line
            if "{" in rest:
                before, _, after = rest.partition("{")
                eyes, _, rest = after.partition("}")
                a += paint(COLOR[persona], before) + paint(EYES, eyes)
                plain += before + eyes
            else:
                a += paint(COLOR[persona], rest)
                plain += rest
                rest = ""
        pad = " " * (TEXT_COL - 2 - len(plain))
        if text is name:
            t = paint(BOLD + ";" + COLOR[persona], text)
        elif text.startswith("Status: "):
            t = paint(WAIT if status == DEFAULT_STATUS else GO, text)
        elif set(text) == {"-"}:
            t = paint(DIM, text)
        else:
            t = text
        tail = " " * (inner - (len(plain) + len(pad) + len(text)))
        rows.append(paint(DIM, "| ") + a + pad + t + tail + paint(DIM, " |"))
    edge = paint(DIM, "+" + "-" * (WIDTH - 2) + "+")
    return [edge] + rows + [edge]


def load_team_tool():
    path = os.path.join(HERE, "..", "a-team", "team.py")
    spec = importlib.util.spec_from_file_location("team_tool", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def option(args, flag, default=None):
    if flag in args:
        i = args.index(flag)
        if i + 1 < len(args):
            value = args[i + 1]
            del args[i:i + 2]
            return value
    return default


def main(argv):
    args = list(argv)
    if not args or args[0] not in ("card", "preview"):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    cmd = args.pop(0)
    mode = option(args, "--color", "auto")
    if mode not in ("auto", "always", "never"):
        print("--color is auto, always or never", file=sys.stderr)
        return 2
    color = use_color(mode)

    if cmd == "preview":
        project = option(args, "--project", "my-app")
        which = args[0] if args else "all"
        personas = list(ART) if which == "all" else [which]
        if any(p not in ART for p in personas):
            print("persona is one of: " + ", ".join(ART) + ", or all", file=sys.stderr)
            return 2
        for p in personas:
            title = NAME[p] + (" 1" if p == "builder" else "")
            print("\n".join(card(p, title, f"{project} / preview", color=color)))
            print()
        return 0

    team_tool = load_team_tool()
    session = option(args, "--session")
    status = option(args, "--status", DEFAULT_STATUS)
    checkout = team_tool.main_checkout()
    team = team_tool.load(team_tool.record_path(checkout))
    ids = team_tool.session_ids([session] if session else [])
    member = None
    if team:
        member = next((team_tool.find_active(team, i) for i in ids if team_tool.find_active(team, i)), None)
    if not member:
        print("This session isn't an active member of the team. Join first (team skill, \"Joining\"),"
              " or use `intro.py preview` to see the cards.", file=sys.stderr)
        return 3
    persona = member["persona"]
    title = team_tool.base_title(member["title"])
    project = team.get("project") or os.path.basename(checkout)
    print("\n".join(card(persona, title, f"{project} / {team['team_id']}", status, color)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
