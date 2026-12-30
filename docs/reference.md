# Reference

The details behind the [README](../README.md): each agent's duties, the shared skills, what the installer does, and where everything lives. For diagrams of the messages and the workflow, open `presentation/index.html` in a browser.

- [The agents in detail](#the-agents-in-detail)
- [Shared skills](#shared-skills)
- [What the installer does](#what-the-installer-does)
- [Layout in a project](#layout-in-a-project)
- [Layout of this repo](#layout-of-this-repo)
- [Working on this repo](#working-on-this-repo)

## The agents in detail

| Persona | Started with | Role |
|---|---|---|
| Lead Agent | `/a-team-lead-agent` | Top coordinator. Runs standups, is your single inbox, relays your answers, keeps the roster and runs retrospectives. |
| Product Manager Agent | `/a-team-product-manager-agent` | Writes user stories, epics, bug reports and tasks in a fixed Agile format, keeps the personas list and the board (Backlog, To Do, In Progress, In Review, Blocked, Done): by default as mock GitHub issues in the repo, managed with `board.py`, with no GitHub dependency; or, by the install's choice (`board.kind`), in a Jira project (`jira.py`), in the repo's GitHub Issues (`gh`), or in another tool such as Trello, through a board playbook it writes with you. It's the delivery hub: it hands one To Do item at a time to a Builder, triages blocks, and checks acceptance criteria. Proposes; never decides product. |
| Design Agent | `/a-team-design-agent` | Product designer and design coordinator. Turns requests into briefs and first-draft designs in Claude Design, runs design review and design QA, and records approved designs. Proposes; the design decider decides. Its Claude Design how-to is the `design-claude` tool skill. When Claude Design owns the design values, it keeps a pinned, read-only copy in the repo, re-pulled after a quiet spell and fingerprinted in `PULL.json`. |
| DevOps Agent | `/a-team-devops-agent` | The only agent that merges. Checks each PR against the merge handoff, watches CI and holds, and batches cleanup. With `release.enabled`, it also releases and deploys on your ask. It first learns how the project ships and writes a release playbook with you; then it proposes each release, prepares the version-and-changelog PR, tags the merged commit, and runs the playbook's publish and deploy steps. Every tag and every step that reaches users waits for your yes. |
| Builder Agent | `/a-team-builder-agent` | Builds one item in its own worktree, plans before building, and opens the PR. You start one per item. |
| Code Review Agent | `/a-team-code-review-agent` | Reviews every Builder's code PR before it merges: the diff against the approved plan and the rule files, gates re-run, `/code-review`, tests, and an audit of the app-check screenshots. Records its verdict at one commit SHA in a review file, which the DevOps Agent checks. Never fixes code. |

The interview asks which agents to install; the default is all six. The Lead Agent is required; the Product Manager and a Builder complete the core team, and the rest are optional.

## Shared skills

Every command the team installs starts with `a-team-`, so none of them can clash with another skill on your machine or in the project. The shared skills:
- `/a-team`: membership and messaging.
  - **One team per repo,** with any number of teams on one machine. A team has an id, an optional alias ("Web Team") and a member list in `.agent-team/team/team.json`, written only by `team.py`. `~/.agent-team/teams.json` lists every team on the machine.
  - **Joining:** a session is on the team only after its persona command joins it; every other session, including another repo's team, is outside. Titles carry the repo name (`<repo> · Lead Agent`).
  - **One of each persona,** except builders (`Builder Agent N`). A second copy is refused; a takeover, or freeing a stale seat, happens only on your yes in the acting session. `team.py restart` frees the stale seats after the team's sessions have closed, in two runs a standup round apart, so a session that resumes under a new ref keeps its seat.
  - **Lead duties** belong to the Lead Agent, which is required: it orchestrates the team, and no other agent starts without it. The core team is the Lead, the PM and a Builder; the others are optional.
  - **Typed messages:** agents exchange JSON messages checked against one schema (`messages.schema.json`) with `msg.py`, which enforces who may send what to whom. Free text still flows along those routes.
- `/a-team-standup`: the start gate and reporting protocol. A new or re-run agent does no work until you say go. Delivery status flows to the PM, and the lead gives you one Status update with numbered decisions.
- `/a-team-retrospective`: Keep, Change and Friction from every agent. You decide which proposals to apply.
- `/a-team-team-introduction`: the lead asks every agent for its introduction card and shows them all in its own session, so you meet the whole team in one place.
- `/a-team-team-shutdown`: closes the team, or one agent, without losing anything in flight. The lead pauses the team; each agent parks its work, writes a shift handoff and leaves; the next start reads those handoffs.
- `/a-team-agent-introduction`: each persona introduces itself when it joins, with a card (a framed ASCII robot with its name, repo, team id, job and status) and two or three sentences on what it does. The card is plain ASCII, at most 60 columns, with basic ANSI colour only in a real terminal (never with `NO_COLOR`).

In the desktop app, each team's sessions sit in their own sidebar group.

## What the installer does

`install.sh` symlinks `skill/agent-team` into the project's `.claude/skills/agent-team` and adds that path to the project's `.git/info/exclude`. Because it's a symlink, a `git pull` here updates every project that has it.

Then open a Claude Code session in the project's main checkout and run `/agent-team`. It works in six steps:
1. Preflight: read-only detection of the git remote, default branch, `gh` account, stack, gate commands and planning docs.
2. Interview, in one batch, with the detected values as defaults.
3. A dry run that shows every file it would write. Nothing is written until you approve.
4. Write and verify: `git status` stays clean, and the hook is registered.
5. Hand off: start with `/a-team-lead-agent`.
6. Re-run later with `/agent-team update` to apply newer templates. `team.py version` shows the version the project runs, the latest one, and the changes in between (`CHANGELOG.md` lists every version). A file you or the Lead edited is never overwritten: the new version is written beside it as `<file>.agent-team-new` for you to merge. In `CLAUDE.local.md`, only the text between `agent-team` markers changes.

## Layout in a project

Everything the installer writes lives in one folder, hidden from git by one exclude line. Claude Code finds each skill through a symlink in `.claude/skills/` (macOS and Linux).

```
<project>/
  .agent-team/                      every file the framework keeps; one .git/info/exclude line
    answers.json, state.json        the interview's answers, and what each install wrote
    skills/a-team-<name>/           the rendered skills and their tools (team.py, msg.py, board.py, ...)
    team/                           team.json, messages.jsonl, inbox.md, ROSTER.md, handoffs/, reviews/, evidence/, retros/
    design/                         design briefs
    backup/<time>/                  copies taken before a retrofit
  .claude/skills/a-team-<name> ->   one symlink per skill into .agent-team/skills/
  .claude/skills/agent-team ->      the installer, linked to this repo by install.sh
  .claude/settings.local.json       the message-check hook, merged in
  CLAUDE.local.md                   the team's rules, between agent-team markers
```

The project's own files are never touched: the dry run refuses to write over anything git tracks, and reports a rule in `CLAUDE.md` that a framework section also covers.

Every approval the installer asks for is typed in the installing session; a yes relayed from another session doesn't count.

Installing into a project that already has its own agent setup is a **retrofit**: nothing of it is overwritten, the installer backs it up first, and it lists every rule both setups cover (duplicate headings) so each rule gets one home before anything is written.

## Layout of this repo

```
install.sh                     symlink the skill into a target project
skill/agent-team/
  SKILL.md                     the installer
  VERSION                      the framework's version (MAJOR.MINOR.PATCH)
  reference/conventions.md     the common conventions used as defaults
  reference/interview.md       every question, its default, how it's detected
  render.py                    deterministic renderer: answers + templates -> files
  templates/                   one template per output file
tests/                         renderer and tool tests (python3 -m unittest tests.test_render)
docs/reference.md              this page
docs/images/                   the README's images, drawn by build.py from the presentation's artwork
presentation/                  a skimmable overview for demos: index.html (Introduction, Overview and Technical tabs)
                               and message-map.html (every message type, filterable by persona)
CHANGELOG.md                   each version's changes, and what they mean for a team running the framework
LICENSE                        MIT
```

The templates also carry the team's tools, copied into each project's skills: `team.py` (membership), `msg.py` with `messages.schema.json` (typed messages), `inbox.py` (the lead's decision inbox), `board.py` (the board) or `jira.py` (a Jira board), `ds_tool.py` (design-system fingerprints and contrast), and `intro.py` (introduction cards).

## Working on this repo

`CLAUDE.md` holds the rules. Every change runs `python3 -m unittest tests.test_render`.
