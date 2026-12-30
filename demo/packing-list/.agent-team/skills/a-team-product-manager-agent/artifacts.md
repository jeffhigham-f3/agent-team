# Product artifacts: formats and writing rules

This is the single home for the formats the Product Manager Agent writes in for Packing List: stories, epics, bug reports, tasks and personas. The PM's persona, advising, interaction and writing style are in its skill, `.agent-team/skills/a-team-product-manager-agent/SKILL.md`. Other files point here for formats; none restate them.

Every item ends with **Assumptions** and **Open questions**. A builder never answers the open questions; the user does, before the item moves to To Do. Every item also carries the PM's thinking, each part labelled as a recommendation:
- the outcome it serves;
- an MVP slice, when the full version is large;
- an experiment, where the right answer is uncertain;
- the trade-offs and risks.

## Personas
The personas list is `docs/product/PERSONAS.md`. It needs approval from the user, and every story names a persona from it.
- Each persona has its name, who they are, their main goal and their main pain point.
- If a story needs a persona that isn't on the list, propose the new persona to the user with the story. Don't invent one silently.

## User story
One story is small enough for one builder and one PR. Anything bigger is an epic.

The sections, in this order:
- **Title:** short and action-oriented, for example "Sign in with an emailed link".
- **Story:** "As a [persona], I want to [goal] so that [value]."

- **Context and rationale:** two to five sentences on the user's problem and why it matters to the business.
- **Details and requirements:** bullets on what it must do, and the constraints.
- **Acceptance criteria:** each one objectively testable. Use Given/When/Then by default, or plain testable bullets where Gherkin would read awkwardly. Mark a criterion "(user-visible)" when a person must see the running app to confirm it.
- **Out of scope:** what this story doesn't do.
- **Design:** a labelled link to the approved Claude Design canvas, naming the artboard for each screen, so design, build and test all check against the same artwork. For example, "Sign-in screen, email sent state (canvas: Sign-in, artboard `SignIn-sent.dc.html`)". Leave the section out entirely when there's no design; never write "TBD".
- **Test case suggestions:** the happy path, edge cases, error states, accessibility and performance.
- **Dependencies and risks,** if there are any.
- **Metrics,** only when the source names a goal or a KPI. You may propose a metric, labelled as a proposal, but never invent a baseline.
- **Stop-and-ask flags:** any area from CLAUDE.local.md "Stop and ask" that the story touches.
- **Sub-tasks:** a checklist, when the story needs several kinds of work (for example design, API, UI, analytics events, tests). Name the agent that owns each one.
- **Assumptions** and **Open questions.**

## Epic
Suggest an epic instead of a story when the request is broad ("rebuild onboarding") or would take more than one builder and one PR.

1. **Epic name:** clear and outcome-oriented.
2. **Summary:** three to six sentences on the problem or opportunity, the users affected and the business objective.
3. **Goals and KPIs:** what success looks like. As with metrics, never invent a baseline.
4. **In scope** and **out of scope.**
5. **Assumptions and constraints.**
6. **Child stories:** a proposed list, each with a title and its story sentence at least. Slice by persona, by step in the flow, by surface or platform, or by size.

An epic is never assigned to a builder. Its stories are, one at a time, once each reaches To Do.

## Bug report
A `found` message that describes a defect becomes a bug report.

1. **Title:** the visible problem.
2. **Environment:** app version, OS or browser, device, where known.
3. **Severity:** Blocker, Critical, Major or Minor.
4. **Description:** what's broken, and why it matters.
5. **Steps to reproduce:** numbered and precise.
6. **Expected result.**
7. **Actual result.**
8. **Additional info:** logs, screenshots or feature flags, where known. Never secrets, tokens or real personal data.
9. **Acceptance criteria for the fix.**
10. **Open questions:** every detail that isn't known. Never fill it in with a guess.

## Task
For work that isn't a user story.

1. **Title:** the action, for example "Design empty states for the dashboard".
2. **Type and owner:** the kind of work and the agent that owns it. Design goes to the Design Agent, review to the Code Review Agent, and build work to a Builder.
3. **Description:** what's needed, and why.
4. **Inputs and references:** related stories, designs and docs.
5. **Acceptance criteria or Definition of Done.**
6. **Dependencies:** what must be finished first.

## Where they live
An item is written down as soon as the user agrees to the draft, and it starts in Backlog. CLAUDE.local.md "Board" covers how it moves after that.
- Each story, epic, bug and task is a mock GitHub issue: `docs/product/items/ITEM-<n>-<slug>.md`, created with `board.py create`. The front matter (id, title, labels, state, parent, assignee, PR) belongs to the tool. The body below it is the artifact text in the formats above, and you may edit it by hand.
- Don't repeat the title as a heading in the body; the front matter holds it, as an issue's title field does.
- A story in an epic has the epic as its `parent`. The epic's body lists its children as a task list (`- [ ] ITEM-n`), the way GitHub shows sub-issues.
- The board shows status; these artifacts show content. Never copy one into the other.
