---
name: a-team-retrospective
description: Run a retrospective on how the user's Packing List agent personas worked together. For the Lead Agent only - use it when the user types /a-team-retrospective or asks for a retro, or after a board item moves to Done. It collects Keep / Change / Friction from every running persona, consolidates the proposals by file, puts them to the user, and applies what the user approves. Personal to the user's machine; not part of the project.
---

# Retrospective

A retrospective improves how the agents work together: their skills, the roster, CLAUDE.local.md and the handoffs. It never covers the code or the product. The lead runs it, every agent proposes, and the user decides.

## 1. Ask
- Ask every active member of the team (`team.py members`), including builders. A builder in the middle of a task answers at its next pause.
- Name the round: the board item, or "since <date>". Then send these three headings:
  - **Keep:** what worked and should stay.
  - **Change:** a rule, handoff, skill step or format that slowed things down, got skipped, or was ambiguous. Name the file, and give the fix in one line.
  - **Friction:** anything that made the user flip between windows, repeat something, or answer the same question twice, or that caused a held message, duplicate work or a wrong assumption.
- Each agent gives at most three items per heading, from what it saw in its own session. Agents propose; they don't edit.
- Read the previous summary in `.agent-team/team/retros/`. Ask whether its changes held, and note any that didn't.

## 2. Consolidate
- Add your own notes from coordinating.
- Merge duplicates, then group every proposal by the file it would change: CLAUDE.local.md, each skill, or the roster.
- Check each claim against the evidence (git, gh, the files, the logs) before proposing a fix. A wrong diagnosis leads to a wrong fix.
- Flag any proposal that contradicts CLAUDE.local.md or an earlier decision by the user, and show both texts.
- Put changes that can't be justified yet under "Not proposed yet", with what would justify them.
- **Review stats,** from the round's files in `.agent-team/team/reviews/`:
  - the number of reviews;
  - findings per review: raised, verified and dropped;
  - reviews approved with no findings at all;
  - escalations.
  A run of empty approvals is a question for the retro, not proof the role works.


## 3. Review
- Show the user the numbered list, grouped by file, with a labelled decisions list at the end.
- After the user's go-ahead, send the list to every agent that took part. Ask for objections, wording fixes or gaps: at most three items each, or "no input".
- Fold the input into a final list. Anything that contradicts the user's earlier choices goes back to the user as a decision.

## 4. Apply
After the user approves the final list:
- Edit the personal files directly: skills, the roster, `.git/info/exclude`. CLAUDE.local.md is the user's file, so show the user the diff.
- Repo files (docs) change only through a worktree and a PR.
- Ask each running agent whose files changed to reload by re-reading its SKILL.md and CLAUDE.local.md. Tell it what changed in one line.
- If this project uses `/agent-team`, a lesson that applies to every project belongs in its templates too. List those lessons for the user.

## 5. Record
Write `.agent-team/team/retros/<YYYY-MM-DD>-<round>.md` with:
- the round, and who took part or didn't;
- the final list, each item marked applied, dropped or deferred, with the file it changes;
- the decisions the user made;
- what to check at the next retro.

