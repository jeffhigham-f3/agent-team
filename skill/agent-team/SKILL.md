---
name: agent-team
description: Set up (or update) a cross-functional team of agent personas in this project - Lead, Product Manager, Design, DevOps, Builder and Code Review agents (the DevOps Agent also does releases when chosen), plus the standup, reporting, introduction and retrospective protocol. Interviews the user, shows a dry run, then writes personal, git-excluded skills, roster, CLAUDE.local.md sections and a message-check hook. Use when the user runs /agent-team or /agent-team update, or asks to set up or refresh the agent team.
---

# Agent team

This skill sets up the user's agent team in the current project. It interviews the user, renders the templates with `render.py`, and verifies the result. Everything it writes is personal: it's added to `.git/info/exclude`, never to `.gitignore`, and never committed.

Three reference files go with it. Read each one when its step needs it, and don't restate them in chat:
- `reference/interview.md`: every question, its answer key, its default, and how the default is detected.
- `reference/conventions.md`: the common conventions the defaults come from.
- `reference/answers.example.json`: the shape of a complete answers file.

`<skill>` below means this skill's base directory.

## Modes
- `/agent-team`: a first install. If `.agent-team/answers.json` already exists, say so and switch to update mode.
- `/agent-team update`: reload the saved answers (`.agent-team/answers.json`), ask only about keys that are new or that the user wants to change, and re-render. Files the user or the Lead Agent edited are never overwritten; see step 4.

**Answers are typed here.** Before the interview, tell the user once: every approval this skill asks for (writing the files, and freeing a stale seat later) must be typed in this session. A yes relayed from another session, the lead's included, never counts, so don't route answers through one.

## 1. Preflight (read-only)
Change nothing in this step.
- Confirm this is the main checkout at the repo root. `git rev-parse --git-dir` and `--git-common-dir` must resolve to the same directory, and the session directory must be the top level. If it isn't the main checkout, stop and say where it is.
- Detect each default the way `reference/interview.md` describes: remote, default branch, active `gh` account (`gh auth status`, never printing a token), merge style from history (say so when there's too little history to tell), stack and gate commands, planning docs, design-token sources, untracked env files, and `git config user.name`. For Claude Design, run Artifact `quickstart` with intent `design`. It's read-only, and it shows whether Claude Design is reachable and which design systems this account has.
- **Check that git itself can reach the remote:** `git ls-remote <remote> >/dev/null`. `gh` and git can use different credentials; a keychain entry for another account makes git fail ("Repository not found") while `gh` works, and then every Builder push fails.
  - If `git ls-remote` fails but `gh` can see the repo, offer this repo-local fix, which makes git use `gh`'s account for this repository only: `git config --local credential.helper ''` then `git config --local --add credential.helper '!gh auth git-credential'`. It's a config change, so apply it only on the user's yes, then check `git ls-remote` again.
- List what already exists:
  - CLAUDE.md (record whether it exists: `rules.claude_md` in the answers) and CLAUDE.local.md, and any `agent-team` markers in the latter;
  - `.agent-team/` (an install to update);
  - `.claude/skills/a-team*` entries that aren't symlinks, and the same names under `~/.claude/skills/`;
  - `.claude/settings.local.json` hooks;
  - whether anything under `.agent-team/` is tracked by git (`git ls-files .agent-team`).
- Check `git config merge.ff`. If it's `false`, warn the user: a plain `git merge` or `git pull` on the main checkout would make a merge commit, so agents update it only with `git pull --ff-only` (CLAUDE.local.md "Worktrees").
- Tell the user in a few lines what you found, especially collisions and missing tools (`gh`, `python3`).
- **A retrofit:** if any of those exist and `.agent-team/state.json` doesn't, this project already has its own agent setup, and this is a retrofit. Say so in one line, and follow "Retrofit" below at steps 3 and 4.

## 2. Interview (one short message)
- Keep it short. Ask only the questions with no usable default, then give the detected defaults as a compact summary, a line or two per section of `reference/interview.md`. Offer the full question list on request.
- Say plainly: "Answer the questions above; anything you don't mention keeps its default." Answering only the required questions means accepting every other default, and the user can say "defaults" to accept everything.
- Ask a follow-up only for answers that are required and have no default: which design system to use when `design.tool` is `claude-design` and the account has no default one, and anything detection couldn't settle.
- State the dependency notes from `interview.md` §1 for any agent the user leaves out.
- Before writing anything, make sure `.agent-team/` can't show up in `git status`. If `git check-ignore -q .agent-team/x` doesn't match, append `/.agent-team/` to `$(git rev-parse --git-common-dir)/info/exclude`. The render step finds the line already there and skips it.
- Write the answers to `.agent-team/answers.json`, shaped like `reference/answers.example.json`. Create `.agent-team/` if needed. The renderer keeps a copy there itself, so an answers file elsewhere works too.

## 3. Plan (dry run)
- Run `python3 <skill>/render.py --answers .agent-team/answers.json --target "$PWD" --dry-run --show-sections`.
- The plan's first line names the framework version this run installs, and the version the project has now. Tell the user both.
- Show the user the plan grouped by action:
  - `create`, `update` and `merge`: what will be written;
  - `link` and `relink`: the symlinks in `.claude/skills/`, one per skill, which is how Claude Code finds them; everything they point at is under `.agent-team/skills/`;
  - `append`: new `.git/info/exclude` lines;
  - `mkdir`: new folders;
  - `conflict`: existing files left alone, with the new version written beside them as `<file>.agent-team-new`;
  - `stale`: files for agents no longer selected, which are left in place;
  - `unchanged` and `keep`: no change.
- Show the full CLAUDE.local.md section text that will be added or replaced; `--show-sections` prints it. CLAUDE.local.md is the user's file.
- `duplicate`: a heading in the project's own CLAUDE.local.md text that a framework section also uses. Agents would read two versions of the same rule. Show both: the project's heading with its first line, and the framework section it matches.
- `overlap`: a section of the project's own text that, by its topic, may hold the same rule as a framework section under another heading ("Branching" next to "Worktrees"). Show both, and ask the user whether it's the same rule. If it is, treat it like a `duplicate`; if not, leave it. It never blocks the write.
- **Collisions with the project's own files** (the renderer checks these on every run):
  - `tracked` **(blocks the write, exit 4):** an output path is tracked by git. Hiding it wouldn't untrack it, so agents' edits would show in the project's diffs. The user untracks it (`git rm --cached`, in a PR of theirs) or picks another home for their file; never do it for them.
  - `committed-local` **(blocks):** the project commits files under `.agent-team/`, which the framework uses for personal state and hides from git. The user moves their files, or we don't install.
  - `rule-conflict` **(reported only):** a heading or topic in the committed `CLAUDE.md` that a framework section also covers. Agents read both files, so show both and ask the user to make them agree, in their own PR. The installer never edits `CLAUDE.md`.
  - `skill-clash` **(reported only):** a skill of the same name in `~/.claude/skills/`. Tell the user the two compete for one command; they decide which stays.
- Wait for the user's go-ahead. Nothing is written before it.

## 4. Write
- Run the same command without `--dry-run`. It does all of the following:
  - writes the skills, roster and tools under `.agent-team/`, and links each skill folder from `.claude/skills/a-team-<name>` (the shared team skill is `.claude/skills/a-team`);
  - merges the CLAUDE.local.md sections between `<!-- agent-team:begin <id> -->` and `<!-- agent-team:end <id> -->` markers;
  - merges the message-check hook into `.claude/settings.local.json`, keeping everything already there;
  - appends the excludes;
  - records the hash of what it wrote in `.agent-team/state.json`.
- For each conflict, show the user a diff between the file and its `.agent-team-new`. The user chooses: take the new version (move it over the file), keep the current one (delete the `.agent-team-new`), or merge by hand.
- A non-zero exit means at least one conflict. It isn't a failure.
- On an update, if `.agent-team/team/team.json` exists, run `python3 .agent-team/skills/a-team/team.py register`. It claims the repo in `~/.agent-team/teams.json`. Tell the user which members it lists under `retitle_on_next_join`; each takes its new `<repo> · <persona>` title the next time it joins.
- On an update, if the project has a board (`.agent-team/team/board.md` or the items folder), tell the user it needs a re-render: the renderer may have changed, so `board.py check` can fail on the default branch until the Product Manager Agent runs `board.py render` in its next docs PR (its skill, "After a framework update"). Don't render it from here.
- On an update, compare this checkout's path with the one `~/.agent-team/teams.json` recorded for the repo. If it differs, the project moved, and a design-system link made from the old place is probably dead. Warn the user; the Design Agent re-checks it, on the user's word in its own session. `team.py register` records the new path.
- On an update, also run `team.py members` and check each member against ListAgents, by its exact title or a ref among its ids. List any you can't find as **stale seats**, starting with every member `register` lists under `unfindable`. Freeing one needs the user's yes in the session that will take the seat; the persona's join refusal offers it there. Never point the user at a session whose title lacks this repo's prefix.

## Retrofit (a project with its own agent setup)
The plan says `retrofit`. Nothing of the project's setup is overwritten: its CLAUDE.local.md text is kept word for word, and each existing skill file gets the new version beside it as `.agent-team-new`. The risk is two versions of one rule, so:
1. **Backup.** The write copies CLAUDE.local.md, `.claude/skills`, the two settings files and `.agent-team/` (its own backups excepted) to `.agent-team/backup/<time>/` (personal) before anything else. Tell the user where.
2. **One home per rule, before writing.** For each `duplicate`, the user picks:
   - the project's rule becomes an install answer, if one covers it;
   - it goes into the framework's section after install (an edited section is protected on update);
   - it stays as a separate project section, under a heading that doesn't clash.

   Ask the same about each `overlap`, and handle the ones the user says are the same rule this way too.

   Then remove or rename the project's duplicate in CLAUDE.local.md, on the user's yes (it's their file), and run the dry run again until no `duplicate` remains. A write with duplicates left is refused (exit 3); `--allow-duplicates` overrides it, only on the user's explicit say.
3. **Sections:** the dry run always prints the CLAUDE.local.md text in a retrofit. Show it.
4. **After writing:** list every `.agent-team-new` for the user to merge (step 4), and run the dry run once more to confirm no `duplicate` is left.
5. **A team record from an earlier setup:** if `.agent-team/team/team.json` exists, run `team.py register`. Every running persona session predates the framework's skills and titles, so the user closes them all; the Lead Agent's session then offers `team.py restart`, and each persona rejoins under its `<repo> · <persona>` title.

## 5. Verify
Show the result of each check:
- `git status --porcelain` lists nothing the install created.
- `git check-ignore -q` matches `.agent-team/x`, each `.claude/skills/a-team*` link, `CLAUDE.local.md` and `.claude/settings.local.json`.
- `ls -la .claude/skills` shows one symlink per skill into `.agent-team/skills/`. Symlinks need macOS or Linux.
- Each chosen persona skill appears in this session's skill list. If one doesn't, tell the user a new session will load it.

## 6. Hand off
This session ran the install, so it's outside the team. Its hook isn't loaded either, so it shouldn't become a persona.

Tell the user, briefly:
1. New skills load at once, even in this session, but the hook loads only in a new session. So don't start a persona here: open a new session in the main checkout, set it to bypass permissions mode, and run `/a-team-lead-agent`. Every persona session runs in bypass mode, so messages between agents aren't held.
2. Start the other agents one at a time, each in its own session in the main checkout, in bypass mode. Each one joins through a standup that the Lead Agent leads, then waits for the user's go-ahead.
3. Start one Builder per item. It plans before building and works in its own worktree.
4. After the first finished item, run `/a-team-retrospective` from the Lead Agent. Lessons that apply to every project belong in this skill's templates, at `<skill>/templates/`.
5. Re-run `/agent-team update` after pulling newer templates.

## Rules
- Never write tokens, passwords or secret values into answers or templates. Account names are fine. Detection reads `gh auth status`, never the token.
- Never commit, push, or edit `.gitignore` or CLAUDE.md in the target. Everything goes through `.git/info/exclude` and personal files.
- Never overwrite a file `render.py` reports as a conflict. The user decides.
- If a template needs a change for this project only, make it in the rendered file after install, not in the template. A rendered file that has been edited is protected on update.
