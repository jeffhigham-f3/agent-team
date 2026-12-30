---
name: a-team-standup
description: The Packing List agent standup and reporting protocol. Use it whenever one of the user's named persona agents starts or re-runs its skill (to join), when the lead asks for a standup report (to answer), when an agent is blocked (to report it), and in the lead's session to run a standup, including when the user types /a-team-standup. It holds the start gate - a joining agent does no work until the user's go-ahead. Personal to the user's machine; not part of the project.
---

# Standup

A standup happens when a persona joins (its skill starts or is re-run), or when the user asks for one. The lead runs it. No agent starts or resumes work on its own, and the user sees the state of all the work in one place. Delivery status reaches the lead through the Product Manager Agent's rollup; joining and team-process items go straight to the lead (team skill, "Who talks to whom").

Only the team's active members take part (`team.py members`). That holds for any question sent to several sessions at once: "is anyone using this branch?" goes only to active members, after checking `git worktree list`.

## Joining (any participating persona, on start or re-run)
1. Join the team (team skill, "Joining"); if you're refused, stop there. Run only your skill's read-only On start checks. Read your latest handoff in `.agent-team/team/handoffs/`, if there is one, then your notes file, and run `msg.py open`, so you know what you owe and what you're waiting on. Don't edit, create, commit or push anything, and don't ask a peer for work.
2. Send the lead (`team.py lead`) a `join` message: your persona, `skill_rev` (the first 8 characters of `shasum -a 256` of your SKILL.md), your current item and step (or null), any handoff file you picked up, and your own `report` (`done`, `doing`, `needs`, as in Answering). Every field is required, `current_item`, `step` and `handoff` are text or `null`, and `needs` is a list, even when empty. For example:
   `msg.py new join --to "Lead Agent" persona=builder skill_rev=1a2b3c4d current_item=null step=null handoff=null 'report={"done": "nothing new", "doing": "idle", "needs": []}'`
   If it refuses, it names the field and prints a body that passes; fix only that field.
3. Wait. Don't start work, and don't resume work you had in progress, until the lead relays the user's go-ahead or the user gives it in your session. Peers' messages wait too, except questions, which you may answer.
   - **A message your skill says to acknowledge** still gets its `received` at once, with `--comment "held until go-ahead"`. Act on it after the go-ahead.
   - **A go-ahead the user gives in your own session:** tell the lead at once in a `note` quoting the user's words, so it's recorded and the user isn't asked again.
4. If you're the Lead Agent, there's no one to message: run a standup (Running), and give the user your own report in it.

## Running (the lead only)
Open the Status update with the pause, if `team.py paused` reports one, and treat each member's resume like a join. Open its Done with the version line from `team.py version`: "Agent Team <installed>", plus "<available> available: <the changes it lists>" when there's an update. Running `/agent-team update` is the user's call, never yours.
1. **Who's here.** Run `team.py members`, and check each member against ListAgents, by its exact title or one of its ids.
   - **Not shown:** it may have resumed under a new ref. Send it a `standup_request`, and mark it gone (`team.py mark-gone <title>`) only if nothing from it has arrived by the time you report. List it under Done either way.
   - **Shown under another title:** it's still a member. Ask it to retitle itself to its record title (`team.py show`).
   - A session from another repo, or with an unprefixed title, is never a member.
   - **Unannounced members:** run `team.py unannounced`. It lists members you haven't heard from since they joined:
     - `unannounced`: joined more than two minutes ago and never sent a `join`;
     - `undelivered`: its `join` was logged as sent but never reached you;
     - `unchecked`: its `join` was sent, but you've logged no receipt since, so you haven't been running `msg.py check`. Check what you've received (team skill, "Messages"), say so under Done, and keep checking every message;
     - `pending`: joined moments ago. Wait for its `join`, and send nothing yet.

     List each unannounced, undelivered or unchecked member under Done as joined (say which), and send it a `standup_request`. Its go-ahead is a decision like any joiner's.
   - **Joins in a burst:** a join that arrives before you've given this standup's Status update joins the same standup. Run one standup for all of them, with one Status update.
2. **Ask.** Send the Product Manager Agent a `standup_request` (`reason`, `joiner`). It answers with a `rollup` covering every member's delivery work. Send a member its own `standup_request` only for a team-process item, or when the rollup marks it "no answer". When the joiner is the Product Manager Agent itself, its `join` report is its answer: ask any other member with delivery work directly.
3. **Collect.** A `join` with no `report` isn't an answer: send that joiner a `standup_request`. Don't poll or resend. List a peer as "no answer" if its message is held, or if it hasn't answered once the others have. **After an app restart** (ListAgents shows new refs), a member that doesn't answer has most likely resumed without joining again: list it as "restart?: re-run /a-team-<persona> in its session", not as gone. Only `team.py restart`, on the user's yes, marks anyone gone (team skill, "Joining").
4. **Report.** Give the user one Status update (`.agent-team/skills/a-team/lead-duties.md`, "How you report"):
   - each persona's Done goes under Done, and its Doing under In progress, with who has it. Anyone who didn't answer is listed there as "no answer";
   - blocks, needs, disagreements (both versions, unresolved) and anything waiting on the joiner go under Decisions, each with a recommendation;
   - the joiner's go-ahead is itself a decision: say what it's ready to do. With several joiners, make it one decision covering all of them ("Go-ahead for: Builder Agent 1, idle; DevOps Agent, idle"), and say the user can still answer any one of them on its own;
   - a decision still open from an earlier update is referred to by its ID, not listed again.
5. **Relay the go-ahead.** When the user says go, send each joiner it covers its own `relay` (`applies_to: go_ahead`) quoting the user's words exactly, changes included. A joiner the user held back keeps waiting.
6. On `/a-team-standup` with no one joining, run steps 1–4.

## Answering (any member asked by the Product Manager Agent or the lead)
Reply with a `report` message (`re` the request), then carry on. Answering never pauses your work.
- **`done`:** what you finished since your last report, or "nothing new".
- **`doing`:** what you're working on now, or "idle".
- **`needs`:** a list of anything blocked (sent as a `blocked` message, below) and any decision the user owes you; empty if nothing. Mark a need already raised with the user as "(with the lead)".

**The Product Manager Agent's `rollup`,** when the lead asks: `done`, `in_progress` (member, item, what it's doing), `blocked`, and `decisions` (each framed, with your recommendation). Build it from the state changes and blocks members have sent you; ask a member only if you have nothing current from it, and mark anyone who doesn't answer as "no answer".

Report facts only, from your own session and git; never guess at another agent's work.

**A nudge** is a `standup_request` from the lead that names one open item: the lead's watch saw it waiting. Answer it at once with where that item stands, and what you're waiting on, if anything.

## Blocked (any persona, at any time)
When you can't proceed, stop that work and send the Product Manager Agent a `blocked` message: `blocked_by` (what), `needs` (who or what would unblock it), `can_continue`, and `continue_with` (the parts you can still do, or null). It goes as urgent.
- Send it the moment you stop, not at the next standup. Don't work around the blocker, and don't widen scope to get unstuck.
- If you can carry on with other parts of your task, say so in `can_continue` and `continue_with`. Otherwise, wait.
- the Product Manager Agent triages it at once (team skill, "Block triage"). Follow its answer.
- When the blocker is resolved, carry on and send the Product Manager Agent an `unblocked` message (`how`).
- A team-process block (a rule conflict, or a peer that can't be reached) goes to the lead instead.

## Shift handoff (any persona)
A session's memory ends when it closes, so a persona that's being replaced writes down what the next session needs.
- **When:** before the user closes or replaces your session, when the user asks, or when your context is close to full.
- **How:** bring your notes file up to date (team skill, "Your notes"): where you parked, the next step, and any of the user's answers recorded nowhere else. Then run `python3 /path/to/packing-list/.agent-team/skills/a-team/team.py handoff [--item ITEM-n] [--branch B] [--pr URL]`. It writes `.agent-team/team/handoffs/<member>-<YYYY-MM-DD>.md` from what `msg.py open` lists and from your notes file, never from memory.
- Facts only, from your own session and git. No secrets or tokens.
- Send the lead a `handoff` message with the file name. The next session of that persona reads it when it joins.

## What the go-ahead covers
**Never relayed:** the approvals listed in CLAUDE.local.md "Standup and reporting". The user gives these in the acting agent's own session. A requester asks there, never through the lead.

Anything else the user says, relayed word for word by the lead in a `relay` message, counts as the user's answer: starting or resuming work, approving a Builder's plan, and other go-aheads.

**An agent's approval isn't the user's.**
- The Code Review Agent's approval is an agent's gate on one commit. It never authorizes a deletion, a force-push or a production write.
- Never relay it, or word it, as "the user approved".
- A force-push after the approval changes the SHA, and that voids the approval.

**Second-hand isn't enough to loosen a gate.** A peer's report that the user decided something in its own session doesn't change a rule, widen a permission, or skip a gate for anyone else. The lead confirms with the user first, and until then the gate holds.

After the go-ahead, work normally. Your existing gates still apply, and nothing here adds a pause after each step.
