---
name: a-team-team-introduction
description: Introduce the whole Packing List agent team to the user in the lead's session - every member's card (a framed ASCII robot with its name, repo, team id, job and status) and a few sentences on what it does and what it's doing now. For the Lead Agent only - use it when the user types /a-team-team-introduction or asks to meet the team.
---

# Team introduction

The user sees the whole team in one place: each member introduces itself to the lead, and the lead shows every introduction in its own session.

Only the lead runs it, when the user asks. It asks nothing of the members but their introduction, and changes no work.

## 1. Ask
- For each active member (`team.py members`) other than you, send an `introduction_request` with the reason "the user asked for the team's introductions".

## 2. Collect
- Each member answers with an `introduction`: its `card`, exactly as `intro.py` printed it, and `about`, two or three sentences. Check each one with `msg.py check`, like any message.
- A member in the middle of a step answers at its next pause. Give the others a few minutes; don't hold the whole introduction for one member. List any member that hasn't answered.

## 3. Show
In one reply, in this order:
1. **You:** your own introduction (agent-introduction skill).
2. **Each member,** in the roster's order: the Product Manager Agent, the Design Agent, the Code Review Agent, the DevOps Agent, the builders by number. Show each card inside its own `text` code block, exactly as received, never redrawn, with its `about` sentences under it.
3. **Missing:** any member that didn't answer, by title, in one line.

Nothing else goes in that reply. Any decisions or news follow in your next Status update.
