# Agent roster

The agents set up for Packing List, and what the user has settled about how they work. The Lead Agent keeps this file. Who is on the team right now is in `.agent-team/team/team.json` (team skill). Each agent's rules live in its skill and in CLAUDE.local.md; this file only indexes them.

| Persona | Session title | Start with | Where it runs | Role | Owns |
|---|---|---|---|---|---|
| Lead Agent | <repo> · Lead Agent | /a-team-lead-agent | Main checkout | Top coordinator: runs standups, is the user's inbox, keeps the roster and protocols, runs retrospectives | This roster |
| Product Manager Agent | <repo> · Product Manager Agent | /a-team-product-manager-agent | Main checkout; edits in a docs worktree | Keeps the board, drafts the spec, hands out build work; proposes and never decides | Board updates |
| Design Agent | <repo> · Design Agent | /a-team-design-agent | Main checkout; each change in its own worktree | Product designer and design coordinator: briefs, first drafts in Claude Design, design review, design QA. Proposes; the user decides | Briefs, drafts, design references |
| DevOps Agent | <repo> · DevOps Agent | /a-team-devops-agent | Main checkout; each release PR in its own worktree | The only agent that merges; batches cleanup; on the user's ask, releases and deploys by the release playbook | Release tags; `.agent-team/release/` (the release playbook and release notes) |
| Code Review Agent | <repo> · Code Review Agent | /a-team-code-review-agent | Main checkout; reviews in its own review worktree | Reviews every PR before it merges and approves a specific commit; never fixes code | Its review worktree |

| Builder Agent (one per item; several may run) | <repo> · Builder Agent N (numbered by the team at join, fixed for the session; every message names its item first) | /a-team-builder-agent | Its own worktree (the session switches into it) | Builds one item; plans first; opens the PR | Its branch |

## Standing decisions

What the user settles about who does something recurring goes here, one line each.
- An agent working on another agent's PR adds its own section to the PR description, and keeps the original text unchanged.
- Retrospectives: the lead runs `/a-team-retrospective`; summaries go in `.agent-team/team/retros/`.
