<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" alt="Agent Team: a team of Claude Code agents for your project. They do the work, you make the decisions." width="100%">
</picture>

# Agent Team

`/agent-team` is a [Claude Code](https://claude.com/claude-code) skill that sets up a team of agents in any git project. Each agent is its own Claude Code session with one role. They pass work to each other in typed messages, and they ask you before any real decision.

**6 agents** · **6 shared skills** · **43 message types, checked against one schema** · **0 files in your project's git**

## Why a team

| Working in one long chat | With the team |
|---|---|
| Every session's output lands on you | You read one status update, with numbered decisions |
| You wait while the session works | Several agents work at once |
| You remember which window held what | The board, the inbox and the handoffs hold it |
| One model and effort level for everything | You choose them per agent |
| The context fills with unrelated work | Each agent holds only its role and its item |

## Meet the team

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/org-chart-dark.svg">
  <img src="docs/images/org-chart-light.svg" alt="Org chart: you make the decisions. The Lead Agent and the Product Manager Agent work together and report to you. Below them are the Builder, Design, Code Review and DevOps agents." width="100%">
</picture>

| Agent | What it does | Start it with |
|---|---|---|
| <img src="docs/images/avatar-lead.svg" width="48" height="48" alt=""><br>**Lead** (required) | Your single point of contact. Runs standups and brings you the decisions that need you. | `/a-team-lead-agent` |
| <img src="docs/images/avatar-pm.svg" width="48" height="48" alt=""><br>**Product Manager** (core) | Writes the stories, keeps the board, and hands each Builder one item at a time. | `/a-team-product-manager-agent` |
| <img src="docs/images/avatar-builder.svg" width="48" height="48" alt=""><br>**Builder** (core) | Plans one item, builds it in its own worktree, and opens the PR. Start one per item. | `/a-team-builder-agent` |
| <img src="docs/images/avatar-code-review.svg" width="48" height="48" alt=""><br>**Code Review** | Checks every code PR against the plan you approved. Sends problems back; never fixes them. | `/a-team-code-review-agent` |
| <img src="docs/images/avatar-devops.svg" width="48" height="48" alt=""><br>**DevOps** | The only agent that merges. Watches CI, cleans up, and releases or deploys when you ask. | `/a-team-devops-agent` |
| <img src="docs/images/avatar-design.svg" width="48" height="48" alt=""><br>**Design** | Turns requests into first drafts in Claude Design, then checks the built UI against them. | `/a-team-design-agent` |

Each agent keeps to its own role. When a request needs one that isn't running, the agent tells you with a ⚠️ warning instead of quietly doing that work itself.

## How a feature gets built

```mermaid
flowchart TB
    subgraph plan ["Define and plan"]
        direction LR
        A["1 · Story<br/>PM"] --> B["2 · Ready<br/>◆ you approve"] --> C["3 · Assign<br/>PM to Builder"] --> D["4 · Plan<br/>◆ you approve"]
    end
    subgraph ship ["Build, check and merge"]
        direction LR
        E["5 · Build<br/>Builder"] --> F["6 · Review<br/>Code Review"] --> G["7 · Merge<br/>DevOps"] --> H["8 · Accept<br/>◆ you confirm"]
    end
    plan --> ship
    classDef you fill:#1d4ed8,stroke:#1d4ed8,color:#ffffff
    class B,D,H you
    style plan fill:transparent,stroke:#8b949e
    style ship fill:transparent,stroke:#8b949e
```

No code is written before you approve the plan, and nothing merges unless the Code Review Agent approved that exact commit. An item is done when its acceptance criteria are checked on the merged code.

## You stay in charge

| ◆ You approve | ✕ Agents never |
|---|---|
| Each agent's start | Decide product or design for you |
| Each item as ready, and each Builder's plan | Fix out-of-scope work inside the current item |
| Deletions, force-pushes and production writes | Merge, unless it's the DevOps Agent |
| Every release, tag, publish and deploy | Touch your physical devices |
| Shared or published designs | Commit the team's files to your project |

You answer in one place, the Lead's status update, and the Lead passes your words on. Deletions, force-pushes and production writes are the exception: you type those approvals in the session of the agent doing the work.

## Before you install

> [!WARNING]
> **The agents run in Claude Code's bypass permissions mode.** In that mode Claude Code doesn't ask before it runs a command or edits a file. The approvals above are rules the agents are told to follow, not permission prompts, and nothing technically enforces them. The mode is used because in other modes Claude Code can hold the messages between sessions.

So before you try it:
- **Start with a project you can afford to break,** with everything pushed to a remote.
- **Keep production credentials out of reach.** Agents can read whatever your user account can.
- **Protect your default branch** on GitHub, so a rule there backs up the rule here.
- **Expect usage.** Each agent is its own session, and several run at once.
- **Read what it installs.** The dry run shows every file first, and `render.py` is one file of standard-library Python.

## Get started

You need Claude Code, git and Python 3.9 or later on macOS or Linux, plus the GitHub CLI (`gh`) for the DevOps Agent.

1. **Link it into your project.** Clone this repo, then run this from inside it:
   ```bash
   ./install.sh /path/to/project
   ```
2. **Answer a short interview.** Open Claude Code in the project's main checkout and run `/agent-team`. It detects your setup, and shows every file before it writes anything.
3. **Start the Lead.** Open a new session in the project, switch it to bypass permissions mode, and run `/a-team-lead-agent`.
4. **Add the team.** Start each agent the same way, in its own session. Each introduces itself and waits for your go-ahead. Then give the Product Manager your first idea.

To update later, run `git pull` here, then `/agent-team update` in the project. A file you or the Lead edited is never overwritten: the new version is written beside it as `<file>.agent-team-new` for you to merge.

## What gets installed

Everything lives in one folder in your project, hidden from git by one exclude line. Your own files are never touched: the dry run refuses to write over anything git tracks.

```
<project>/
  .agent-team/                      every file the framework keeps
    answers.json, state.json        the interview's answers, and what each install wrote
    skills/a-team-<name>/           the agents' skills and their tools (team.py, msg.py, board.py, ...)
    team/                           the team record, messages, your decisions, the roster, handoffs, reviews, plans
    release/  design/               the release playbook and notes; design briefs
    backup/<time>/                  a copy of your own agent setup, taken before a first install over it
  .claude/skills/a-team-<name> ->   one symlink per skill, which is how Claude Code finds it
  .claude/settings.local.json       one hook, merged in: a reminder to check incoming messages
  CLAUDE.local.md                   the team's shared rules, between agent-team markers
```

Besides the six agents, the team shares six skills. Every command starts with `a-team-`, so none can clash with a skill of your own:
- `/a-team`: membership and messaging. One team per repo, one seat per agent, and typed messages checked against one schema, so work always goes to the agent that owns it.
- `/a-team-standup`: the start gate. A new or restarted agent does nothing until you say go, and the Lead gives you one status update with numbered decisions.
- `/a-team-retrospective`: Keep, Change and Friction from every agent. You decide which proposals to apply.
- `/a-team-agent-introduction`: each agent shows its card and says what it does when it joins.
- `/a-team-team-introduction`: the Lead shows every agent's card in one place.
- `/a-team-team-shutdown`: closes the team, or one agent, without losing work in flight. Each agent parks its work and writes a handoff, and the next start picks up from there.

Two agents adapt to your project instead of assuming a tool:
- **The board** can be files in your repo, a Jira project, GitHub Issues, or another tool such as Trello. For another tool, the Product Manager works out how to reach it and writes a board playbook with you.
- **Releases and deploys** follow a release playbook the DevOps Agent writes with you: it reads how your project ships, asks what it can't tell, and runs nothing until you approve it.

## Principles

- **Personal, not project.** Every output is excluded from the target's git. The team is your way of working, not the project's.
- **Common conventions by default.** These include GitHub flow, Conventional Commits, `feat/` and `fix/` branches, and gates run locally. Every default can be overridden in the interview.
- **Gates before autonomy.** Agents start paused, Builders plan before building, and a small set of approvals (deletions, force-pushes, production writes) always need you in the acting agent's own session. A retrospective can loosen any of these later.
- **Hands off your devices.** Agents verify in simulators, emulators and a local browser, and report a "simulator pass". Real-device checks are yours.
- **One home per rule.** Each rule is written in exactly one place: CLAUDE.local.md, a skill or the roster. Every other mention points at it.

## Learn more

- **[See an installed team](demo/README.md):** a small app with all six agents installed and every file filled in, plus how to run it yourself.
- **The full presentation:** the story behind this, the message flows and the architecture. Clone the repo and open `presentation/index.html` in a browser.
- **[Changelog](CHANGELOG.md):** what each version changed for a team.
- **Contributing:** the rules, the commands and how the pieces fit together are in [CLAUDE.md](CLAUDE.md).

## License

[MIT](LICENSE). This is an independent project, not affiliated with or endorsed by Anthropic. Claude and Claude Code are Anthropic's trademarks.
