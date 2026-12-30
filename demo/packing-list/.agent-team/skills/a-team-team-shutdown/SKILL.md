---
name: a-team-team-shutdown
description: Close down the user's Packing List agent team, or one agent in it, so nothing in flight is lost. For the Lead Agent only - use it when the user types /a-team-team-shutdown, or says they're closing the team, the day, or one agent's session. Every member parks its work, writes a shift handoff and leaves; the next start picks up from those files. Personal to the user's machine; not part of the project.
---

# Team shutdown

A session's memory ends when it closes. Closing sessions without this leaves the next start to guess: the lead marks the closed members gone at the next standup, and anything they hadn't written down is lost. This skill makes sure every member writes down where it stands, and that the team record says why it stopped.

Only the lead runs it, and only on the user's word in the lead's session. `/a-team-team-shutdown` closes the whole team. `/a-team-team-shutdown <agent title>` closes that one member.

## Closing the whole team
1. **Pause.** Run `team.py pause "<the user's reason>"`, for example "end of day". The pause lives in the team record, so the next lead sees it (lead duties, "Pausing the team"). From here, assign nothing new and accept no new items.
2. **Ask every other member to stand down.** For each active member (`team.py members`) other than you, send a `stand_down_request` with its `persona` and the reason "team shutdown: <the user's reason>". Ask the Product Manager Agent last, so it can record the board's state after the builders have parked their work.
3. **Wait for each `stood_down`.** Each one names the member's handoff file. Check it with `msg.py check` like any message.
   - A member that doesn't answer, or that ListAgents no longer shows, has no handoff. Note it. Don't mark it gone: `team.py restart` handles stale seats at the next start.
4. **Write your own shift handoff** (standup skill, "Shift handoff"). Besides your own items, it lists:
   - each member's handoff file, and the members that left none;
   - the open decisions, by their inbox ID (they stay open in `.agent-team/team/inbox.md`);
   - relays sent but not yet answered (`msg.py open --team`);
   - anything the user said about when or how to start again.
5. **Stop the watch, then leave.** If your session runs the watch's `/loop`, tell the user to end it (lead duties, "The watch"). Then run `team.py leave --session <your id>`.
6. **Tell the user**, in one last Status update:
   - who stood down, and who didn't answer;
   - the open decisions still waiting for them;
   - that the sessions can now be closed.

## Closing one member
1. Send that member a `stand_down_request` with the reason "closing this session: <the user's reason>".
2. Wait for its `stood_down`, check it, and tell the user its handoff file. Then the user can close its session.
3. If it doesn't answer, tell the user. Only the user decides to mark it gone (`team.py mark-gone <title>`).

## Standing down (any member)
When a `stand_down_request` from the lead arrives and checks valid:
1. **Park your work.** Finish the step you're in if it takes a few minutes; otherwise stop at a clean point. Leave no uncommitted edits: commit work in progress on your own branch, in your worktree, never on main. Start nothing new.
2. **Write your shift handoff** (standup skill, "Shift handoff"), including where you parked and the next step.
3. **Reply, then leave.** Send the lead `stood_down` (`handoff_file`, and `--re` the request's id) while you're still a member, since `msg.py new` refuses a sender that has left; then run `team.py leave --session <your id>` and stop acting. The lead's check still passes once you've left.

## The next start
Nothing extra is needed. The lead's standup opens with the pause (`team.py paused`), and each member reads its newest handoff when it joins (standup skill, "Joining"). The lead runs `team.py resume` when the user says to start again.
