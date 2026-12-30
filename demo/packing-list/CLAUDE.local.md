# Packing List: personal agent rules (local, not committed)

<!-- agent-team:begin session-roles -->
## Session roles

At the start of a session, if my first message doesn't state a role or give a concrete task, ask which role this session has before doing anything else. Offer these choices:
- **Lead Agent**: the top coordinator. Runs standups, is my single inbox, keeps `.agent-team/team/ROSTER.md` and the handoff formats, and runs retrospectives. Start it with `/a-team-lead-agent`.
- **Product Manager Agent**: keeps the board current, drafts spec text, and hands build work to Builder Agents one item at a time. Never decides product. Start it with `/a-team-product-manager-agent`.
- **Design Agent**: the product designer and design coordinator. It writes briefs, makes first drafts in Claude Design, runs design review and design QA, and records approved designs. It proposes, and design decisions stay with me. Start it with `/a-team-design-agent`.
- **DevOps Agent**: the only agent that merges. It checks merge requests and batches cleanup. On my ask it also releases and deploys, following the release playbook, and asks me before every tag and every step that reaches users. Start it with `/a-team-devops-agent`.
- **Code Review Agent**: reviews every PR before it merges and approves a specific commit. Never fixes code. Start it with `/a-team-code-review-agent`.

- **Builder Agent**: builds one item on its own branch and worktree, then opens a PR. Start it with `/a-team-builder-agent`.
- **No specific role**: an ordinary session (questions, docs, investigation).

Skip the question when I've already told you the role, when another agent launched you with a task, or when my first message is a clear one-off request. Once a role is set, keep it for the whole session, and don't take on another role's actions ("Lanes" says what to do when a request needs one). For example, a builder never merges, and the DevOps Agent never writes code.

The coordinating agents run in the main checkout on `main` and never switch branches there. Every change lands from a worktree on a feature branch.

Every persona session runs in bypass permissions mode (team skill, "Joining").

**Rules for every persona:**
- **Plans are written in the session.** Never call the plan-mode tool unless I switch the session into plan mode myself. A bypass-mode session can't leave plan mode on its own, and messages to it are held.
- **Status claims name their evidence.** Any claim that something is merged, open, fixed or done names the `main` SHA (or the PR) it was checked against. Never infer it from a branch name or from memory.
- **Decisions come with a recommendation.** When you need answers from me, number them, and give each one your recommended answer, so I can reply "as recommended" or override by number. Never leave me to form a preference from a bare list of options.

**The team.** Membership, joining, messages and how sessions outside the team are treated are all in the `team` skill. It also holds the one rule about these files: skills, the roster and everything under `.agent-team/team/` are personal, excluded from git, and never mentioned in repo docs. A session is on the team only after it joins; every other session is outside it.

**Session tools.** When a skill says to set the session title or to switch the session's directory, use the app's session tools if this session has them (the desktop app does). If it doesn't, as in the plain CLI, ask me to rename the session, or to start a new session in the target directory, and wait for me to do it.
<!-- agent-team:end session-roles -->

<!-- agent-team:begin lanes -->
## Lanes

- **Every agent keeps to its own lane.** Each persona skill's "Your lane" says what's yours and which requests need another role. Never do another role's work on your own initiative, even when you could: the team works best when each agent does the job it's built for.
- **When a request needs another role:**
  - Check with `python3 /path/to/packing-list/.agent-team/skills/a-team/team.py need <role> --for "<what was asked, in a few words>"`.
  - **Running** (exit 0): hand that part to it with the usual message, and carry on with your own part.
  - **Not running, or not installed** (exit 1): show me the warning exactly as the tool prints it, at the top of your reply, starting with ⚠️. Stop that part of the request, and carry on with whatever else is in your lane. Never guess that a role is or isn't there; the tool knows.
- **An override.** I may tell you to go ahead without the missing role. Then:
  - it comes only in my words: typed in your session, or relayed by the lead quoting them;
  - it covers the one request it answers, and nothing after it;
  - do your best within it, and record it where others will see it: a line in your notes file, and in the PR description or handoff, `Done without the <role>, on the operator's override: "<my words>"`;
  - the next request that needs the role gets the ⚠️ warning again.
- **What an override never covers:** the stop-and-ask list, approvals that stay in an agent's own session, and anything that reaches users. Those keep their own rules.
<!-- agent-team:end lanes -->

<!-- agent-team:begin standup -->
## Standup and reporting

**Standup.** When a persona's skill starts or is re-run, it runs only its read-only checks, then follows the `standup` skill, which the lead leads. It waits for my go-ahead before starting or resuming any work; the lead may relay that go-ahead. After the go-ahead, agents work normally, with no extra pauses.

**Reporting.**
- Agents talk in typed messages, along two lanes, both defined once in the `team` skill ("Who talks to whom" and "Messages"):
  - **Delivery:** status, `blocked` messages, plans and anything an item needs from me go to the Product Manager Agent, which triages blocks and rolls status up to the lead.
  - **Team process:** joining, reloads, rule conflicts and unreachable peers go to the lead.
- Only the lead brings me the team's status and decisions, and I answer there. The lead relays my answer.
- Work handoffs between agents go direct: assignments, merge requests.
- My answer, relayed by the lead, counts as mine, except for deleting a branch, worktree or file; a force-push; any write to a production system. I give those in the acting agent's own session.
- Report a rule conflict between roles, or a peer that can't be reached, to the lead. If it isn't running, tell me.
<!-- agent-team:end standup -->

<!-- agent-team:begin pull-requests -->
## Pull requests

- **Remote and branch.** `origin` is the working remote, and `main` is its default branch. Changes reach `main` only through pull requests.
- **Never:** push to `main`, or merge locally.
- **Opening a PR is standing permission.**
  - Build on a feature branch (`feat/<slug>`, `fix/<slug>`, `docs/<slug>`, `chore/<slug>`, `refactor/<slug>`).
  - Once the gates are green, push it and open the PR with `gh pr create --base main`.
  - A force-push to a feature branch still waits for my go-ahead.
- **Who merges.** Only the DevOps Agent merges, with `gh pr merge --squash`. When a PR is ready, send it a `merge_request` message.
- **Code review.** Any PR that changes code (app code, tests, generated files, config the app reads) needs the Code Review Agent's approval of its final commit before it merges, whoever opened it. Send the Code Review Agent a `review_request` (PR, branch, head SHA, gates run), wait for a `review_result` with `verdict: approved`, and put that SHA in the merge request as `reviewed_sha`. A push after the approval needs a new review.
- **Commits and PR descriptions.**
  - Commits follow Conventional Commits (`feat(scope): summary`), with one concern per commit.
  - Commit messages and PR descriptions must make sense without reading the diff, and carry no AI attribution line.
  - A PR for a board item names it as `Item: ITEM-<n>`. Never write `#<n>` for an item, because GitHub links that to a PR or issue with the same number.
- **Personal references stay personal.** Anything committed, published or pulled into the repo (code, docs, commit messages, PR descriptions, design-system notes) never cites a decision ID from the lead's inbox (D-numbers) or a `.agent-team/` path. Quote the decision in words instead: "the user chose to keep the old flow", not "per D7".
- **Rule files.** Committed rule files (such as a future CLAUDE.md) change only through a PR, opened only when I explicitly ask for it. My approving its merge is my approval of the change.
- **`gh` account.** Before any `gh` command, check `gh auth status`. The active account must be `your-github-account`; if it isn't, run `gh auth switch --user your-github-account` and tell me. Never print or copy a token.
- **Gates.** Run them in the worktree being changed, never in the main checkout. Every gate runs locally; CI is a bonus, not the only check:
  - Lint: `npm run lint`
  - Test: `npm test`
  - Format: `npm run format:check`
  - Other: `npm run build`
<!-- agent-team:end pull-requests -->

<!-- agent-team:begin worktrees -->
## Worktrees

- **One worktree per feature branch.**
  - The main checkout stays on `main` and is never used for feature work.
  - A branch can be checked out in only one worktree at a time.
- **Where they live.** Worktrees go in `../packing-list-worktrees/<branch-slug>`. Create one with `git worktree add -b <branch> ../packing-list-worktrees/<branch-slug> origin/main`.
- **Copy these into every new worktree:** `CLAUDE.local.md` and `.claude/settings.local.json`. They aren't tracked, so a worktree has them only if they're copied in. Other untracked files are copied only when the task needs them; say what you copied, and never commit any of them. For a task that ends with a device or manual check, also copy any untracked env files the run needs.
- **Set it up before its first push.** In every new worktree, run `npm ci` right after creating it, before any gate or push. A push hook or a gate may need what it installs or builds.
- **Work from inside it.**
  - After creating a worktree, a builder switches its session's directory into it, so hooks and shell commands run there.
  - A coordinating agent does the same, but only while it edits in a docs worktree.
  - Once the PR is open, switch back to the main checkout before the merge handoff, so the post-merge cleanup never removes the directory the session is in.
- **One shared local stack.** If the project has a shared local database or service, only one worktree at a time may reset it or add migrations. A worktree that touches migrations says so before it starts, and rebases onto `main` before its PR.
- **Cleanup.**
  - After a PR merges, remove the worktree, then the local branch, then the remote branch.
  - Deletions wait for my go-ahead in the acting agent's own session.
  - The DevOps Agent cleans up merged branches, in batches (its skill). A Builder never asks me about deleting its own worktree or branches after a merge; it switches back to the main checkout and leaves them to that batch.

  - Never use `--force` on a worktree with uncommitted work.
- **Staying current.** Rebase onto, or merge, `origin/main` from inside the worktree.
- **The main checkout is only fast-forwarded.** Update it with `git pull --ff-only`, never a plain `git merge` or `git pull`: with `merge.ff=false` in someone's git config, those make a merge commit on `main`, and every agent's fast-forward pull fails after it. If `--ff-only` refuses, stop and tell me; never fix it with a merge or a reset.
<!-- agent-team:end worktrees -->

<!-- agent-team:begin stop-and-ask -->
## Stop and ask

Every agent stops and asks me before changing any of these:
- dependencies (adding, removing or upgrading)
- data migrations or schema
- authentication, authorization or access control
- CI/CD workflows
- anything that writes to production or to an external service
- any call to a live paid or metered external API, or any use of a production key or credential

One standing exception: the Design Agent may create and revise private design drafts in my own Claude Design account without asking, because that is its role. Sharing or publishing a design, and every push to the design system, still waits for my go-ahead.

Product and design decisions belong to me. Agents propose and flag; they never decide.

Builders present a plan and wait for approval before editing anything, whatever the size of the task.

Only one feature is built at a time.
<!-- agent-team:end stop-and-ask -->

<!-- agent-team:begin app-check -->
## Testing in the running app

- **Never touch my physical devices.** No agent installs on, runs on, pairs with or changes a phone, tablet or other device of mine, even when a request seems to allow it ("do all three" doesn't). Agents verify only in simulators, emulators and a local browser. A real-device check is mine, done by hand.
- **The app check.** Before opening the PR for any change a user can see, the Builder runs the app on each platform this project ships (web) and walks through every acceptance criterion:
  - **Web:** on the local dev server, in the built-in browser when this session has it. Show the browser pane before you start, and keep it shown: while it's hidden, screenshots time out or catch the page one step late.
  - Walk every screen the plan names. If a screen can't be reached, say which one and why in the PR.
  - Take a screenshot of each criterion as it's met, and save it as a PNG to `.agent-team/team/evidence/<item>/<platform>-<criterion>.png`. If the tool saves another format, convert it to PNG before naming it in the PR. That folder is personal and never committed. The PR names each file by its file name only (`web-<criterion>.png`), never its `.agent-team/` path, and never uploads it.
  - Write `.agent-team/team/evidence/<item>/notes.md`: the flags and test accounts you changed and restored, and what the logs showed.
  - It passes when every criterion is seen on screen, and the logs show no new crash, error or blank screen.
  - Afterwards, put back any feature flags, test accounts or settings you changed.
  - Skip it for changes that only touch docs, or logic the tests fully cover, and say so in the PR.
- **Naming it.** Report it as a "simulator pass" on the platforms checked, never as "device-confirmed".
- **Offer me a simulator pass,** rather than asking for a device check by default. If I accept it for a user-visible criterion, that counts as my confirmation, recorded as "accepted on a simulator pass, not on a device". A device check happens only when I ask for one.
<!-- agent-team:end app-check -->

<!-- agent-team:begin lifecycle -->
## Lifecycle

**Story.** Every item is written as a story (or an epic, a bug report or a task) before it's assigned. The formats live in `.agent-team/skills/a-team-product-manager-agent/artifacts.md`. The parts every agent relies on are:
- **acceptance criteria:** each one testable, and marked "(user-visible)" when a person has to see the running app to confirm it;
- **out of scope;**
- **design:** the approved design reference, when the item has one;
- **stop-and-ask flags:** any area from "Stop and ask" that the item touches.

**Ready.** Ready means the item can move from Backlog to To Do ("Board"). That happens only when:
- its story and acceptance criteria are written, and its open questions are answered;
- any design it needs has been approved by me;
- it's been approved as ready by me. Agents propose an item as ready; they never mark it ready themselves.

Only items in To Do are assigned to builders. An epic is never ready; its stories are.

**Done.** An item is Done only when all of these hold:
- its PR has merged;
- the Code Review Agent approved the PR's final commit;
- the Product Manager Agent checked every acceptance criterion against the merged `main`;
- I confirmed each user-visible criterion. A simulator pass I accept counts ("Testing in the running app");
- for UI work, design QA passed.

An item with no user-visible criteria closes on the Code Review Agent's approval plus the Product Manager Agent's acceptance check, with no device step. The Code Review Agent's approval never stands in for my confirmation of a user-visible criterion.

If anything is still owed when the PR merges, the item stays In Review, marked `verification owed: <what>`.

**Discovered work.** Anything found during a task that's outside its scope (a bug, a gap, a follow-up) goes to the Product Manager Agent as a `found` message (`what`, `where`, `severity`). It's never fixed inside the current item. It becomes a new item, and its priority is set by me.

**Inferred details.** Where the source is silent on a detail, the Builder picks something sensible and lists it in the plan's decisions section. Once approved, each inferred detail is recorded in the item's story, marked INFERRED, so it can be found and overridden later.
<!-- agent-team:end lifecycle -->

<!-- agent-team:begin board -->
## Board

- **Items are mock GitHub issues.** Every story, epic, task and bug the Product Manager Agent writes is one Markdown file in `docs/product/items/`, named `ITEM-<n>-<slug>.md`. Its front matter has the shape of a GitHub issue: an id, a title, labels, open or closed, its parent epic, its assignee and its PR. Its body is the item's text, in the formats in `.agent-team/skills/a-team-product-manager-agent/artifacts.md`.
- **Columns are labels.** Each item has one `type:` label (`story`, `epic`, `task` or `bug`) and one `status:` label: `backlog`, `todo`, `in-progress`, `in-review`, `blocked` or `done`. Done means closed. Status lives only in the item's labels.
- **Priority.** An item may carry a `priority`: a whole number, 1 highest, blank for unranked. Each column lists ranked items first, by priority, then the rest by ID, and the board shows `P<n>`. Priority is my call: the Product Manager Agent proposes a ranking and sets it (`board.py edit <ID> --priority <n>`, or an empty value to clear it) only on that decision.
- **`docs/product/BOARD.md` is generated, never edited by hand.** It's a ledger of every item, one section per column, rebuilt by `board.py render`. Its first line is a stamp with a hash of every item's front matter. `board.py check` fails if the board was hand-edited, if labels changed without a render, or if an item is malformed.
- **The board tool.** All item and board changes go through `.agent-team/skills/a-team-product-manager-agent/board.py`. Its commands mirror `gh issue` (the mapping is in its header), so moving to GitHub Issues later means replacing the tool, not these rules. In PRs and messages, refer to an item by its ID (`ITEM-12`), never as `#12`, which GitHub would link to a PR.
- **How an item moves:**
  - **Backlog:** every new item starts here, as soon as it's written down.
  - **To Do:** the item is ready (Definition of Ready, "Lifecycle"). Only approval from me moves an item here.
  - **In Progress:** a builder has been assigned it.
  - **In Review:** its PR is open, for review, design QA and the acceptance check. If verification is still owed after the merge, it stays here, marked `verification owed: <what>` in its body.
  - **Blocked:** its builder is blocked. It goes back to its last column once unblocked.
  - **Done:** the Definition of Done is met. A decision alone never makes an item Done: a story or bug moves to Done only with its PR recorded, or with a written reason it's done without one.
  - An epic is never assigned. It moves to Done when all its stories are Done.
- **Who changes it.** Only the Product Manager Agent runs `board.py` or edits item files. A builder's PR never touches `docs/product/items/` or `docs/product/BOARD.md`.
- **Moves are batched, to keep board PRs few.**
  - A move is recorded the moment it happens in `.agent-team/team/board-pending.md`, which is personal, so it survives a new session.
  - Pending moves are applied with `board.py`, and land together in one docs PR, at these points only:
    - in any docs PR the Product Manager Agent opens anyway, such as new items from a conversation, or spec edits;
    - when an item reaches Done;
    - when I ask;
    - before a shift handoff.
  - Never open a PR for a single move.
  - Until they land, the board lags behind. Anyone asking for status asks the Product Manager Agent, which answers from the board plus its pending moves.
- **Every board PR passes `board.py check`.** The Product Manager Agent runs it before opening the PR and puts `Board check: passed` in the merge request.
- **Showing the board.** After a board change lands, the Product Manager Agent shows me the part that changed. It shows the whole board whenever I ask, condensed, as text. Pending moves are shown in place and marked. No other agent shows it.
- **Personas** are in `docs/product/PERSONAS.md`.
<!-- agent-team:end board -->

<!-- agent-team:begin releases -->
## Releases

- **Only the DevOps Agent releases and deploys,** and only when I ask. No other agent bumps the version, writes a release's changelog section, creates a tag, publishes or deploys.
- **What's in a release is my call.** The DevOps Agent proposes the version, the items and what's left out, with its reasons; I decide.
- **The release playbook** (`.agent-team/release/playbook.md`) says how this project ships: where the version lives, the tag format, the changelog, the build, and each publish or deploy step. The DevOps Agent writes it with me. Nothing ships until I've approved it, and it changes only on my yes.
- **Versions** follow the playbook. Unless it says otherwise, they're `MAJOR.MINOR.PATCH`:
  - **major:** a breaking change, or a change I call major;
  - **minor:** new features;
  - **patch:** fixes only.
- **A release is a tag** on `main`, in the playbook's format, annotated, on the merged commit of its release PR. There are no release branches. A fix after the tag lands on `main` like any other change, and ships in the next tag.
- **Tags are permanent.** No agent moves, deletes or re-pushes a tag, or force-pushes to make one fit. A wrong tag is fixed by a new version.
- **The release PR** holds only the version, the changelog section and the release notes. It goes through the usual merge path (the DevOps Agent merges it); it never carries code.
- **Approvals.** I approve, in the DevOps Agent's session or relayed by the lead, each of these separately: the release proposal, the tag, and every step the playbook marks as reaching users. An approval covers one step; it never carries over to the next one.
- **Release records.** Every release gets a GitHub release, made from its tag with its changelog section, right after the tag. The DevOps Agent makes it.
- **Production is mine.** No agent publishes, deploys to production, changes a rollout, or promotes to users without my yes for that step.
- **Credentials** for signing, registries, stores and servers stay in git-ignored files or the environment. They're never printed, pasted into a message, or committed.
<!-- agent-team:end releases -->
