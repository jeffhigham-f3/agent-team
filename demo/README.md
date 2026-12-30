# Demo: a project with the team installed

[`packing-list/`](packing-list) is a small React app with all six agents installed. An install normally hides its files from git; here they're committed so you can read them, with every template filled in:

- [`CLAUDE.local.md`](packing-list/CLAUDE.local.md): the rules the whole team shares.
- [`.agent-team/skills/`](packing-list/.agent-team/skills): each agent's skill and tools. Start with the [Lead](packing-list/.agent-team/skills/a-team-lead-agent/SKILL.md) or a [Builder](packing-list/.agent-team/skills/a-team-builder-agent/SKILL.md).
- [`.agent-team/team/ROSTER.md`](packing-list/.agent-team/team/ROSTER.md): who is on the team.
- [`answers.json`](answers.json): the answers this install was made from.

Don't start agents inside `packing-list/`. It isn't a git repo of its own, so they would act on the agent-team repo instead.

## Run it with real agents

Read [Before you install](../README.md#before-you-install) first: the agents run in bypass permissions mode. You need Node 24.15 or later, and `gh` signed in to GitHub.

1. From the agent-team repo, make a working copy:
   ```bash
   python3 demo/build.py ../packing-list
   ```
2. Go to the copy and install its packages:
   ```bash
   cd ../packing-list && npm ci
   ```
3. Give it a private GitHub repo, because the agents work through pull requests:
   ```bash
   gh repo create packing-list --private --source . --remote origin --push
   ```
   Then check that git itself can reach it, with `git ls-remote origin`. If it says "Repository not found", git is using a different GitHub login than `gh`, and the agents' pushes would fail. Make git use the `gh` login, in this repo only:
   ```bash
   git config --local credential.helper ''
   git config --local --add credential.helper '!gh auth git-credential'
   ```
4. Open a Claude Code session there, switch it to bypass permissions mode, and run `/a-team-lead-agent`. Start the other agents the same way, one at a time.
5. Give the Product Manager an idea, such as "let me save a list as a template and start a new trip from it".

## Keep it up to date

After changing anything the installer writes, refresh the files here:

```bash
python3 demo/build.py
```

The tests fail until you do. To update a working copy, run its command from step 1 again; your code and any file you edited are left alone.
