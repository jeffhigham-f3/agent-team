# agent-team

This repo is the `/agent-team` framework: a Claude Code skill that installs a team of agents into any git project. `README.md` is the overview, `docs/reference.md` has the details and the layout, and `CHANGELOG.md` says what changed. These are the rules for changing it.

## Changes
- **Every change is a pull request** from a branch named by its Conventional Commits type (`feat/`, `fix/`, `docs/`, `test/`, `refactor/`, `chore/`). One concern per PR. Never push to `main`.
- **The description says** what changed and why, what a team will notice after its next `/agent-team update` (or "nothing visible"), and the test run.
- **Commits** follow Conventional Commits, with a message that makes sense without the diff.

## Tests
- Run `python3 -m unittest tests.test_render`. Every PR is green. Never hide a failure behind a pipe or a filter.
- **Every behaviour change carries a test:** script behaviour through a subprocess, rendered text through the renderer. When a template states a rule that agents must follow, test that the rendered skill says it.
- **Tests never touch the real machine.** Simulated agents run with `AGENT_ENV`, which strips the real session ids and points `AGENT_TEAM_HOME` at a temporary folder. Tests create their own repos with `new_repo()`.
- **Private names stay out.** To check that your own names (clients, people, projects) never reach this repo, list them one per line in a file outside it, and run the tests with `PRIVATE_NAMES_FILE=<that file>`. Never commit the list. Fix the text, never the list.

## Versions
- One version, in `skill/agent-team/VERSION`. A PR that changes anything under `skill/` bumps it once: **patch** for a fix, **minor** for a new feature, skill, tool, message type or answers key, **major** when teams must redo setup or a message's `v` changes.
- The changelog's newest heading matches `VERSION`; a test checks it.

## Conventions
- **The standard library only,** Python 3.9 or later.
- **One home per rule.** Each rule a team follows is written in exactly one template; others point to it. A new template or tool is listed in `templates/manifest.json`.
- **The message schema is the single source of truth** for messages. Adding a type or an optional field keeps `v: 1`; making a field required, or removing one, is `v: 2`. Every type needs an `x-example` that validates.
- **Generic by construction.** Every value comes from the install's answers, through `{{key}}` and `{{#if}}`. A new answers key needs a row in `reference/interview.md` and an entry in `reference/answers.example.json`; a test checks both.
- **Personal, not project.** Everything the installer writes into a project lives under its `.agent-team/` folder, plus the `.claude/skills/a-team*` links, the `CLAUDE.local.md` sections and the `settings.local.json` hook that Claude Code needs in place, all git-excluded. Nothing may show up in the target's `git status`.
- **Writing style:** plain English and short sentences; "the user" for the person, and they/them for anyone whose pronouns aren't stated; no personal names.
- **Never print or copy a token.**
