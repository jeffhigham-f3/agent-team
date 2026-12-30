# Interview

`/agent-team` asks only the questions that have no usable default, then summarizes the detected defaults in a line or two per section (the full list is available on request). Anything the user doesn't mention keeps its default. It saves the answers to `.agent-team/answers.json` in the target project. `render.py` reads only that file. Update mode reloads it, asks only about keys added since, and lets the user change any answer.

Each question below gives its answer key, its default, and how the default is detected. Where it says "conventions.md §X", the default is defined in that section of `reference/conventions.md`.

## 1. Team

| Key | Question | Default |
|---|---|---|
| `agents.lead` | Not asked: the Lead Agent is required. It orchestrates the team, and no other agent can join without it | yes, always |
| `agents.product_manager` | Install the Product Manager Agent? | yes |
| `agents.design` | Install the Design Agent (product designer, working in Claude Design)? | yes when `design.tool` is `claude-design` |
| `agents.devops` | Install the DevOps Agent (merges, CI, cleanup, and releases when `release.enabled`)? | yes when the remote is on GitHub |
| `agents.builder` | Install the Builder Agent skill? | yes |
| `agents.reviewer` | Install the Code Review Agent (code review before merge)? | yes |

Dependencies the installer states in its plan:
- **The Lead Agent is required.** Only it holds lead duties (standups, the user's inbox, relays, retros); without it no other agent can join, so the render refuses answers without it.
- **The core team is the Lead, the Product Manager and a Builder.** Recommended, not required: leaving the PM or the Builder out brings a ⚠️ note in the plan.
- **No DevOps Agent:** the user merges, and builders hand PRs to the user instead.
- **No Code Review Agent:** PRs merge without an agent code review, and the merge request carries no `Reviewed:` line.
- **No Product Manager Agent:** the user assigns builders directly.
- **DevOps Agent without `release.enabled`** (the default): no agent tags or prepares releases; the user does, and CLAUDE.local.md has no Releases section.

## 2. Project and roles

| Key | Question | Default / detection |
|---|---|---|
| `project.name` | The project's name, as agents should refer to it. | the repo folder name |
| `team.alias` | Optional: the team's friendly name, unique on this machine, such as "Web Team". It names the team's sidebar group. | none (the team id stands in) |
| `deciders.product` | Which role owns product decisions (vision, scope, priorities)? | `the user` |
| `deciders.design` | Which role owns design decisions (look, layout, copy)? | `the user` |

No personal name is collected, and none is written anywhere.
- **Skills and the roster** say "the user" (they/them) for whoever runs Claude Code.
- **CLAUDE.local.md** is the user's own file, so it speaks in the first person.
- **A decider is a role,** such as `the designer`, never a name. Agents propose and flag; the decider decides.
- **Names already in a project's committed docs** stay as they are.

## 3. Git and GitHub

All defaults come from conventions.md "Git and pull requests".

| Key | Question | Detection |
|---|---|---|
| `git.remote` | Which remote do PRs go to? | the remote on github.com, else `origin` |
| `git.default_branch` | Default branch? | `git symbolic-ref refs/remotes/<remote>/HEAD`, else `main` |
| `git.gh_account` | GitHub account `gh` must use for this repo? | the active account in `gh auth status` |
| `git.branch_prefixes` | Branch prefixes? | `feat/`, `fix/`, `docs/`, `chore/`, `refactor/` |
| `git.merge_style` | Merge style? | from history, else `squash` |
| `git.ci` | Does CI run on PRs: `runs` or `none`? With `none`, the DevOps Agent never waits for, reports or asks about CI. | `runs` when `.github/workflows/` (or another CI config) exists and the project's rules don't say Actions are off; else `none` |
| `git.never_push` | Remotes or branches never to push to? | the default branch, plus `main` and `master` if they exist |
| `worktrees.dir` | Where worktrees live? | `../<repo>-worktrees` |
| `worktrees.copy` | Untracked files to copy into every new worktree? | `CLAUDE.local.md`, `.claude/settings.local.json`, plus `.envrc` if it exists |
| `worktrees.setup` | Optional: a command to run in every new worktree before its first push, such as installing dependencies and building. | the lockfile's install command (`npm ci`, `pnpm install`, …), plus the build when a pre-push hook or a gate needs it; none when nothing needs installing |
| `worktrees.copy_for_device_check` | Extra files a device or manual check needs? | env files that exist and are untracked (`.env*`, `env/*.json`), listed for the user to confirm |

## 4. Quality gates

| Key | Question | Detection |
|---|---|---|
| `gates.lint` | Lint/analyze command | conventions.md "Quality gates" table |
| `gates.test` | Test command | same |
| `gates.format` | Format-check command | same |
| `gates.extra` | Any other gate? | none |
| `qa.platforms` | Platforms the Builder's app check runs on: any of `ios`, `android`, `web`, or none | detected: `ios` for an `ios/` folder or Xcode project, `android` for an `android/` folder or Gradle app, `web` for a web app with a dev server and no mobile folders; listed for the user to confirm |

Each detected command already includes the stack's runner: the lockfile's tool for JavaScript (`pnpm run lint` when `pnpm-lock.yaml` exists), or a version manager the repo pins (conventions.md "Quality gates"). The user edits the full command; there's no separate prefix.

## 5. Planning docs

| Key | Question | Detection |
|---|---|---|
| `board.kind` | Where does the Product Manager Agent keep the board: `local` (item files in the repo, a generated board, `board.py`) or `jira` (a Jira project, `jira.py`)? | `jira` if the project's CLAUDE.md or docs say status lives in Jira; else `local` |
| `board.jira.project` | Only for `jira`: the project key, such as `APP` | from the project's docs, else ask |
| `board.jira.statuses` | Only for `jira`: the Jira status each column maps to (`backlog`, `todo`, `in_progress`, `in_review`, `blocked`, `done`); Backlog and To Do may share one | `Backlog`, `To Do`, `In Progress`, `In Review`, `Blocked`, `Done`; confirm with `jira.py check` after install |
| `board.jira.backlog` | Only for `jira`: is Backlog its own Jira status (`status`), or To Do issues that aren't in a sprint (`no_sprint`)? | `no_sprint` when the project has no Backlog status but uses sprints; else `status` |
| `board.jira.board_id` | Only with `no_sprint`: the number of the Jira board whose sprints tell Backlog from To Do | the number in the board's URL (`…/boards/<n>`) |
| `board.jira.env_file` | Only for `jira`: a git-ignored file holding `JIRA_URL`, `JIRA_EMAIL` and `JIRA_API_TOKEN`, if they aren't in the environment. Never read its values aloud | `.envrc` or `.env` if one exists and is git-ignored, else none |
| `docs.board` | Where the generated board goes (it's rebuilt by `board.py`, so it can't be an existing hand-written board) | `docs/product/BOARD.md`; if an existing board is detected (conventions.md "Planning docs"), name it and keep it separate |
| `docs.spec` | Spec file, or `none`? | same |
| `rules.claude_md` | Not asked: detected. Does the project have a CLAUDE.md? Skills name only the rule files that exist. | whether `CLAUDE.md` exists |
| `docs.decisions` | Decisions log, or `none`? | same |
| `docs.edit_rules` | Which docs may agents edit directly, and which are propose-only? | board: direct for mechanical changes, propose for content; spec and decisions: propose-only |
| `docs.stories` | Where your own stories or task notes live, if anywhere? | none |
| `docs.personas` | Where the PM's personas list lives (a repo file) | `docs/product/PERSONAS.md` |
| `docs.items_dir` | Folder for the item files (stories, epics, bugs and tasks, as mock issues) | `docs/product/items/` |

## 6. Design

| Key | Question | Default |
|---|---|---|
| `design.tool` | Design tool: `claude-design` or `none`? | `claude-design` when Artifact `quickstart` (intent `design`) works in this session, else `none` |
| `design.claude.design_system` | The Claude Design design system to draft with: its artifact URL, or `none` | the account's default design system from that `quickstart`; if there's no default, list the ones it returns and ask |
| `design.mirror_dir` | Repo folder to copy approved artboards into, or `none` to keep only references | none |
| `design.tokens_source` | Source of design values, if the project has one | detect `design-system/tokens.json`, `tokens.json`, `**/tokens/*.json`; else none |
| `design.system_source` | Which side owns the design values: `repo` (the token file is the source, pushed to Claude Design after a merge), `claude-design` (the Claude Design system is the source, and the repo keeps a pinned, read-only copy), or `none` (no design system yet; the Design Agent asks at the first design request) | `repo` when a token file is detected; else `claude-design` when a design system is chosen; else `none` |
| `design.system_copy_dir` | With `claude-design`: the repo folder for the pinned copy, with `PULL.json` beside it | `design-system/` |
| `design.pull_quiet_minutes` | With `claude-design`: minutes with no republish before a pull | `10` |
| `design.registry` | File that maps each screen to its design, if the repo has one | detect `design/registry.json` or `**/design-registry.*`; else none |

With `none`, no Design Agent is installed, whatever `agents.design` says. Claude Design is the only tool supported; its how-to is the `design-claude` tool skill, so supporting another tool later means adding another tool skill.

## 7. Process

The three `process` keys default to yes; see conventions.md "Process defaults".

| Key | Question | Default |
|---|---|---|
| `process.plan_first` | Builders present a plan and wait for approval before editing? | yes |
| `process.one_at_a_time` | One feature built at a time? | yes |
| `process.start_paused` | Agents wait for your go-ahead on start or re-run? | yes |
| `watch.agent_minutes` | The lead's watch: how long a request to another agent may sit unanswered before the lead nudges that agent | `15` |
| `watch.user_minutes` | How long a decision, a proposal or a member's go-ahead may wait on you before the lead flags it | `30` |
| `watch.sweep_minutes` | How often the lead's watch runs (one `/loop`, started once the team has its go-ahead) | `20` |
| `review.level` | How deep the Code Review Agent's code review goes: `low`, `medium`, `high`, `xhigh` or `max` (asked only with the Code Review Agent) | `medium` |

## 8. Project-specific stop-and-ask

| Key | Question | Default |
|---|---|---|
| `stop_and_ask.extra` | Areas, beyond conventions.md "Stop and ask", where agents must always stop and ask in this project | none |
| `never_relay.extra` | Actions, beyond deletions, force-pushes and production writes, that need you in the acting agent's own session | none |

## 9. Releases

Asked only when `agents.devops` is yes.

| Key | Question | Detection |
|---|---|---|
| `release.enabled` | Should the DevOps Agent also propose, prepare and tag releases, on the user's ask? | no: offer it when the project ships versioned releases, such as store apps or packages |
| `release.version_file` | Which file holds the app's version? | `pubspec.yaml` for a Dart app, `package.json` for JavaScript, `pyproject.toml` for Python; else ask |
| `release.changelog` | Where does each release's changelog section go? | `CHANGELOG.md`; created at the first release if it doesn't exist |
| `release.tag_prefix` | What comes before the version in a tag (`v` makes `v1.4.0`)? | the prefix of the newest existing version tag, else `v` |
| `release.platforms` | Which store platforms does it ship to (`ios`, `android`), if any? Leave it empty for a project that doesn't ship to stores | the platform folders in the repo root |
| `release.build` | How are store builds made and uploaded? Only `fastlane` is supported | `fastlane` when a `fastlane/` folder or `Fastfile` exists |
| `release.fastlane.ios_test_lane` | The fastlane lane that builds and uploads to TestFlight | the iOS lane in the Fastfile that uploads to TestFlight, else `beta` |
| `release.fastlane.android_test_lane` | The fastlane lane that builds and uploads to Play internal testing | the Android lane that uploads to the internal track, else `internal` |
| `release.ota` | Over-the-air hotfixes: `shorebird` or `none` | `shorebird` when `shorebird.yaml` exists |
| `release.sdk_files` | Only with `shorebird`: the files that pin the SDK version, such as a version manager's file in the repo root. A change to one needs a store release, never an over-the-air patch | the version-manager files found in the repo root |
| `release.env_files` | The git-ignored files the lanes read their signing and store credentials from. Never read their values aloud | git-ignored env or key files the Fastfile names |
