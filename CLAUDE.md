# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

This repo is the `/agent-team` framework: a Claude Code skill that installs a team of agents into any git project. `README.md` is the overview, and `CHANGELOG.md` says what changed. These are the rules for changing it.

## Commands
There's nothing to build or install, and no linter or CI: the local test run is the only gate.

```bash
python3 -m unittest tests.test_render                                             # every test
python3 -m unittest tests.test_render.BoardTool                                   # one class
python3 -m unittest tests.test_render.TemplateEngine.test_vars_and_blocks         # one test
python3 docs/images/build.py                                                      # redraw the README's images
python3 demo/build.py                                                             # refresh the demo's installed files

# See what an install would write, without writing it (--target is any git repo's root)
python3 skill/agent-team/render.py --answers skill/agent-team/reference/answers.example.json --target <repo> --dry-run --show-sections
```

## Architecture
**An install is a render.** `install.sh` symlinks `skill/agent-team/` into a project, so a `git pull` here reaches every project. There, `/agent-team` runs `SKILL.md`, which interviews the user and saves `answers.json`; `render.py` does the writing:
1. `derive()` turns the nested answers into a flat context (`git.remote`, `agents.design`), adding defaults and derived keys. An unknown key in a template is an error, never a blank.
2. `build_plan()` walks `templates/manifest.json` and decides every action before touching the disk. A dry run prints that plan.
3. `apply()` carries it out, and records a hash of everything written in the project's `.agent-team/state.json`.

**The hashes protect hand edits.** On an update, a file or `CLAUDE.local.md` section that still matches its hash is replaced; an edited one is left alone, with the new version beside it as `.agent-team-new`.

**The manifest decides what goes where.** Each entry's `when` names a context key.
- `files` are rendered from `.tmpl`; `mode: once` means created and then never touched.
- `copy` holds the tools, copied without rendering, so they can't contain `{{key}}`. A tool gets its settings from a rendered `.json` beside it, such as `board.json`.
- `generated` is the message schema, cut down to the types this team uses.
- `claude_local` lists the `CLAUDE.local.md` sections.

**Two agents learn the project instead of assuming a tool.** With release work on, the DevOps Agent fills in `.agent-team/release/playbook.md`; with `board.kind: other`, the Product Manager fills in `.agent-team/team/board-playbook.md`. Both are rendered once as skeletons (`mode: once`), filled in with the user, and used only once the user approves them. Add support for a new tool there, not as tool-specific rules.

**At run time, agents share files.** Each agent is a separate Claude Code session, and Claude Code carries the messages between them. All state is in the project's `.agent-team/`, and each file has one writer: `team.py` writes the member record, `msg.py` the message log, `inbox.py` the user's decisions. The tools find that folder through git's common directory, so they work from any worktree.

**`messages.schema.json` drives three things:** what `msg.py` accepts, who may send what to whom (`x-route`), and the message catalog rendered into the team skill. The presentation's message map is a hand-kept copy.

**The docs are tested against the code.** Changing agents, shared skills, message types, tools or answer areas usually means updating `README.md`, `presentation/index.html` and `presentation/message-map.html`. The README's images are drawn from the robots in `presentation/index.html`.

**The demo is a real install, kept current.** `demo/packing-list/` is a small app with the team's files installed and committed. After any change to what the installer writes, run `python3 demo/build.py` and commit the result; a test fails until you do. Never edit those files by hand, and never start a team agent or follow the demo's `CLAUDE.local.md` while working in this repo.

## Changes
- **Every change is a pull request** from a branch named by its Conventional Commits type (`feat/`, `fix/`, `docs/`, `test/`, `refactor/`, `chore/`). One concern per PR. Never push to `main`.
- **The description says** what changed and why, what a team will notice after its next `/agent-team update` (or "nothing visible"), and the test run.
- **Commits** follow Conventional Commits, with a message that makes sense without the diff.

## Tests
- Every PR is green. Never hide a failure behind a pipe or a filter.
- **Every behaviour change carries a test:** script behaviour through a subprocess, rendered text through the renderer. When a template states a rule that agents must follow, test that the rendered skill says it.
- **Tests never touch the real machine.** Simulated agents run with `AGENT_ENV`, which strips the real session ids and points `AGENT_TEAM_HOME` at a temporary folder. Tests create their own repos with `new_repo()`.
- **Private names stay out.** To check that your own names (clients, people, projects) never reach this repo, list them one per line in a file outside it, and run the tests with `PRIVATE_NAMES_FILE=<that file>`. Never commit the list. Fix the text, never the list.

## Versions
- One version, in `skill/agent-team/VERSION`. A PR that changes anything under `skill/` bumps it once: **patch** for a fix, **minor** for a new feature, skill, tool, message type or answers key, **major** when teams must redo setup or a message's `v` changes.
- The changelog's newest heading matches `VERSION`; a test checks it.

## Conventions
- **The standard library only,** Python 3.9 or later. The demo's app, `demo/packing-list`, is the exception: it uses npm packages. After changing the app, run its lint, format check, tests and build.
- **One home per rule.** Each rule a team follows is written in exactly one template; others point to it. A new template or tool is listed in `templates/manifest.json`.
- **The message schema is the single source of truth** for messages. Adding a type or an optional field keeps `v: 1`; making a field required, or removing one, is `v: 2`. Every type needs an `x-example` that validates.
- **Generic by construction.** Every value comes from the install's answers, through `{{key}}` and `{{#if}}`. A new answers key needs a row in `reference/interview.md` and an entry in `reference/answers.example.json`; a test checks both.
- **Personal, not project.** Everything the installer writes into a project lives under its `.agent-team/` folder, plus the `.claude/skills/a-team*` links, the `CLAUDE.local.md` sections and the `settings.local.json` hook that Claude Code needs in place, all git-excluded. Nothing may show up in the target's `git status`.
- **Writing style:** plain English and short sentences; "the user" for the person, and they/them for anyone whose pronouns aren't stated; no personal names.
- **Never print or copy a token.**
