# Default conventions

These are the defaults `/agent-team` uses, unless the project shows something different or the user overrides them in the interview. Each comes from a widely used convention, not from any one project. Every default the installer uses is listed here, and each answer key in `interview.md` points to the section that defines its default.

## Git and pull requests (GitHub flow)

- **Remote.** The remote whose URL is on github.com. If there is more than one, use `origin`.
- **Default branch.** Detected from `git symbolic-ref refs/remotes/<remote>/HEAD`, falling back to `main`.
- **Changes reach the default branch only through pull requests.**
  - Nobody pushes directly to the default branch, and nobody merges into it locally.
  - Only the DevOps Agent merges.
- **Branches.** `feat/<slug>` for features and `fix/<slug>` for fixes. Use `docs/`, `chore/` and `refactor/` for those kinds of change (the Conventional Commits types).
- **Commit messages.** Conventional Commits (`feat(scope): summary`). Each commit is one concern, and the message makes sense without reading the diff.
- **Merge style.** Detected from the last 50 commits on the default branch.
  - Merge commits from PRs mean "merge".
  - Otherwise, linear history with `(#123)` suffixes means "squash".
  - If neither pattern is clear, use squash.
- **Code review.** A Builder's code PR is reviewed by the Code Review Agent before it merges; docs, design and board PRs skip it.
  - **What it reviews against:** the plan the user approved, which the Builder puts in the PR description, and the rule files.
  - **Evidence:** it re-runs the gates itself, and audits the Builder's app-check screenshots instead of re-walking the app by default.
  - **The verdict** goes in a personal review file, approved at one commit SHA, and the DevOps Agent merges only when that SHA is the PR's head.
  - **Findings** go to the Builder by message, never as PR comments. Only blocking findings hold a merge, and after two rounds the dispute goes to the user.
- **Opening a PR.** Once the gates are green, pushing a feature branch and opening its PR (`gh pr create --base <default>`) is standing permission.
- **Never without the user's go-ahead, in the acting agent's own session:** a force-push, or deleting a branch or worktree.
- **GitHub CLI.** Before any `gh` command, check `gh auth status`: the active account must be the configured one. Never print or copy a token.
- **Attribution.** PR descriptions carry no AI attribution line unless the user wants one.

## Worktrees

- **One worktree per branch,** in `../<repo>-worktrees/<branch-slug>`, created from the remote's default branch.
- **The main checkout stays on the default branch.** It is never used for feature work.
- **Files to copy into every new worktree:** `CLAUDE.local.md` and `.claude/settings.local.json`. They aren't tracked, so a worktree has them only if they're copied in.
- **Other untracked files** (env files, local keys) are copied in only when the task needs them. Say what was copied, and never commit any of it.
- **A Builder's session switches its directory into the worktree** after creating it, so hooks and shell commands run there. It switches back to the main checkout once the PR is open, before the merge handoff. A coordinating agent does the same only while it edits in a docs worktree.
- **Cleanup after a merge.** Remove the worktree, then the local branch, then the remote branch. The DevOps Agent batches these and asks the user once.

## Quality gates

They run locally, in the worktree being changed. CI is a bonus, never the only check.

| Stack (detected by) | Lint or analyze | Test | Format check |
|---|---|---|---|
| `package.json` | `npm run lint` | `npm test` | `npm run format:check`, or `npx prettier --check .` |
| `pubspec.yaml` | `dart analyze` (or `flutter analyze`) | `flutter test` (or `dart test`) | `dart format --output=none --set-exit-if-changed .` |
| `Cargo.toml` | `cargo clippy -- -D warnings` | `cargo test` | `cargo fmt --check` |
| `pyproject.toml` | `ruff check .` | `pytest` | `ruff format --check .` |
| `go.mod` | `go vet ./...` | `go test ./...` | `gofmt -l .` (output must be empty) |
| `Makefile` | `make lint` | `make test` | `make fmt-check` |

Use the stack's lockfile tool (npm, pnpm or yarn; fvm for Flutter when `.fvmrc` exists). Read package scripts before assuming a script name exists.

## Planning docs

- **Board.** Items are mock GitHub issues: Markdown files in `docs/product/items/`, with issue-shaped front matter. `docs/product/BOARD.md` is generated from them by `board.py`. There's no GitHub dependency, and the tool's commands mirror `gh issue`, so moving to GitHub Issues later means replacing the tool.
  - **An existing board** (`docs/**/BOARD.md`, `ROADMAP.md`, `TODO.md`) is never overwritten. The interview lists it and suggests the generated board at a different path. `board.py render` refuses to overwrite a file it didn't generate.
- **Columns.** Backlog, To Do, In Progress, In Review, Blocked and Done, as `status:` labels. An item starts in Backlog when it's written, and moves to To Do only once it's ready.
- **Spec.** The first match among `docs/**/SPEC*.md`, `SPEC.md`, `docs/**/PRD*.md`. If none matches, there is no spec, and features come from the user's stories or issues.
- **Decisions.** The first match among `docs/**/DECISIONS*.md`, `docs/adr/`, `docs/decisions/`. Entries are append-only and dated.
- **Product artifacts.** Stories, epics, bug reports and tasks follow common Agile practice:
  - a story is "As a [persona], I want to [goal] so that [value]", with testable acceptance criteria, Given/When/Then by default;
  - an epic is sliced into stories;
  - a bug has steps to reproduce, the expected result and the actual result.
  - Each item's type is a `type:story`, `type:epic`, `type:bug` or `type:task` label. The personas list is `docs/product/PERSONAS.md`.
- **Status tracks reality.** The Product Manager Agent moves an item the moment its state changes: when it's assigned, when its PR opens, when it's blocked, and when it's done.

## Stop and ask

Every agent stops and asks the user before changing:
- dependencies (adding, removing or upgrading);
- data migrations or schema;
- authentication, authorization or access control;
- CI/CD workflows;
- anything that writes to production or to an external service;
- any call to a live paid or metered external API, or any use of a production key or credential.

Each project can add its own areas in the interview.

## Approvals that can't be relayed

These are given by the user in the acting agent's own session, never through the Lead Agent:
- deleting a branch, worktree or file;
- a force-push;
- any write to a production system.

Everything else the user says, relayed word for word by the Lead Agent, counts as the user's answer.

## Process defaults

All four can be loosened later in a retrospective.

- **One feature at a time.**
- **Builders plan before building.** The plan goes to the user, and nothing is edited until it's approved. Builders don't use the plan-mode tool, because a bypass-mode session can't leave plan mode on its own.
- **Agents start paused.** On start or re-run, an agent runs read-only checks, joins the standup, and waits for the user's go-ahead.
- **Every persona session runs in bypass permissions mode,** so messages between agents aren't held. The user sets this per session.
