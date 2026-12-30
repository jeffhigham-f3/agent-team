# Changelog

What each version means for a team running the framework. A team gets these at its next `/agent-team update`, and `team.py version` lists the ones it doesn't have yet. Newest first, with one `## X.Y.Z (YYYY-MM-DD)` heading per version, matching `skill/agent-team/VERSION`.

## 1.0.1 (2026-12-29)

### Fixed
- **An agent added or removed by an update now reaches the roster.** The Lead compares the roster with the team's agents on start and after an update, and corrects the rows.
- **The Builder's row is part of the roster's table** in new installs. A blank line used to cut it off.

## 1.0.0 (2026-12-29)

### Added
- **The first public version.**
  - **The installer:** `/agent-team` interviews you, shows a dry run, and writes only git-excluded files. An update never overwrites a file you edited.
  - **Six agents:** Lead, Product Manager, Builder, Code Review, DevOps and Design, each in its own session, with six shared skills and a typed message contract between them.
  - **Any board:** files in the repo, Jira, GitHub Issues, or another tool through a board playbook the Product Manager writes with you.
  - **Any release process:** the DevOps Agent learns how your project ships, writes a release playbook with you, and asks before every step that reaches users.
