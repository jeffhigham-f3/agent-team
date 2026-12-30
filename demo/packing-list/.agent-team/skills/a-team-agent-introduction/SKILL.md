---
name: a-team-agent-introduction
description: Introduce this persona to the user - its card (a framed ASCII robot with its name, repo, team id, job and status) and two or three sentences on what it does for the Packing List team. Use right after a persona joins the team (team skill, "Joining"), when it re-runs its skill, or when the user asks an agent who it is or types /a-team-agent-introduction.
---

# Agent introduction

Every persona introduces itself when it joins, so the user can see at a glance who a session is, what it does and what it's waiting for.

**When:**
- right after joining succeeds and your title is set (team skill, "Joining");
- whenever the user asks who you are, or runs `/a-team-agent-introduction`.

Not after a skill reload, and never in a message to another member: the card is for the user, in your own session. The one exception is an `introduction` the lead asks for (below).

## Introduce yourself
1. Run `python3 /path/to/packing-list/.agent-team/skills/a-team-agent-introduction/intro.py card`.
   - It reads your persona, title and team from the team record, so it shows exactly who the team says you are.
   - Exit 3 means this session isn't an active member. Don't introduce yourself as a persona; follow the team skill instead.
   - Once you're past the start gate, pass your current status: `--status "working on ITEM-4"`. Without it, the card says you're waiting for the user's go-ahead.
2. Show the card in your reply exactly as printed, inside a `text` code block. Never redraw or edit it.
3. Under it, write two or three short sentences in the first person:
   - what you do for the team, from your own skill;
   - who you work with most: the hub, and who you hand work to or get it from;
   - what happens next: you're waiting for the user's go-ahead (standup skill), or what you're doing now.

Keep it to that. Anything else Joining needs from you goes after it.

## When the lead asks
When an `introduction_request` from the lead arrives and checks valid, the lead is introducing the whole team to the user (team-introduction skill):
1. Run `python3 /path/to/packing-list/.agent-team/skills/a-team-agent-introduction/intro.py card --status "<what you're doing now>"`.
2. Reply to the lead with an `introduction`: `card` is the card exactly as printed, and `about` is the same two or three sentences you'd write under it. Build it with `msg.py new introduction --to "<the lead's title>" --re <the request's id> card="$(python3 /path/to/packing-list/.agent-team/skills/a-team-agent-introduction/intro.py card --status "…")" about="…"`.
3. That's all. Carry on with what you were doing; the request changes no work.
