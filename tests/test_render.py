"""Tests for skill/agent-team/render.py. Run: python3 -m unittest discover tests"""

import copy
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, "skill", "agent-team")
sys.path.insert(0, SKILL)

import render  # noqa: E402

EXAMPLE = json.loads(open(os.path.join(SKILL, "reference", "answers.example.json")).read())

# Your own names (clients, people, projects) that must never reach this repo:
# one per line, in a file outside it, named by PRIVATE_NAMES_FILE. With no
# file, the check still looks for home folders and email addresses.
def _private_names():
    path = os.environ.get("PRIVATE_NAMES_FILE")
    if not path:
        return []
    with open(path, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip() and not line.startswith("#")]


FORBIDDEN = re.compile("|".join(
    [r"/Users/\w+", r"/home/\w+", r"[\w.+-]+@(?!example\.)[\w-]+\.(?:com|net|org|io)\b(?<!git@github\.com)"]
    + [r"(?<!\w)" + re.escape(n) + r"(?!\w)" for n in _private_names()]), re.I)


def SK(name):
    """A skill folder's installed name: the shared team skill is a-team, the rest a-team-<name>."""
    return "a-team" if name == "team" else "a-team-" + name


def skill_path(repo, rel):
    """'<skill>/<file>' -> the file under the project's .agent-team/skills/."""
    first, _, rest = rel.partition("/")
    return os.path.join(repo, ".agent-team", "skills", SK(first), rest) if rest else os.path.join(repo, rel)


def slurp(path):
    with open(path, errors="ignore") as f:
        return f.read()


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, check=True).stdout


def new_repo():
    d = os.path.realpath(tempfile.mkdtemp())
    git(d, "init", "-q", "-b", "main")
    git(d, "config", "user.email", "a@example.com")
    git(d, "config", "user.name", "Alex")
    # Never the user's own signing setup: a locked key would fail every test that commits.
    git(d, "config", "commit.gpgsign", "false")
    git(d, "config", "tag.gpgsign", "false")
    with open(os.path.join(d, "README.md"), "w") as f:
        f.write("x\n")
    git(d, "add", "README.md")
    git(d, "commit", "-q", "-m", "init")
    return d


# Simulated agents must not inherit the real session ids of whoever runs the tests.
AGENT_ENV = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_HOST_SESSION_ID", "CLAUDE_CODE_SESSION_ID")}
# ...nor touch the real machine-wide list of teams.
AGENT_ENV["AGENT_TEAM_HOME"] = tempfile.mkdtemp()


def run(answers, target, dry=False):
    plan, ctx = render.build_plan(answers, target)
    if not dry:
        render.apply(plan, target)
    return {a["path"]: a for a in plan.actions}, ctx


class TemplateEngine(unittest.TestCase):
    def test_vars_and_blocks(self):
        ctx = {"a": "x", "on": True, "off": False, "n": "none"}
        self.assertEqual(render.render_text("{{a}}", ctx), "x")
        self.assertEqual(render.render_text("{{#if on}}y{{else}}z{{/if}}", ctx), "y")
        self.assertEqual(render.render_text("{{#if off}}y{{else}}z{{/if}}", ctx), "z")
        self.assertEqual(render.render_text("{{#if n}}y{{/if}}", ctx), "")
        self.assertEqual(render.render_text("{{#unless off}}u{{/unless}}", ctx), "u")
        self.assertEqual(render.render_text("{{#if on}}[{{#if off}}a{{else}}{{a}}{{/if}}]{{/if}}", ctx), "[x]")

    def test_errors(self):
        for bad in ("{{missing}}", "{{#if on}}x", "{{/if}}", "{{else}}", "{{#if on}}a{{else}}b{{else}}c{{/if}}"):
            with self.assertRaises(render.TemplateError, msg=bad):
                render.render_text(bad, {"on": True})

    def test_every_template_renders_for_every_team_shape(self):
        """No template references an unknown key, whatever agents are chosen."""
        target = "/tmp/example"
        for agent in (a for a in render.AGENTS if a != "lead"):        # the Lead Agent is required
            for tool in render.DESIGN_TOOLS:
                answers = copy.deepcopy(EXAMPLE)
                answers["agents"][agent] = False
                answers["design"]["tool"] = tool
                ctx = render.derive(answers, target)
                for dirpath, _, files in os.walk(render.TEMPLATES):
                    for name in files:
                        if name.endswith(".tmpl"):
                            text = slurp(os.path.join(dirpath, name))
                            out = render.render_text(text, ctx)
                            self.assertNotIn("{{", out, name)


class Install(unittest.TestCase):
    def setUp(self):
        self.repo = new_repo()

    def test_full_install(self):
        actions, _ = run(EXAMPLE, self.repo)
        for skill in ("lead-agent", "product-manager-agent", "design-agent", "devops-agent",
                      "builder-agent", "code-review-agent", "design-claude", "standup", "retrospective",
                      "team-shutdown", "team-introduction", "agent-introduction"):
            self.assertTrue(os.path.exists(os.path.join(self.repo, ".agent-team/skills", SK(skill), "SKILL.md")), skill)
            link = os.path.join(self.repo, ".claude/skills", SK(skill))     # how Claude Code finds it
            self.assertTrue(os.path.islink(link), skill)
            self.assertEqual(os.readlink(link), os.path.join("..", "..", ".agent-team", "skills", SK(skill)))
            self.assertTrue(os.path.exists(os.path.join(link, "SKILL.md")), skill)
        self.assertTrue(os.access(os.path.join(self.repo, ".agent-team/skills/a-team/msg.py"), os.X_OK))
        self.assertTrue(os.path.exists(os.path.join(self.repo, ".agent-team/team/ROSTER.md")))
        for d in (".agent-team/team/retros", ".agent-team/design/briefs"):
            self.assertTrue(os.path.isdir(os.path.join(self.repo, d)), d)
        # Nothing the installer wrote is visible to git.
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        # CLAUDE.local.md has every selected section between markers.
        text = open(os.path.join(self.repo, "CLAUDE.local.md")).read()
        for sid in ("session-roles", "standup", "pull-requests", "worktrees", "stop-and-ask", "lifecycle",
                    "board"):
            self.assertIn(f"<!-- agent-team:begin {sid} -->", text)
        self.assertIn("payment flows", text)

    def test_no_rendered_skill_repeats_a_heading(self):
        run(EXAMPLE, self.repo)
        skills = os.path.join(self.repo, ".agent-team/skills")
        for name in sorted(os.listdir(skills)):
            text = slurp(os.path.join(skills, name, "SKILL.md"))
            heads = re.findall(r"(?m)^## (.+)$", text)
            self.assertEqual(sorted(h for h in set(heads) if heads.count(h) > 1), [], name)

    def test_outputs_have_no_leftovers_or_private_names(self):
        run(EXAMPLE, self.repo)
        for dirpath, _, files in os.walk(self.repo):
            if "/.git" in dirpath:
                continue
            for name in files:
                text = slurp(os.path.join(dirpath, name))
                self.assertNotIn("{{", text, name)
                if name.endswith(".md"):   # code files use ``` fences on purpose
                    self.assertNotIn("``", text, f"{name}: doubled backticks")
                m = FORBIDDEN.search(text.replace(self.repo, "").replace(ROOT, ""))     # where the test itself runs
                self.assertIsNone(m, f"{name}: {m and m.group(0)}")

    def test_no_private_name_reaches_any_file_of_this_repo(self):
        for dirpath, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
            for name in files:
                path = os.path.join(dirpath, name)
                m = FORBIDDEN.search(os.path.relpath(path, ROOT) + "\n" + slurp(path))
                self.assertIsNone(m, f"{os.path.relpath(path, ROOT)}: {m and m.group(0)}")

    def test_docs_cover_every_answer_key_and_persona(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        interview = slurp(os.path.join(SKILL, "reference", "interview.md"))
        for key in EXAMPLE:
            self.assertIn(f"`{key}.", interview, f"interview.md has no row for {key}")
        readme, reference = (slurp(os.path.join(root, p)) for p in ("README.md", "docs/reference.md"))
        for command in ("/a-team-lead-agent", "/a-team-product-manager-agent", "/a-team-design-agent", "/a-team-devops-agent",
                        "/a-team-builder-agent", "/a-team-code-review-agent"):
            self.assertIn(f"`{command}`", readme, command)
            self.assertIn(f"`{command}`", reference, command)

    def test_idempotent(self):
        run(EXAMPLE, self.repo)
        actions, _ = run(EXAMPLE, self.repo)
        changed = {p: a["action"] for p, a in actions.items() if a["action"] not in ("unchanged", "keep")}
        self.assertEqual(changed, {})

    def test_a_tracked_output_blocks_the_write(self):
        os.makedirs(os.path.join(self.repo, ".claude/skills/a-team-lead-agent"))
        with open(os.path.join(self.repo, ".claude/skills/a-team-lead-agent/SKILL.md"), "w") as f:
            f.write("the project's own lead skill, committed\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "own skill")
        actions, _ = run(EXAMPLE, self.repo, dry=True)
        self.assertEqual(actions[".claude/skills/a-team-lead-agent"]["action"], "tracked")
        self.assertIn("agents' edits would show", actions[".claude/skills/a-team-lead-agent"]["detail"])
        answers = os.path.join(tempfile.mkdtemp(), "answers.json")
        with open(answers, "w") as f:
            json.dump(EXAMPLE, f)
        r = subprocess.run([sys.executable, os.path.join(SKILL, "render.py"), "--answers", answers, "--target", self.repo],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("Not written", r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-team/team/ROSTER.md")))   # nothing was written

    def test_a_committed_state_folder_blocks_the_write(self):
        os.makedirs(os.path.join(self.repo, ".agent-team/team"))
        with open(os.path.join(self.repo, ".agent-team/team/notes.md"), "w") as f:
            f.write("the project's own notes\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "own local folder")
        actions, _ = run(EXAMPLE, self.repo, dry=True)
        self.assertEqual(actions[".agent-team/"]["action"], "committed-local")
        self.assertIn(".agent-team/team/notes.md", actions[".agent-team/"]["detail"])

    def test_a_rule_in_claude_md_is_reported_but_never_blocks(self):
        with open(os.path.join(self.repo, "CLAUDE.md"), "w") as f:
            f.write("# Project\n\n## Pull requests\nAlways rebase, never merge.\n\n## Branching\nOne worktree per branch.\n\n## Secrets\nNever log keys.\n")
        git(self.repo, "add", "CLAUDE.md")
        git(self.repo, "commit", "-qm", "rules")
        plan, _ = render.build_plan(EXAMPLE, self.repo)
        conflicts = {a["detail"] for a in plan.actions if a["action"] == "rule-conflict"}
        self.assertTrue(any("'## Pull requests'" in d and "'pull-requests'" in d for d in conflicts), conflicts)
        self.assertTrue(any("'## Branching'" in d and "'worktrees'" in d for d in conflicts), conflicts)   # by topic
        self.assertFalse(any("Secrets" in d for d in conflicts))
        actions, _ = run(EXAMPLE, self.repo)                                  # the write goes ahead
        self.assertTrue(os.path.exists(os.path.join(self.repo, ".agent-team/team/ROSTER.md")))
        self.assertEqual(slurp(os.path.join(self.repo, "CLAUDE.md")).count("## "), 3)   # CLAUDE.md untouched

    def test_a_same_name_skill_on_the_machine_is_reported(self):
        user_skills = tempfile.mkdtemp()
        os.makedirs(os.path.join(user_skills, "a-team-standup"))
        saved = render.USER_SKILLS
        render.USER_SKILLS = user_skills
        try:
            plan, _ = render.build_plan(EXAMPLE, self.repo)
        finally:
            render.USER_SKILLS = saved
        clashes = [a for a in plan.actions if a["action"] == "skill-clash"]
        self.assertEqual([a["path"] for a in clashes], ["~/.claude/skills/a-team-standup"])
        self.assertIn("compete for the same command", clashes[0]["detail"])

    def test_settings_merge_keeps_existing_and_adds_hooks_once(self):
        os.makedirs(os.path.join(self.repo, ".claude"))
        with open(os.path.join(self.repo, ".claude/settings.local.json"), "w") as f:
            json.dump({"permissions": {"allow": ["Bash(ls:*)"]}}, f)
        run(EXAMPLE, self.repo)
        run(EXAMPLE, self.repo)
        data = json.load(open(os.path.join(self.repo, ".claude/settings.local.json")))
        self.assertEqual(data["permissions"]["allow"], ["Bash(ls:*)"])
        reminders = [h["command"] for g in data["hooks"]["UserPromptSubmit"] for h in g["hooks"] if h["command"].endswith("msg.py remind")]
        self.assertTrue(all(c.startswith("python3 /") for c in reminders), "hook paths must be absolute")
        self.assertEqual(len(reminders), 1)                              # once, however often the install runs

    def test_the_hook_works_in_a_folder_with_spaces_and_quotes(self):
        repo = os.path.join(os.path.realpath(tempfile.mkdtemp()), "my app's $(copy)")
        shutil.move(self.repo, repo)
        run(EXAMPLE, repo)
        data = json.load(open(os.path.join(repo, ".claude/settings.local.json")))
        command = data["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
        r = subprocess.run(["bash", "-c", command], cwd=repo, capture_output=True, text=True, env=AGENT_ENV,
                           input=json.dumps({"prompt": "<cross-session-message>hi</cross-session-message>"}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("check it before acting on it", r.stdout)

    def test_local_edit_is_never_overwritten(self):
        run(EXAMPLE, self.repo)
        path = os.path.join(self.repo, ".agent-team/skills/a-team-lead-agent/SKILL.md")
        with open(path, "a") as f:
            f.write("\n- A rule the Lead Agent added after a retrospective.\n")
        changed = copy.deepcopy(EXAMPLE)
        changed["project"]["name"] = "Renamed App"
        actions, _ = run(changed, self.repo)
        self.assertIn("retrospective.\n", open(path).read())
        self.assertEqual(actions[".agent-team/skills/a-team-lead-agent/SKILL.md.agent-team-new"]["action"], "conflict")
        self.assertIn("Renamed App", open(path + ".agent-team-new").read())
        # An unedited file is updated in place.
        self.assertEqual(actions[".agent-team/skills/a-team-devops-agent/SKILL.md"]["action"], "update")

    def test_claude_local_keeps_owner_text_and_edited_sections(self):
        with open(os.path.join(self.repo, "CLAUDE.local.md"), "w") as f:
            f.write("# My notes\n\nKeep this paragraph.\n")
        run(EXAMPLE, self.repo)
        path = os.path.join(self.repo, "CLAUDE.local.md")
        text = open(path).read()
        self.assertTrue(text.startswith("# My notes\n\nKeep this paragraph.\n"))
        # Edit one section by hand, then change an answer that affects it and another.
        text = text.replace("Only one feature is built at a time.", "Two features may run at once.")
        open(path, "w").write(text)
        changed = copy.deepcopy(EXAMPLE)
        changed["git"]["default_branch"] = "trunk"
        actions, _ = run(changed, self.repo)
        after = open(path).read()
        self.assertIn("Two features may run at once.", after)          # edited section kept
        self.assertIn("`trunk`", after)                                # unedited sections updated
        self.assertEqual(actions["CLAUDE.local.md.agent-team-new"]["action"], "conflict")

    def test_roster_is_created_once(self):
        run(EXAMPLE, self.repo)
        path = os.path.join(self.repo, ".agent-team/team/ROSTER.md")
        open(path, "a").write("\n- Lead Agent note.\n")
        actions, _ = run(EXAMPLE, self.repo)
        self.assertEqual(actions[".agent-team/team/ROSTER.md"]["action"], "keep")
        self.assertIn("Lead Agent note.", open(path).read())

    def test_partial_team(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["design"] = False
        answers["design"]["tool"] = "none"
        run(answers, self.repo)
        skills = os.listdir(os.path.join(self.repo, ".agent-team/skills"))
        self.assertNotIn("a-team-design-agent", skills)
        hooks = json.load(open(os.path.join(self.repo, ".claude/settings.local.json")))["hooks"]
        self.assertEqual(list(hooks), ["UserPromptSubmit"])
        self.assertTrue(hooks["UserPromptSubmit"][0]["hooks"][0]["command"].endswith("msg.py remind"))
        text = open(os.path.join(self.repo, "CLAUDE.local.md")).read()
        self.assertNotIn("Design Agent", open(os.path.join(self.repo, ".agent-team/skills/a-team-builder-agent/SKILL.md")).read())
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_dry_run_writes_nothing(self):
        run(EXAMPLE, self.repo, dry=True)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".claude")))
        self.assertFalse(os.path.exists(os.path.join(self.repo, "CLAUDE.local.md")))

    def test_refuses_linked_worktree(self):
        wt = os.path.realpath(tempfile.mkdtemp()) + "/wt"
        git(self.repo, "worktree", "add", "-q", "-b", "feat/x", wt)
        with self.assertRaises(SystemExit):
            render.build_plan(EXAMPLE, wt)

    def test_test_repos_never_sign(self):
        """A test repo commits unsigned whatever the user's global git config says."""
        self.assertEqual(git(self.repo, "config", "commit.gpgsign").strip(), "false")
        env = dict(os.environ, GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="gpg.program", GIT_CONFIG_VALUE_0="false",
                   GIT_CONFIG_KEY_1="user.signingkey", GIT_CONFIG_VALUE_1="none")
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("a\n")
        git(self.repo, "add", "a.txt")
        r = subprocess.run(["git", "-C", self.repo, "commit", "-q", "-m", "a"], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)        # a signing program that always fails is never called


class NewRoles(unittest.TestCase):
    """The Code Review Agent, the lifecycle section and the Claude Design tool skill."""

    def setUp(self):
        self.repo = new_repo()

    def read(self, rel):
        with open(os.path.join(self.repo, rel)) as f:
            return f.read()

    def test_reviewer_gates_the_merge(self):
        run(EXAMPLE, self.repo)
        github = self.read(".agent-team/skills/a-team-devops-agent/SKILL.md")
        self.assertIn(".agent-team/team/reviews/<branch-slug>.md", github)
        self.assertIn("The file decides, not the message", github)
        reviewer = self.read(".agent-team/skills/a-team-code-review-agent/SKILL.md")
        for phrase in ("`code-review` skill at `medium`",
                       "Read `CLAUDE.local.md` before each review",   # rule-file check (no CLAUDE.md here)
                       "`## Approved plan` section of the PR description",            # full plan, not a summary
                       "**App-check evidence.**",                                     # evidence audit
                       "Re-walk a criterion in the simulator yourself only when",
                       "after two rounds with blocking findings still open",          # loop cap
                       "An approval with an empty section isn't valid",               # anti-theatre
                       "Never post them as PR comments"):
            self.assertIn(phrase, reviewer)
        builder = self.read(".agent-team/skills/a-team-builder-agent/SKILL.md")
        self.assertIn("an `## Approved plan` section", builder)
        self.assertIn(".agent-team/team/evidence/<item>/", builder)
        self.assertIn("An agent's approval isn't the user's", self.read(".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("Review stats", self.read(".agent-team/skills/a-team-retrospective/SKILL.md"))
        local = self.read("CLAUDE.local.md")
        self.assertIn("never stands in for my confirmation of a user-visible criterion", local)
        for folder in (".agent-team/team/reviews", ".agent-team/team/evidence"):
            self.assertTrue(os.path.isdir(os.path.join(self.repo, folder)), folder)

    def test_no_reviewer_means_no_review_line(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["reviewer"] = False
        run(answers, self.repo)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-team/skills/a-team-code-review-agent")))
        for rel in (".agent-team/skills/a-team-devops-agent/SKILL.md", ".agent-team/skills/a-team-builder-agent/SKILL.md", "CLAUDE.local.md",
                    ".agent-team/skills/a-team-standup/SKILL.md", ".agent-team/skills/a-team-retrospective/SKILL.md"):
            text = self.read(rel)
            for phrase in ("Reviewed:", ".agent-team/team/reviews", "Code Review Agent"):
                self.assertNotIn(phrase, text, f"{rel}: {phrase}")
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-team/team/reviews")))
        self.assertIn("closes on the Product Manager Agent's acceptance check", self.read("CLAUDE.local.md"))

    def test_design_tool_none_drops_the_design_agent(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["design"]["tool"] = "none"   # agents.design is still true
        run(answers, self.repo)
        skills = os.listdir(os.path.join(self.repo, ".agent-team/skills"))
        self.assertNotIn("a-team-design-agent", skills)
        self.assertNotIn("a-team-design-claude", skills)
        self.assertNotIn("design QA", self.read("CLAUDE.local.md"))

    def test_rejects_unknown_choices(self):
        for key, sub, bad in (("review", "level", "deep"), ("design", "tool", "figma")):
            answers = copy.deepcopy(EXAMPLE)
            answers[key][sub] = bad
            with self.assertRaises(ValueError, msg=bad):
                render.derive(answers, self.repo)

    def test_lifecycle_without_product_manager_names_the_owner(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["product_manager"] = False
        run(answers, self.repo)
        text = self.read("CLAUDE.local.md")
        self.assertIn("I checked every acceptance criterion", text)
        self.assertIn("goes to the lead as a `found` message", text)


class ReleaseManagerAgent(unittest.TestCase):
    """The DevOps Agent: off unless chosen; on the user's ask it proposes, prepares and tags a release."""

    def install(self, on):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        if on is None:
            answers["release"].pop("enabled", None)                         # not asked at all
        else:
            answers["release"]["enabled"] = on
        run(answers, repo)
        return repo

    def test_release_work_is_off_unless_chosen(self):
        for on in (None, False):
            repo = self.install(on)
            skill = slurp(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))   # the DevOps Agent, merging only
            self.assertNotIn("## A release, step by step", skill)
            self.assertFalse(os.path.exists(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/releases.py")))
            self.assertNotIn("## Releases", slurp(os.path.join(repo, "CLAUDE.local.md")))
            types = set(json.load(open(os.path.join(repo, ".agent-team/skills/a-team/messages.schema.json")))["$defs"])
            self.assertFalse({"release_request", "release_proposal", "released"} & types)

    def test_when_chosen_its_rules_and_skill_are_installed(self):
        repo = self.install(True)
        skill = slurp(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        for rule in ("Join the team as `devops`", "A release starts only when the user asks",
                     "move, delete or re-push a tag, or force-push", "submit to a store, publish, change a rollout or promote to users",
                     "`git tag -a v<X.Y.Z> <merge SHA>", "Never tag anything but that merge commit",
                     "`pubspec.yaml`", "`CHANGELOG.md`", ".agent-team/release/<version>.md"):
            self.assertIn(rule, skill)
        for rule in ("`gh release create v<X.Y.Z> --title \"<version>\" --notes-file <that file>`", "`step: recorded`",
                     "**A build-number-only commit.**", "a PR titled `build: <version>+<N>` that changes nothing else",
                     "with the exact command that repeats or resumes it"):
            self.assertIn(rule, skill)
        local = slurp(os.path.join(repo, "CLAUDE.local.md"))
        for rule in ("## Releases", "**Tags are permanent.**", "An approval covers one step",
                     "**Stores and production are mine.**", "`/a-team-devops-agent`", "**Release records.**",
                     "or from a later commit that only raises the build number"):
            self.assertIn(rule, local)
        self.assertNotIn("Jira release", local)                                  # a local board: no Jira release
        self.assertIn("| DevOps Agent |", slurp(os.path.join(repo, ".agent-team/team/ROSTER.md")))
        self.assertIn("## Releases", slurp(os.path.join(repo, ".agent-team/skills/a-team/lead-duties.md")))
        self.assertTrue(os.path.isdir(os.path.join(repo, ".agent-team/release")))
        self.assertEqual(git(repo, "status", "--porcelain"), "")

    def test_a_release_request_is_answered_by_a_proposal_and_steps_reach_the_lead(self):
        repo = self.install(True)
        tools = os.path.join(repo, ".agent-team/skills/a-team")
        team_py, msg_py = os.path.join(tools, "team.py"), os.path.join(tools, "msg.py")
        for persona, session in (("lead", "s-lead"), ("devops", "s-rm"), ("builder", "s-b1")):
            r = subprocess.run([sys.executable, team_py, "join", persona, "--session", session],
                               cwd=repo, capture_output=True, text=True, env=AGENT_ENV)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("DevOps Agent", subprocess.run([sys.executable, team_py, "members"], cwd=repo,
                                                              capture_output=True, text=True, env=AGENT_ENV).stdout)
        def new(session, *args, code=0):
            r = subprocess.run([sys.executable, msg_py, "new", *args, "--session", session],
                               cwd=repo, capture_output=True, text=True, env=AGENT_ENV)
            self.assertEqual(r.returncode, code, r.stdout + r.stderr)
            return r.stdout
        new("s-b1", "release_request", "--to", "DevOps Agent", "kind=release", "asked=a release",
            "words=ship it", code=1)                                            # only the lead starts a release
        asked = new("s-lead", "release_request", "--to", "DevOps Agent", "kind=release",
                    "asked=the next store release", "words=Let's cut a release.")
        asked_id = json.loads(asked.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        def open_for(title):
            r = subprocess.run([sys.executable, msg_py, "open", "--json", "--title", title], cwd=repo,
                               capture_output=True, text=True, env=AGENT_ENV)
            return json.loads(r.stdout)
        self.assertEqual([x["id"] for x in open_for("DevOps Agent")["asked_of_me"]], [asked_id])
        new("s-rm", "release_proposal", "--to", "Lead Agent", "--re", asked_id, "version=1.4.0+42", "kind=minor",
            "reasons=two features", 'items=["ITEM-12 Save a cart"]', "left_out=[]", "known_issues=null")
        self.assertEqual(open_for("DevOps Agent")["asked_of_me"], [])   # the proposal answers it
        self.assertEqual(open_for("Lead Agent")["waiting_on_others"], [])
        new("s-rm", "released", "--to", "Lead Agent", "version=1.4.0", "step=tagged", "platform=null",
            "detail=tag v1.4.0 at 9f8e7d6, pushed")

    def test_a_mobile_release_builds_from_the_tag_and_hotfixes_go_through_staging(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["release"]["enabled"] = True
        run(answers, repo)
        skill = slurp(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        for rule in ("Each build is its own step", "A yes names one build number and never covers the next",
                     "Build from the release tag, or from a later build-number-only commit (below), never from a branch",
                     "**Both platforms on one build number.**", "build and upload iOS, then Android",
                     "the Apple developer agreements are accepted", "`release-<version>-<platform>.log`",
                     "Every store build is a **Shorebird release**",
                     "`bundle exec fastlane ios beta`", "`bundle exec fastlane android internal`", "`fastlane/.env`",
                     "## The store checklist", "never a new version", "Patch to staging first", "Promote on a second yes",
                     "`v<X.Y.Z>-patch.<N>`", "ota_check.py v<X.Y.Z>"):
            self.assertIn(rule, skill)
        local = slurp(os.path.join(repo, "CLAUDE.local.md"))
        self.assertIn("uploaded only to test tracks (TestFlight and Play internal testing)", local)
        self.assertIn("**Both platforms, always.**", local)
        self.assertIn("reaches everyone only on my second yes", local)
        cfg = json.load(open(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/ota.json")))
        self.assertEqual(cfg["sdk_files"], [".tool-versions"])
        answers["release"]["platforms"] = []                                    # a project that doesn't ship to stores
        repo = new_repo()
        run(answers, repo)
        skill = slurp(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        self.assertNotIn("## Builds and test uploads", skill)
        self.assertNotIn("Over-the-air", skill)
        self.assertFalse(os.path.exists(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/ota_check.py")))

    def test_the_ota_check_refuses_anything_beyond_the_apps_own_code(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["release"]["enabled"] = True
        run(answers, repo)
        tool = os.path.join(repo, ".agent-team/skills/a-team-devops-agent/ota_check.py")
        def commit(path, text="x\n"):
            full = os.path.join(repo, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w") as f:
                f.write(text)
            git(repo, "add", "-f", path)
            git(repo, "commit", "-qm", f"change {path}")
        commit("lib/main.dart")
        git(repo, "tag", "-a", "v1.4.0", "-m", "1.4.0")
        commit("lib/cart.dart")
        commit("lib/android/notes.dart")                                       # a Dart folder named android is fine
        commit("assets/icon.png")
        check = lambda: subprocess.run([sys.executable, tool, "v1.4.0", "HEAD", "--json"], cwd=repo,
                                       capture_output=True, text=True)
        r = check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["eligible"])
        for path, why in (("ios/Runner/AppDelegate.swift", "native code"), ("android/app/build.gradle", "native code"),
                          ("pubspec.lock", "dependencies"), (".tool-versions", "the SDK version"),
                          ("packages/maps/android/src/Maps.kt", "a local plugin's native code")):
            commit(path)
            r = check()
            self.assertEqual(r.returncode, 3, path)
            self.assertTrue(any(x["path"] == path and why in x["why"] for x in json.loads(r.stdout)["refused"]), path)
        r = subprocess.run([sys.executable, tool, "v9.9.9", "HEAD"], cwd=repo, capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("fetch tags first", r.stderr)

    def test_the_releases_page_follows_each_release_and_its_patches(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["release"]["enabled"] = True
        run(answers, repo)
        tools = os.path.join(repo, ".agent-team/skills/a-team")
        for persona, session in (("lead", "s-lead"), ("devops", "s-rm")):
            subprocess.run([sys.executable, os.path.join(tools, "team.py"), "join", persona, "--session", session],
                           cwd=repo, capture_output=True, text=True, check=True, env=AGENT_ENV)
        def new(*args):
            r = subprocess.run([sys.executable, os.path.join(tools, "msg.py"), "new", *args, "--session", "s-rm"],
                               cwd=repo, capture_output=True, text=True, env=AGENT_ENV)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        new("release_proposal", "--to", "Lead Agent", "version=1.4.0+42", "kind=minor", "reasons=two features </script>",
            'items=["ITEM-12 Save a cart"]', 'left_out=["ITEM-15, in review"]', "known_issues=null")
        for step, plat in (("prepared", "null"), ("tagged", "null"), ("uploaded", "ios"), ("uploaded", "android"), ("promoted", "ios")):
            new("released", "--to", "Lead Agent", "version=1.4.0", f"step={step}", f"platform={plat}", f"detail={step}")
        new("released", "--to", "Lead Agent", "version=1.4.0-patch.1", "step=promoted", "platform=ios", "detail=patch 1 live")
        tool = os.path.join(repo, ".agent-team/skills/a-team-devops-agent/releases.py")
        r = subprocess.run([sys.executable, tool, "html"], cwd=repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 releases -> .agent-team/assets/releases.html", r.stdout)
        page = slurp(os.path.join(repo, ".agent-team/assets/releases.html"))
        self.assertNotIn("two features </script>", page)                    # content can't end the script
        rel = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))["releases"][0]
        self.assertEqual((rel["version"], rel["build"], rel["stage"]), ("1.4.0", "42", "uploaded"))   # Android isn't live yet
        self.assertEqual(rel["platforms"], {"ios": "promoted", "android": "uploaded"})
        self.assertEqual([p["n"] for p in rel["patches"]], [1])
        self.assertIn("assets.py link releases <link>",
                      slurp(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/SKILL.md")))


class Lanes(unittest.TestCase):
    """Each agent keeps to its lane, and warns with ⚠️ when a request needs a role that isn't there."""

    def install(self, **agents):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"].update(agents)
        if agents.get("design") is False:
            answers["design"]["tool"] = "none"
        run(answers, repo)
        tool = os.path.join(repo, ".agent-team/skills/a-team/team.py")
        team = lambda *a: subprocess.run([sys.executable, tool, *a], cwd=repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(team("join", "lead", "--session", "s-lead").returncode, 0)
        return repo, team

    def test_need_says_whether_to_start_or_add_the_role(self):
        repo, team = self.install()
        r = team("need", "designer", "--for", "a new settings screen")         # installed, not running
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout.strip(), "⚠️ Needs the Design Agent: a new settings screen. Start it with "
                         "/a-team-design-agent. Or tell me to go ahead without it, for this request only.")
        self.assertEqual(team("join", "design", "--session", "s-design").returncode, 0)
        r = team("need", "design")
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.strip().endswith("Design Agent"))
        r = team("need", "release", "--for", "ship 1.4")                       # release work isn't on
        self.assertEqual(r.returncode, 1)
        self.assertIn("release.enabled", r.stdout)
        with open(os.path.join(repo, ".agent-team/answers.json"), "w") as f:     # the install turned it on
            json.dump({"release": {"enabled": True}}, f)
        self.assertEqual(team("join", "devops", "--session", "s-devops").returncode, 0)
        self.assertEqual(team("need", "release").returncode, 0)
        self.assertEqual(team("need", "nobody").returncode, 2)
        roles = team("roles").stdout
        self.assertIn("running\t", roles)
        self.assertIn("installed, not running\tBuilder Agent\t/a-team-builder-agent", roles)
        repo, team = self.install(design=False)
        r = team("need", "design", "--for", "a new screen")                    # not installed
        self.assertIn("This team doesn't have one: add it with /agent-team update.", r.stdout)
        self.assertIn("not installed\tDesign Agent", team("roles").stdout)

    def test_every_agent_knows_its_lane_and_the_override_is_one_request(self):
        repo, _ = self.install()
        local = slurp(os.path.join(repo, "CLAUDE.local.md"))
        for rule in ("## Lanes", "Never do another role's work on your own initiative", "starting with ⚠️",
                     "it covers the one request it answers, and nothing after it",
                     "`Done without the <role>, on the operator's override: \"<my words>\"`",
                     "the next request that needs the role gets the ⚠️ warning again"):
            self.assertIn(rule, local)
        skill = lambda name: slurp(os.path.join(repo, f".agent-team/skills/a-team-{name}/SKILL.md"))
        self.assertIn("building software, or fixing it: `need builder`", skill("product-manager-agent"))
        self.assertIn("writing, shaping or prioritizing features, stories or the board: `need pm`", skill("lead-agent"))
        builder = skill("builder-agent")
        self.assertIn("creating or changing a user experience with no approved design for it: `need designer`", builder)
        self.assertIn("landing a PR: the merge, CI watch and cleanup: `need devops`", builder)
        self.assertIn("**strongly recommend** the DevOps Agent's release work", builder)
        for name in ("design-agent", "devops-agent", "code-review-agent"):
            self.assertIn("## Your lane", skill(name), name)
        self.assertIn("⚠️ Not running: <roles>", slurp(os.path.join(repo, ".agent-team/skills/a-team/lead-duties.md")))


class PmArtifacts(unittest.TestCase):
    """The PM's artifact formats: one home, rendered for each board type."""

    ARTIFACTS = ".agent-team/skills/a-team-product-manager-agent/artifacts.md"

    def render_with(self, **changes):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        for dotted, value in changes.items():
            section, key = dotted.split("__")
            answers[section][key] = value
        run(answers, repo)
        with open(os.path.join(repo, self.ARTIFACTS)) as f:
            return f.read(), repo

    def test_items_are_mock_issues_in_the_items_dir(self):
        text, repo = self.render_with()
        self.assertIn("`docs/product/items/ITEM-<n>-<slug>.md`", text)
        self.assertNotIn("Figma", text)
        self.assertIn("with an `assign` message (the item and its story file)",
                      slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md")))

    def test_no_design_agent_means_no_design_section(self):
        text, _ = self.render_with(agents__design=False)
        self.assertNotIn("**Design:**", text)
        with_design, _ = self.render_with()
        self.assertIn("**Design:**", with_design)

    def test_board_rules_and_no_github_dependency(self):
        _, repo = self.render_with()
        text = slurp(os.path.join(repo, "CLAUDE.local.md"))
        for phrase in ("mock GitHub issues", "`status:` label", "Never open a PR for a single move",
                       "`.agent-team/team/board-pending.md`", "Board check: passed", "never as `#12`"):
            self.assertIn(phrase, text)
        for dirpath, _, files in os.walk(os.path.join(repo, ".claude")):
            for name in files:
                body = slurp(os.path.join(dirpath, name))
                if name != "board.py":   # its header documents the gh equivalents
                    self.assertNotRegex(body, r"gh issue (create|edit|list|close|view)", name)
                self.assertNotIn("github-issues", body, name)

    def test_lifecycle_points_at_the_formats(self):
        _, repo = self.render_with()
        with open(os.path.join(repo, "CLAUDE.local.md")) as f:
            self.assertIn("product-manager-agent/artifacts.md", f.read())


class BoardTool(unittest.TestCase):
    """board.py: mock GitHub issues as files, and a generated, stamped board."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.tool = os.path.join(self.repo, ".agent-team/skills/a-team-product-manager-agent/board.py")
        self.board = os.path.join(self.repo, "docs/product/BOARD.md")

    def board_py(self, *args, ok=True):
        result = subprocess.run([sys.executable, self.tool, *args], cwd=self.repo, capture_output=True, text=True)
        if ok:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def item_path(self, item_id):
        folder = os.path.join(self.repo, "docs/product/items")
        return os.path.join(folder, next(n for n in os.listdir(folder) if n.startswith(item_id + "-")))

    def test_empty_project_checks_clean(self):
        self.assertIn("OK (0 items)", self.board_py("check").stdout)

    def test_create_move_close_render_check(self):
        body = os.path.join(self.repo, "body.md")
        with open(body, "w") as f:
            f.write("**Story:** As a shopper, I want to save my cart so that I can finish later.\n")
        self.assertTrue(self.board_py("create", "--type", "epic", "--title", "Checkout").stdout.startswith("ITEM-1 "))
        self.board_py("create", "--type", "story", "--title", "Save cart: for later", "--parent", "ITEM-1",
                      "--body-file", body)
        self.board_py("create", "--type", "bug", "--title", "Total is wrong")
        self.board_py("move", "ITEM-2", "in-review")
        self.board_py("edit", "ITEM-2", "--assignee", "Builder: save-cart", "--pr", "https://example.com/pr/4")
        refused = self.board_py("close", "ITEM-3", ok=False)                # a bug with no PR isn't Done on its own
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("has no PR", refused.stderr)
        self.board_py("close", "ITEM-3", "--reason", "fixed upstream, nothing to build here")
        self.assertIn("Closed without a PR: fixed upstream", slurp(self.item_path("ITEM-3")))
        self.board_py("render")
        self.assertIn("OK (3 items)", self.board_py("check").stdout)

        item = slurp(self.item_path("ITEM-2"))
        self.assertIn('title: "Save cart: for later"', item)         # a colon forces quoting
        self.assertIn("labels: [type:story, status:in-review]", item)
        self.assertIn("parent: ITEM-1", item)
        self.assertIn("As a shopper", item)                           # the body survives edits
        closed = slurp(self.item_path("ITEM-3"))
        self.assertIn("state: closed", closed)
        self.assertRegex(closed, r"closed: \d{4}-\d\d-\d\d")

        board = slurp(self.board)
        self.assertRegex(board.splitlines()[0], r"^<!-- generated by board\.py from 3 items; inputs sha256: [0-9a-f]{64}")
        self.assertIn("- ITEM-1 · epic · [Checkout](items/ITEM-1-checkout.md) · 0/1 done", board)
        self.assertIn("## In Review (1)", board)
        self.assertIn("· epic ITEM-1 · Builder: save-cart · [PR](https://example.com/pr/4)", board)
        self.assertIn("## Done (1)", board)
        self.assertEqual(self.board_py("list", "--status", "in-review").stdout.split("\t")[0], "ITEM-2")

    def test_check_catches_a_hand_edited_board(self):
        self.board_py("create", "--type", "story", "--title", "One")
        self.board_py("render")
        with open(self.board, "a") as f:
            f.write("- ITEM-9 · story · sneaked in\n")
        result = self.board_py("check", ok=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("edited by hand", result.stdout)

    def test_check_catches_labels_changed_without_render(self):
        self.board_py("create", "--type", "story", "--title", "One")
        self.board_py("render")
        path = self.item_path("ITEM-1")
        text = slurp(path).replace("status:backlog", "status:todo")
        with open(path, "w") as f:
            f.write(text)
        self.assertIn("changed since the last render", self.board_py("check", ok=False).stdout)

    def test_check_catches_malformed_items(self):
        self.board_py("create", "--type", "story", "--title", "One")
        path = self.item_path("ITEM-1")
        text = slurp(path).replace("[type:story, status:backlog]", "[type:story, status:done]")
        with open(path, "w") as f:
            f.write(text)
        self.board_py("render")
        self.assertIn("closed and status:done must go together", self.board_py("check", ok=False).stdout)

    def test_render_refuses_a_hand_written_board(self):
        os.makedirs(os.path.dirname(self.board))
        with open(self.board, "w") as f:
            f.write("# Our sprint board\n")
        result = self.board_py("render", ok=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("refusing to overwrite", result.stderr)
        self.assertEqual(slurp(self.board), "# Our sprint board\n")

    def test_the_priority_rule_names_the_decider_in_plain_english(self):
        text = slurp(os.path.join(self.repo, "CLAUDE.local.md"))
        self.assertIn("Priority is my call", text)                             # the user decides: first person
        self.assertNotIn("me's", text)
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["deciders"]["product"] = "the product lead"
        run(answers, repo)
        self.assertIn("Priority is the product lead's call", slurp(os.path.join(repo, "CLAUDE.local.md")))

    def test_priority_ranks_each_column_and_stays_optional(self):
        for title in ("First", "Second", "Third"):
            self.board_py("create", "--type", "story", "--title", title)
        self.board_py("render")
        self.assertIn("OK (3 items)", self.board_py("check").stdout)           # boards without priority check clean
        self.assertNotIn("priority:", slurp(self.item_path("ITEM-1")))          # a blank priority isn't written
        self.board_py("edit", "ITEM-3", "--priority", "1")
        self.board_py("edit", "ITEM-2", "--priority", "2")
        self.board_py("render")
        board = slurp(self.board)
        self.assertLess(board.index("ITEM-3"), board.index("ITEM-2"))
        self.assertLess(board.index("ITEM-2"), board.index("ITEM-1"))           # unranked last
        self.assertIn("· P1", board)
        for bad in ("0", "x", "-1"):
            r = self.board_py("edit", "ITEM-1", "--priority", bad, ok=False)
            self.assertNotEqual(r.returncode, 0, bad)
            self.assertIn("--priority must be a whole number", r.stderr)
        with open(self.item_path("ITEM-1"), "a") as f:
            pass
        text = slurp(self.item_path("ITEM-1")).replace("---\n", "---\npriority: x\n", 1)
        with open(self.item_path("ITEM-1"), "w") as f:
            f.write(text)
        self.assertIn("priority must be a whole number", self.board_py("check", ok=False).stdout)
        self.board_py("edit", "ITEM-1", "--priority", "")                       # an empty value clears it
        self.assertNotIn("priority:", slurp(self.item_path("ITEM-1")))
        rules = slurp(os.path.join(self.repo, "CLAUDE.local.md"))
        self.assertIn("Priority is", rules)
        self.assertIn("only once the user decides", slurp(os.path.join(self.repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md")))


    def test_epics_are_never_assigned(self):
        self.board_py("create", "--type", "epic", "--title", "Big")
        self.assertIn("never assigned", self.board_py("move", "ITEM-1", "in-progress", ok=False).stderr)


class FakeJira:
    """A Jira stand-in on localhost: just enough of the REST API for jira.py."""

    def __init__(self):
        import http.server
        import threading
        self.issues = {"APP-1": {"summary": "Save a cart", "status": "To Do", "type": "Story"},
                       "APP-2": {"summary": "Share a cart", "status": "In Progress", "type": "Story", "sprint": True}}
        self.requests, fake, self.sprint_active, self.redirect = [], self, True, None
        workflow = ["To Do", "In Progress", "In Review", "Blocked", "Done"]

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body=None):
                raw = json.dumps(body).encode() if body is not None else b""
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def handle_any(self, method):
                import base64
                import urllib.parse
                url = urllib.parse.urlparse(self.path)
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n)) if n else None
                fake.requests.append((method, url.path, body, self.headers.get("Authorization")))
                if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"pm@example.com:sekret-token").decode():
                    return self.reply(401, {"errorMessages": ["not signed in"]})
                p = url.path
                if fake.redirect:
                    self.send_response(302)
                    self.send_header("Location", fake.redirect)
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                issue = lambda k, v: {"key": k, "fields": {"summary": v["summary"], "status": {"name": v["status"]},
                                                           "issuetype": {"name": v["type"]}, "priority": None,
                                                           "parent": {"key": v["parent"]} if v.get("parent") else None,
                                                           "labels": [], "description": v.get("description")}}
                if p == "/rest/api/2/project/APP":
                    return self.reply(200, {"key": "APP", "id": "10000"})
                if p == "/rest/api/2/project/APP/statuses":
                    return self.reply(200, [{"name": "Story", "statuses": [{"name": n} for n in workflow]}])
                if p == "/rest/api/3/search/jql":
                    jql = urllib.parse.parse_qs(url.query).get("jql", [""])[0]
                    keep = (lambda v: v.get("sprint")) if "openSprints()" in jql else (lambda v: True)
                    return self.reply(200, {"issues": [issue(k, v) for k, v in sorted(fake.issues.items()) if keep(v)],
                                            "isLast": True})
                if p == "/rest/agile/1.0/board/1":
                    return self.reply(200, {"id": 1})
                if p == "/rest/agile/1.0/board/1/sprint":
                    return self.reply(200, {"values": [{"id": 7, "name": "Sprint 9"}] if fake.sprint_active else []})
                if p == "/rest/agile/1.0/backlog/issue":
                    for k in body["issues"]:
                        fake.issues[k]["sprint"] = False
                    return self.reply(204)
                if p == "/rest/agile/1.0/sprint/7/issue":
                    for k in body["issues"]:
                        fake.issues[k]["sprint"] = True
                    return self.reply(204)
                if p == "/rest/api/2/issue" and method == "POST":
                    key = f"APP-{len(fake.issues) + 1}"
                    f = body["fields"]
                    fake.issues[key] = {"summary": f["summary"], "status": "To Do", "type": f["issuetype"]["name"],
                                        "parent": (f.get("parent") or {}).get("key"), "description": f["description"]}
                    return self.reply(201, {"key": key})
                m = re.fullmatch(r"/rest/api/2/issue/(APP-\d+)(/transitions|/comment)?", p)
                if m and m.group(1) in fake.issues:
                    key, sub = m.group(1), m.group(2)
                    if sub == "/transitions" and method == "GET":
                        return self.reply(200, {"transitions": [{"id": str(31 + i), "to": {"name": n}}
                                                                for i, n in enumerate(workflow) if n != fake.issues[key]["status"]]})
                    if sub == "/transitions":
                        fake.issues[key]["status"] = workflow[int(body["transition"]["id"]) - 31]
                        return self.reply(204)
                    if sub == "/comment":
                        return self.reply(201, {"id": "1"})
                    if method == "PUT":
                        return self.reply(204)
                    return self.reply(200, issue(key, fake.issues[key]))
                if p == "/rest/api/2/issueLink":
                    return self.reply(201)
                return self.reply(404, {"errorMessages": [f"no {p}"]})

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

            def do_PUT(self):
                self.handle_any("PUT")

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class JiraBoard(unittest.TestCase):
    """board.kind jira: the PM keeps the board in a Jira project, through jira.py."""

    def setUp(self):
        self.repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["board"] = {"kind": "jira", "jira": {"project": "APP", "statuses": {"backlog": "To Do"}, "env_file": ".envrc"}}
        run(answers, self.repo)
        self.pm = os.path.join(self.repo, ".agent-team/skills/a-team-product-manager-agent")
        self.jira = FakeJira()
        self.addCleanup(self.jira.close)
        with open(os.path.join(self.repo, ".envrc"), "w") as f:              # where a project keeps its credentials
            f.write(f"export JIRA_URL={self.jira.url}\nexport JIRA_EMAIL=pm@example.com\nexport JIRA_API_TOKEN='sekret-token'\n")
        with open(os.path.join(self.repo, ".git/info/exclude"), "a") as f:
            f.write("/.envrc\n")

    def tool(self, *args, code=0):
        env = {k: v for k, v in AGENT_ENV.items() if not k.startswith("JIRA_")}
        r = subprocess.run([sys.executable, os.path.join(self.pm, "jira.py"), *args], cwd=self.repo,
                           capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertNotIn("sekret-token", r.stdout + r.stderr)                   # credentials are never printed
        return r.stdout

    def test_the_install_gives_the_pm_jira_instead_of_the_file_board(self):
        self.assertTrue(os.path.exists(os.path.join(self.pm, "jira.py")))
        self.assertFalse(os.path.exists(os.path.join(self.pm, "board.py")))
        cfg = json.load(open(os.path.join(self.pm, "jira.json")))
        self.assertEqual((cfg["key"], cfg["statuses"]["backlog"], cfg["statuses"]["todo"]), ("APP", "To Do", "To Do"))
        skill = slurp(os.path.join(self.pm, "SKILL.md"))
        self.assertIn("jira.py", skill)
        self.assertNotIn("board.py", skill)
        local = slurp(os.path.join(self.repo, "CLAUDE.local.md"))
        self.assertIn("**The board is Jira project `APP`.**", local)
        self.assertIn("never by a transition id", local)
        self.assertIn("Only the Product Manager Agent writes to Jira.", local)
        self.assertNotIn("board-pending.md", local)
        builder = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertIn("feat/<KEY>-<slug>", builder)
        self.assertNotIn("docs/product/items/", slurp(os.path.join(self.repo, ".agent-team/skills/a-team-devops-agent/SKILL.md")))
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    def test_the_tool_creates_moves_and_shows_the_board(self):
        self.assertIn("every column's status exists", self.tool("check"))
        body = os.path.join(self.repo, "story.txt")
        with open(body, "w") as f:
            f.write("h3. Story\nAs a shopper, I want to save a cart.\n")
        self.assertEqual(self.tool("create", "--type", "Subtask", "--title", "Saved list", "--body-file", body,
                                   "--parent", "APP-1").strip(), "APP-3")
        self.assertEqual(self.jira.issues["APP-3"]["parent"], "APP-1")
        self.assertIn("APP-3 -> In Review", self.tool("move", "APP-3", "in_review"))     # by column, not transition id
        self.assertEqual(self.jira.issues["APP-3"]["status"], "In Review")
        self.assertIn("no transition reaches Nowhere", self.tool("move", "APP-3", "Nowhere", code=4))
        self.tool("edit", "APP-3", "--priority", "High")
        self.tool("edit", "APP-3", "--body-file", body, "--parent", "APP-2")    # the approved story text, and its epic
        put = [b for m, p, b, _ in self.jira.requests if m == "PUT" and p.endswith("/APP-3")][-1]
        self.assertEqual((put["fields"]["description"], put["fields"]["parent"]), (open(body).read(), {"key": "APP-2"}))
        self.tool("comment", "APP-3", "--body-file", body)
        self.tool("link", "APP-1", "--blocks", "APP-2")
        link = [b for m, p, b, _ in self.jira.requests if p == "/rest/api/2/issueLink"][0]
        self.assertEqual((link["inwardIssue"]["key"], link["outwardIssue"]["key"]), ("APP-1", "APP-2"))   # the blocker is inward
        cards = json.loads(self.tool("list", "--json"))
        self.assertEqual({c["key"]: c["column"] for c in cards}, {"APP-1": "backlog", "APP-2": "in_progress", "APP-3": "in_review"})
        export = self.tool("export")
        self.assertIn("## In Review\n\n- APP-3 (Subtask): Saved list", export)
        self.assertIn("Jira is the only home of status", export)
        self.assertTrue(all(c["url"].endswith("/browse/" + c["key"]) for c in cards))

    def test_a_name_is_refused_and_a_missing_credential_is_named_not_shown(self):
        with open(os.path.join(self.repo, ".agent-team/team/names.txt"), "w") as f:
            f.write("# people to keep out of issues\nAlex Example\n")
        body = os.path.join(self.repo, "note.txt")
        with open(body, "w") as f:
            f.write("Ask alex example before shipping.\n")
        r = subprocess.run([sys.executable, os.path.join(self.pm, "jira.py"), "comment", "APP-1", "--body-file", body],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("names Alex Example", r.stderr)
        self.assertFalse(any(p.endswith("/comment") for _, p, _, _ in self.jira.requests))   # nothing reached Jira
        r = subprocess.run([sys.executable, os.path.join(self.pm, "jira.py"), "edit", "APP-1", "--body-file", body],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 3, r.stderr)                             # a description is checked too
        os.remove(os.path.join(self.repo, ".envrc"))
        r = subprocess.run([sys.executable, os.path.join(self.pm, "jira.py"), "check"], cwd=self.repo,
                           capture_output=True, text=True, env={k: v for k, v in AGENT_ENV.items() if not k.startswith("JIRA_")})
        self.assertEqual(r.returncode, 4)
        self.assertIn("set JIRA_URL, JIRA_EMAIL, JIRA_API_TOKEN", r.stderr)

    def test_the_token_goes_only_to_jira_and_only_over_https(self):
        env = {k: v for k, v in AGENT_ENV.items() if not k.startswith("JIRA_")}
        tool = [sys.executable, os.path.join(self.pm, "jira.py"), "check"]
        os.remove(os.path.join(self.repo, ".envrc"))
        env.update(JIRA_URL="http://jira.example.com", JIRA_EMAIL="pm@example.com", JIRA_API_TOKEN="sekret-token")
        r = subprocess.run(tool, cwd=self.repo, capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 4)
        self.assertIn("must start with https://", r.stderr)
        self.jira.redirect = "http://127.0.0.1:%d/elsewhere" % self.jira.server.server_address[1]
        r = subprocess.run(tool, cwd=self.repo, capture_output=True, text=True, env=dict(env, JIRA_URL=self.jira.url))
        self.assertEqual(r.returncode, 4)
        self.assertIn("HTTP 302", r.stderr)
        self.assertNotIn("/elsewhere", [p for _, p, _, _ in self.jira.requests])               # not followed

    def test_team_messages_name_items_by_their_jira_key(self):
        tools = os.path.join(self.repo, ".agent-team/skills/a-team")
        for persona, session in (("lead", "s-lead"), ("product_manager", "s-pm"), ("builder", "s-b1")):
            subprocess.run([sys.executable, os.path.join(tools, "team.py"), "join", persona, "--session", session],
                           cwd=self.repo, capture_output=True, text=True, check=True, env=AGENT_ENV)
        def new(item):
            return subprocess.run([sys.executable, os.path.join(tools, "msg.py"), "new", "assign", "--to", "Builder Agent 1",
                                   "--item", item, "story_path=https://example.atlassian.net/browse/" + item, "plan_path=null",
                                   "--session", "s-pm"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(new("APP-8").returncode, 0)                            # a Jira key is the item
        self.assertNotEqual(new("ITEM-8").returncode, 0)                       # the file board's form isn't
        schema = json.load(open(os.path.join(tools, "messages.schema.json")))
        self.assertEqual(schema["properties"]["item"]["pattern"], "^APP-[0-9]+$")
        self.assertIn("[--item APP-n]", slurp(os.path.join(tools, "SKILL.md")))

    def test_backlog_can_be_to_do_in_no_sprint(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["board"] = {"kind": "jira", "jira": {"project": "APP", "statuses": {"backlog": "Backlog"},
                                                     "env_file": ".envrc", "backlog": "no_sprint", "board_id": 1}}
        run(answers, self.repo)                                                 # re-render over the setUp install
        cfg = json.load(open(os.path.join(self.pm, "jira.json")))
        self.assertEqual((cfg["backlog"], cfg["board_id"], cfg["statuses"]["backlog"]), ("no_sprint", 1, "To Do"))
        self.assertIn("told apart by the sprint", slurp(os.path.join(self.repo, "CLAUDE.local.md")))
        self.assertIn("the active sprint is Sprint 9", self.tool("check"))     # no Backlog status needed
        self.jira.issues.update({"APP-3": {"summary": "Saved carts", "status": "In Progress", "type": "Epic"},
                                 "APP-4": {"summary": "Remember a cart", "status": "To Do", "type": "Story", "parent": "APP-3"}})
        cols = lambda: {c["key"]: c["column"] for c in json.loads(self.tool("list", "--json"))}
        self.assertEqual(cols()["APP-1"], "backlog")                             # To Do, in no sprint
        self.assertIn("APP-1 -> To Do (To Do, in Sprint 9)", self.tool("move", "APP-1", "todo"))
        self.assertTrue(self.jira.issues["APP-1"]["sprint"])
        self.assertEqual(cols()["APP-1"], "todo")
        self.assertIn("APP-1 -> Backlog (To Do, in no sprint)", self.tool("move", "APP-1", "backlog"))
        self.assertFalse(self.jira.issues["APP-1"]["sprint"])
        self.jira.sprint_active = False                                         # no sprint: nothing can be To Do
        self.assertIn("no active sprint", self.tool("move", "APP-1", "todo", code=4))
        with self.assertRaises(ValueError):
            answers["board"]["jira"]["board_id"] = None
            render.build_plan(answers, new_repo())


    def test_a_local_board_is_unchanged(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        pm = os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent")
        self.assertTrue(os.path.exists(os.path.join(pm, "board.py")))
        self.assertFalse(os.path.exists(os.path.join(pm, "jira.py")))
        self.assertNotIn("Jira", slurp(os.path.join(repo, "CLAUDE.local.md")))
        self.assertEqual(json.load(open(os.path.join(repo, ".agent-team/skills/a-team/messages.schema.json")))
                         ["properties"]["item"]["pattern"], "^ITEM-[0-9]+$")
        with self.assertRaises(ValueError):
            answers = copy.deepcopy(EXAMPLE)
            answers["board"] = {"kind": "jira", "jira": {"project": None}}
            render.build_plan(answers, new_repo())


class DevicesAndAppChecks(unittest.TestCase):
    """Rules learned from running the team: devices, app checks, titles, reloads, provenance."""

    def render_with(self, platforms):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["qa"]["platforms"] = platforms
        run(answers, repo)
        return repo

    def test_app_check_follows_the_platforms(self):
        repo = self.render_with(["ios", "web"])
        text = slurp(os.path.join(repo, "CLAUDE.local.md"))
        self.assertIn("Never touch my physical devices", text)
        self.assertIn("(iOS and web)", text)
        self.assertIn("attach the panel first", text)
        self.assertNotIn("Android emulator", text)
        self.assertIn('"simulator pass"', text)
        self.assertIn("run the app check before the PR", slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md")))

    def test_no_platforms_still_fences_devices(self):
        repo = self.render_with([])
        text = slurp(os.path.join(repo, "CLAUDE.local.md"))
        self.assertIn("Never touch my physical devices", text)
        self.assertIn("No app check is set up", text)

    def test_rejects_unknown_platform(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["qa"]["platforms"] = ["windows-phone"]
        with self.assertRaises(ValueError):
            render.derive(answers, "/tmp/example")

    def test_protocol_rules(self):
        repo = self.render_with(["android"])
        local = slurp(os.path.join(repo, "CLAUDE.local.md"))
        for phrase in ("Never call the plan-mode tool", "Keep your session title fixed", "Decisions come with a recommendation",
                       "Reply with a `reloaded` message", "names the `main` SHA"):
            self.assertIn(phrase, local)
        builder = slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertIn("the numbered title the team gave you (`<repo> · Builder Agent N`)", builder)
        self.assertIn("confirm it with `pwd`", builder)
        self.assertIn("Second-hand isn't enough", slurp(os.path.join(repo, ".agent-team/skills/a-team-standup/SKILL.md")))
        self.assertIn("`skill_rev`", slurp(os.path.join(repo, ".agent-team/skills/a-team-standup/SKILL.md")))


class NamesAndReporting(unittest.TestCase):
    """No personal names; deciders are roles; the Lead reports in two modes."""

    def setUp(self):
        self.repo = new_repo()   # git user.name is "Alex"
        run(EXAMPLE, self.repo)

    def test_no_personal_name_reaches_any_file(self):
        for dirpath, _, files in os.walk(self.repo):
            if "/.git" in dirpath:
                continue
            for name in files:
                self.assertNotRegex(slurp(os.path.join(dirpath, name)), r"\bAlex\b", name)

    def test_deciders_are_roles_and_local_rules_speak_in_first_person(self):
        local = slurp(os.path.join(self.repo, "CLAUDE.local.md"))
        self.assertIn("Product decisions belong to me, and design decisions to the designer", local)
        self.assertIn("it's been approved as ready by me", local)
        self.assertNotIn("the user", local.split("<!-- agent-team:begin stop-and-ask -->")[1].split("<!-- agent-team:end")[0])
        pm = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md"))
        self.assertIn("The order is set by the user.", pm)
        design = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-design-agent/SKILL.md"))
        self.assertIn("the designer", design)

    def test_no_sentence_starts_with_a_lowercase_role(self):
        for dirpath, _, files in os.walk(os.path.join(self.repo, ".claude")):
            for name in files:
                if name.endswith(".md"):
                    text = slurp(os.path.join(dirpath, name))
                    self.assertNotRegex(text, r"(?m)([.!?] |^)(the user|the designer) (?!flow)", name)

    def test_lead_reports_in_two_modes_with_stable_decisions(self):
        lead = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        for phrase in ("**Status update:**", "**Conversation:**", "**Done:**", "**In progress:**", "**Decisions:**",
                       "Every decision carries a recommendation", "(D1, D2, …)", "`.agent-team/team/inbox.md`",
                       "a blanket \"as recommended\" doesn't cover it", "Your action in <agent>'s session",
                       "Evidence stays one question away"):
            self.assertIn(phrase, lead)
        self.assertIn('Give the user one Status update', slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md")))

    def test_shipped_note_names_pr_and_verification(self):
        pm = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md"))
        self.assertIn("send the lead a `shipped` message: the PR, how it was verified, and one plain sentence", pm)
        schema = json.load(open(os.path.join(self.repo, ".agent-team/skills/a-team/messages.schema.json")))
        self.assertEqual(schema["$defs"]["shipped"]["required"], ["pr", "how_verified", "user_change"])


class PmPersona(unittest.TestCase):
    """The PM is a strong advisor: it takes positions and defends them, but never decides."""

    def test_persona_and_advising_rules(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        pm = slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md"))
        for phrase in ("## Who you are", "Senior Product Manager", "## How you advise", "not a yes person",
                       "**Take a position.**", "**Push back.**", "**Defend your position.**",
                       "**Change your mind on evidence.**", "**Never act on your own.**", "## Product research",
                       "Cite every source", "Decisions belong to the user.", "**Batch the small calls.**",
                       "A stop-and-ask item never goes in a batch"):
            self.assertIn(phrase, pm)
        artifacts = slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/artifacts.md"))
        self.assertNotIn("## How to work", artifacts)       # persona has one home: the skill
        self.assertIn("## User story", artifacts)
        self.assertIn("**Spec entry:**", artifacts)          # the example has docs/SPEC.md
        self.assertIn("the story never restates it", artifacts)

    def test_no_spec_means_no_spec_entry_field(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["docs"]["spec"] = "none"
        run(answers, repo)
        self.assertNotIn("**Spec entry:**", slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/artifacts.md")))


class DesignSystemSource(unittest.TestCase):
    """Claude Design as the source of truth: a pinned copy, pulled on a quiet spell."""

    def render_with(self, **design):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["design"].update(design)
        run(answers, repo)
        return repo

    def test_claude_design_source_installs_the_pull_flow(self):
        repo = self.render_with(system_source="claude-design", pull_quiet_minutes=15)
        tool = slurp(os.path.join(repo, ".agent-team/skills/a-team-design-claude/SKILL.md"))
        for phrase in ("## Pulling the design system", "15 minutes with no republish", "`design-system/PULL.json`",
                       "ArtifactComments tool to watch", "value changes: no", "never from the live system"):
            self.assertIn(phrase, tool)
        self.assertNotIn("## Design-system sync", tool)
        self.assertTrue(os.access(os.path.join(repo, ".agent-team/skills/a-team-design-claude/ds_tool.py"), os.X_OK))
        design = slurp(os.path.join(repo, ".agent-team/skills/a-team-design-agent/SKILL.md"))
        self.assertIn("design system: repo <fingerprint>, published <fingerprint>, current|behind", design)
        self.assertIn("pinned copy in `design-system/`", slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md")))

    def test_repo_source_keeps_the_push_flow(self):
        repo = self.render_with(system_source="repo", tokens_source="design/tokens.json")
        tool = slurp(os.path.join(repo, ".agent-team/skills/a-team-design-claude/SKILL.md"))
        self.assertIn("## Design-system sync", tool)
        self.assertNotIn("## Pulling the design system", tool)
        self.assertFalse(os.path.exists(os.path.join(repo, ".agent-team/skills/a-team-design-claude/ds_tool.py")))

    def test_rejects_unknown_source(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["design"]["system_source"] = "figma"
        with self.assertRaises(ValueError):
            render.derive(answers, "/tmp/example")


class DsTool(unittest.TestCase):
    """ds_tool.py: fingerprints and token diffs over plain folders."""

    TOOL = os.path.join(SKILL, "templates", "skills", "design-claude", "ds_tool.py")

    def make(self, tokens, files=None):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "tokens.json"), "w") as f:
            json.dump(tokens, f)
        for rel, text in (files or {}).items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)) or d, exist_ok=True)
            with open(os.path.join(d, rel), "w") as f:
                f.write(text)
        return d

    def tool(self, *args):
        return subprocess.run([sys.executable, self.TOOL, *args], capture_output=True, text=True, check=True).stdout

    TOKENS = {"color": {"tokens": [{"name": "ink", "value": "#111111", "usage": "Text."},
                                   {"name": "paper", "value": "#ffffff", "usage": "Page."}]}}

    def test_prose_only_change_keeps_the_values_fingerprint(self):
        old = self.make(self.TOKENS, {"README.md": "Old words.\n", "components/Button/preview.html": "<b>x</b>"})
        reworded = copy.deepcopy(self.TOKENS)
        reworded["color"]["tokens"][0]["usage"] = "Body text."     # a description, not a value
        new = self.make(reworded, {"README.md": "New words.\n", "components/Button/preview.html": "<b>x</b>"})
        a, b = json.loads(self.tool("fingerprint", old)), json.loads(self.tool("fingerprint", new))
        self.assertNotEqual(a["all"], b["all"])        # the copy is behind...
        self.assertEqual(a["values"], b["values"])     # ...but nothing a build uses changed
        self.assertTrue(self.tool("diff", old, new).rstrip().endswith("value changes: no"))

    def test_value_changes_are_listed_token_by_token(self):
        old = self.make(self.TOKENS)
        changed = copy.deepcopy(self.TOKENS)
        changed["color"]["tokens"][0]["value"] = "#222222"
        changed["color"]["tokens"].append({"name": "accent", "value": "#ff6600"})
        new = self.make(changed, {"components/Card/preview.html": "<div/>"})
        out = self.tool("diff", old, new)
        self.assertIn("- changed `color.tokens[ink].value`: `#111111` -> `#222222`", out)
        self.assertIn("- added `color.tokens[accent].value`: `#ff6600`", out)
        self.assertIn("- added: `components/Card/preview.html`", out)
        self.assertTrue(out.rstrip().endswith("value changes: yes"))

    def test_reordering_tokens_is_not_a_change(self):
        old = self.make(self.TOKENS)
        flipped = copy.deepcopy(self.TOKENS)
        flipped["color"]["tokens"].reverse()
        new = self.make(flipped)
        self.assertIn("No token values changed.", self.tool("diff", old, new))


class RenderedRules(unittest.TestCase):
    """Rules that must reach each rendered file."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)

    def read(self, rel):
        return slurp(os.path.join(self.repo, rel))

    def test_rules_render_where_they_belong(self):
        expect = {
            ".agent-team/skills/a-team/lead-duties.md": ["**Batch persona changes.**", "never mid-task"],
            "CLAUDE.local.md": ["accepted on a simulator pass, not on a device",
                                "Walk every screen the plan names"],
            ".agent-team/skills/a-team-devops-agent/SKILL.md": ["**You release the holds.**", "git diff --name-only origin/main...<branch>",
                                                     "report pending cleanup as a count only"],
            ".agent-team/skills/a-team-builder-agent/SKILL.md": ["**Review in 5 lines**", "Never check out or detach anything in the main checkout",
                                                      "planned evidence on each platform (iOS and Android), or N/A with the reason"],
            ".agent-team/skills/a-team-code-review-agent/SKILL.md": ["**A failing test outside the diff** doesn't block",
                                                       "under about 50 lines, you may skip it",
                                                       "Never skip it when the change touches a stop-and-ask area"],
            ".agent-team/skills/a-team-design-claude/SKILL.md": ["**Contrast:**", "the first one included", "checkout --detach"],
            ".agent-team/skills/a-team-design-agent/SKILL.md": ["## How you advise", "not a yes person", "**Batch the small calls.**",
                                                     "factual question about an approved design"],
            ".agent-team/skills/a-team-product-manager-agent/SKILL.md": ["**Multi-step efforts**", "`Plan: <path>`",
                                                              "A wording change across the whole board"],
            ".agent-team/team/ROSTER.md": ["keeps the original text unchanged"],
        }
        for rel, phrases in expect.items():
            text = self.read(rel)
            for phrase in phrases:
                self.assertIn(phrase, text, f"{rel}: {phrase}")


class Contrast(unittest.TestCase):
    TOOL = os.path.join(SKILL, "templates", "skills", "design-claude", "ds_tool.py")

    def test_wcag_ratios_per_theme(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "tokens.json"), "w") as f:
            json.dump({"color": {"themes": [{"id": "light"}, {"id": "dark"}], "tokens": [
                {"name": "ink", "value": {"light": "#000", "dark": "#ffffff"}},
                {"name": "paper", "value": {"light": "#fff", "dark": "rgb(0 0 0)"}},
                {"name": "muted", "value": "#777777"},
                {"name": "link", "value": "{ink}"}]}}, f)
        out = subprocess.run([sys.executable, self.TOOL, "contrast", d, "ink", "paper", "muted", "paper",
                              "link", "paper", "nope", "paper"], capture_output=True, text=True, check=True).stdout
        self.assertIn("| `ink` | `paper` | dark | 21.00:1 | pass | pass |", out)
        self.assertIn("| `muted` | `paper` | light | 4.48:1 | FAIL | pass |", out)   # the classic near miss
        self.assertIn("| `link` | `paper` | light | 21.00:1 |", out)                  # alias resolved
        self.assertIn("can't read `nope`", out)                                     # never guessed


class Retrofit(unittest.TestCase):
    """A first install into a project that already has its own agent setup."""

    OWN = "# My rules\n\n## Pull requests\nUse merge commits, never squash.\n\n## Secrets\nNever log API keys.\n"

    def setUp(self):
        self.repo = new_repo()
        with open(os.path.join(self.repo, "CLAUDE.local.md"), "w") as f:
            f.write(self.OWN)
        os.makedirs(os.path.join(self.repo, ".claude/skills/a-team-lead-agent"))   # a real folder where the link goes
        with open(os.path.join(self.repo, ".claude/skills/a-team-lead-agent/SKILL.md"), "w") as f:
            f.write("my own lead\n")
        self.answers = os.path.join(tempfile.mkdtemp(), "answers.json")
        with open(self.answers, "w") as f:
            json.dump(EXAMPLE, f)

    def render(self, *flags):
        from contextlib import redirect_stdout, redirect_stderr
        import io
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = render.main(["--answers", self.answers, "--target", self.repo, *flags])
        return code, out.getvalue(), err.getvalue()

    def test_the_dry_run_flags_a_retrofit_and_each_duplicate(self):
        code, out, _ = self.render("--dry-run")
        self.assertIn("retrofit", out)
        self.assertIn("backup", out)
        self.assertIn("your '## Pull requests' (\"Use merge commits, never squash.\")", out)
        self.assertIn("framework's 'pull-requests' section", out)
        self.assertNotIn("Secrets'", out)                                    # no framework section covers it
        self.assertIn("----- CLAUDE.local.md", out)                         # sections always shown in a retrofit

    def test_a_write_with_duplicates_left_is_refused(self):
        code, _, err = self.render()
        self.assertEqual(code, 3)
        self.assertIn("duplicate heading", err)
        self.assertEqual(slurp(os.path.join(self.repo, "CLAUDE.local.md")), self.OWN)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-team/state.json")))

    def test_once_resolved_it_backs_up_keeps_the_projects_text_and_writes_beside_its_skill(self):
        with open(os.path.join(self.repo, "CLAUDE.local.md"), "w") as f:      # the user gave the rule one home
            f.write("# My rules\n\n## Secrets\nNever log API keys.\n")
        code, out, _ = self.render()
        self.assertEqual(code, 1)                                            # the lead skill is a conflict
        backups = os.listdir(os.path.join(self.repo, ".agent-team/backup"))
        self.assertEqual(len(backups), 1)
        saved = os.path.join(self.repo, ".agent-team/backup", backups[0])
        self.assertIn("## Secrets", slurp(os.path.join(saved, "CLAUDE.local.md")))
        self.assertEqual(slurp(os.path.join(saved, ".claude/skills/a-team-lead-agent/SKILL.md")), "my own lead\n")
        text = slurp(os.path.join(self.repo, "CLAUDE.local.md"))
        self.assertTrue(text.startswith("# My rules\n\n## Secrets\nNever log API keys.\n"))
        self.assertIn("<!-- agent-team:begin pull-requests -->", text)
        own = os.path.join(self.repo, ".claude/skills/a-team-lead-agent")
        self.assertEqual(slurp(os.path.join(own, "SKILL.md")), "my own lead\n")     # the project's folder is untouched
        self.assertTrue(os.path.islink(own + ".agent-team-new"))                        # the skill is linked beside it
        self.assertTrue(os.path.exists(os.path.join(self.repo, ".agent-team/skills/a-team-lead-agent/SKILL.md")))
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        code, out, _ = self.render("--dry-run")                              # a re-run is an update, not a retrofit
        self.assertNotIn("retrofit", out)
        self.assertNotIn("duplicate", out)

    def test_the_same_rule_under_another_heading_is_a_likely_overlap_that_never_blocks(self):
        with open(os.path.join(self.repo, "CLAUDE.local.md"), "w") as f:
            f.write("# My rules\n\n## Branching\nAlways work in a worktree under ../wt.\n\n## Secrets\nNever log API keys.\n")
        code, out, _ = self.render("--dry-run")
        self.assertIn("your '## Branching' (\"Always work in a worktree under ../wt.\") may cover the same rule as the "
                      "framework's 'worktrees' section", out)
        self.assertNotIn("your '## Secrets'", out)
        self.assertNotIn("duplicate", out.split("-----")[0])
        code, _, _ = self.render()                                            # an overlap alone doesn't block
        self.assertEqual(code, 1)                                            # only the lead skill's conflict
        self.assertIn("## Branching", slurp(os.path.join(self.repo, "CLAUDE.local.md")))

    def test_a_single_word_in_the_text_names_no_section(self):
        with open(os.path.join(self.repo, "CLAUDE.local.md"), "w") as f:
            f.write("# My rules\n\n## Odds and ends\nThe old worktree folder is archived.\n\n## Coffee\nThe good beans are on the left.\n")
        plan, _ = render.build_plan(EXAMPLE, self.repo)
        found = [a["detail"] for a in plan.actions if a["action"] == "overlap"]
        self.assertEqual(len(found), 1, found)
        self.assertIn("your '## Odds and ends'", found[0])
        self.assertIn("possible overlap", found[0])

    def test_every_section_names_its_topic(self):
        manifest = json.loads(slurp(os.path.join(SKILL, "templates", "manifest.json")))
        for sec in manifest["claude_local"]["sections"]:
            self.assertTrue(sec.get("keywords"), sec["id"])

    def test_no_two_manifest_entries_write_the_same_file(self):
        manifest = json.loads(slurp(os.path.join(SKILL, "templates", "manifest.json")))
        outs = [e["out"] for key in ("files", "copy") for e in manifest[key]]
        self.assertEqual(sorted(o for o in set(outs) if outs.count(o) > 1), [])

    def test_a_fresh_install_is_not_a_retrofit(self):
        fresh = new_repo()
        plan, _ = render.build_plan(EXAMPLE, fresh)
        self.assertFalse(plan.retrofit)


class TeamTool(unittest.TestCase):
    """team.py: one team, explicit membership, one of each, and lead duties."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.tool = os.path.join(self.repo, ".agent-team/skills/a-team/team.py")

    def team(self, *args):
        r = subprocess.run([sys.executable, self.tool, *args], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        return r.returncode, r.stdout, r.stderr

    def join(self, persona, session, *extra):
        code, out, err = self.team("join", persona, "--session", session, *extra)
        return code, (json.loads(out) if code == 0 else err)

    def test_a_lead_rejoining_its_old_seat_keeps_lead_duties(self):
        for persona in ("lead",):
            repo = new_repo()
            run(EXAMPLE, repo)
            tool = os.path.join(repo, ".agent-team/skills/a-team/team.py")
            team = lambda *a: subprocess.run([sys.executable, tool, *a], cwd=repo, capture_output=True, text=True, env=AGENT_ENV)
            self.assertEqual(team("join", persona, "--session", "s-old", "--ref", "c1013f").returncode, 0)
            self.assertEqual(team("leave", "--session", "s-old").returncode, 0)
            r = team("join", persona, "--session", "s-new", "--ref", "c1013f")     # a restart: a new id, the same ref
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("rejoined your old seat", r.stdout)
            self.assertEqual(team("lead").returncode, 0, persona)               # someone holds lead duties
            r = team("join", "builder", "--session", "s-b1")
            self.assertEqual(r.returncode, 0, persona + ": " + r.stderr)        # so others can join

    def record(self):
        with open(os.path.join(self.repo, ".agent-team/team/team.json")) as f:
            return json.load(f)                                  # always valid JSON

    def test_only_the_lead_agent_can_start_the_team(self):
        for persona in ("design", "product_manager"):
            code, err = self.join(persona, "s-" + persona)
            self.assertEqual(code, 3)
            self.assertIn("Start the Lead Agent first (/a-team-lead-agent)", err)
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".agent-team/team/team.json")))
        code, out = self.join("lead", "s-lead")
        self.assertEqual(code, 0)
        self.assertRegex(out["team_id"], r"^team-[0-9a-f]{8}$")
        self.assertTrue(out["lead"].endswith(" · Lead Agent"))
        self.assertTrue(out["lead"].startswith(os.path.basename(self.repo)))  # titles carry the project

    def test_one_of_each_and_numbered_builders(self):
        self.join("lead", "s-lead")
        code, err = self.join("lead", "s-lead-2")
        self.assertEqual(code, 4)
        self.assertIn("is already held by", err)
        titles = [self.join("builder", f"s-b{i}")[1]["title"].split(" · ")[-1] for i in (1, 2, 3)]
        self.assertEqual(titles, ["Builder Agent 1", "Builder Agent 2", "Builder Agent 3"])
        self.team("leave", "--session", "s-b2")
        self.assertTrue(self.join("builder", "s-b4")[1]["title"].endswith("Builder Agent 2"))   # the free slot is reused
        self.assertEqual(self.join("lead", "s-lead")[1]["events"], ["already a member"])  # rejoin is harmless

    def test_version_compares_the_install_with_the_framework(self):
        code, out, _ = self.team("version")
        report = json.loads(out)
        version = slurp(os.path.join(SKILL, "VERSION")).strip()
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual((code, report["installed"], report["available"], report["current"], report["missing"]),
                         (0, version, version, True, []))                   # the installer recorded its version
        state_file = os.path.join(self.repo, ".agent-team/state.json")
        state = json.load(open(state_file))
        state["framework"]["version"] = "0.9.0"                             # an older install
        with open(state_file, "w") as f:
            json.dump(state, f)
        code, out, _ = self.team("version")
        report = json.loads(out)
        self.assertEqual((code, report["current"]), (1, False))
        self.assertEqual(report["missing"][0]["version"], version)
        self.assertTrue(report["missing"][0]["changes"])                   # each with its changelog entries
        self.assertEqual(state["framework"]["root"], os.path.realpath(ROOT))  # the framework repo itself
        state["framework"]["root"] = os.path.join(self.repo, ".claude")    # a root recorded through the skill link
        with open(state_file, "w") as f:
            json.dump(state, f)
        link = os.path.join(self.repo, ".claude/skills/agent-team")
        if not os.path.exists(link):
            os.symlink(SKILL, link)
        self.assertEqual(json.loads(self.team("version")[1])["available"], version)   # found through the link
        del state["framework"]                                              # an install from before versions
        with open(state_file, "w") as f:
            json.dump(state, f)
        report = json.loads(self.team("version")[1])
        self.assertEqual((report["installed"], report["current"]), (None, False))
        standup = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("Run `team.py version`. Open the Status update's Done with one line", standup)

    def test_the_changelog_heads_with_the_current_version(self):
        version = slurp(os.path.join(SKILL, "VERSION")).strip()
        changelog = slurp(os.path.join(os.path.dirname(os.path.dirname(SKILL)), "CHANGELOG.md"))
        newest = re.search(r"^## (\S+)", changelog, re.M).group(1)
        self.assertEqual(newest, version, "bump skill/agent-team/VERSION and head the changelog with it")

    def test_unannounced_waits_out_the_join_grace(self):
        self.join("lead", "s-lead")
        builder = self.join("builder", "s-b1")[1]["title"]
        github = self.join("devops", "s-gh")[1]["title"]
        joined = {m["title"]: m["joined"] for m in self.record()["members"]}
        with open(os.path.join(self.repo, ".agent-team/team/messages.jsonl"), "a") as f:
            f.write(json.dumps({"logged": joined[builder], "direction": "sent",
                                "msg": {"type": "join", "from": builder, "sent": joined[builder]}}) + "\n")
        code, out, _ = self.team("unannounced")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {"unannounced": [], "undelivered": [], "unchecked": [], "pending": [builder, github]})
        code, out, _ = self.team("unannounced", "--grace", "-1")                          # the grace has passed
        self.assertEqual(json.loads(out), {"unannounced": [github], "undelivered": [], "unchecked": [builder], "pending": []})
        with open(os.path.join(self.repo, ".agent-team/team/messages.jsonl"), "a") as f:
            f.write(json.dumps({"logged": joined[builder], "direction": "received",
                                "msg": {"type": "join", "from": builder, "sent": joined[builder]}}) + "\n")
        code, out, _ = self.team("unannounced", "--grace", "-1")                          # received: announced
        self.assertEqual(json.loads(out), {"unannounced": [github], "undelivered": [], "unchecked": [], "pending": []})

    def test_any_message_received_since_joining_counts_as_announced(self):
        self.join("lead", "s-lead")
        title = self.join("devops", "s-devops")[1]["title"]
        joined = {m["title"]: m["joined"] for m in self.record()["members"]}[title]
        with open(os.path.join(self.repo, ".agent-team/team/messages.jsonl"), "a") as f:   # its join never arrived
            f.write(json.dumps({"logged": joined, "direction": "sent", "msg": {"type": "join", "from": title, "sent": joined}}) + "\n")
        self.assertEqual(json.loads(self.team("unannounced", "--grace", "-1")[1])["unchecked"], [title])
        with open(os.path.join(self.repo, ".agent-team/team/messages.jsonl"), "a") as f:   # but it has spoken since
            f.write(json.dumps({"logged": joined, "direction": "received", "msg": {"type": "reloaded", "from": title, "sent": joined}}) + "\n")
        self.assertEqual(json.loads(self.team("unannounced", "--grace", "-1")[1]),
                         {"unannounced": [], "undelivered": [], "unchecked": [], "pending": []})

    def test_a_lead_that_logs_no_receipts_shows_its_joins_as_unchecked(self):
        lead = self.join("lead", "s-lead")[1]["title"]
        builder = self.join("builder", "s-b1")[1]["title"]
        pm = self.join("product_manager", "s-pm")[1]["title"]
        joined = {m["title"]: m["joined"] for m in self.record()["members"]}
        log = os.path.join(self.repo, ".agent-team/team/messages.jsonl")
        with open(log, "a") as f:                                           # both joins sent, neither checked
            for who in (builder, pm):
                f.write(json.dumps({"logged": joined[who], "direction": "sent",
                                    "msg": {"type": "join", "from": who, "to": lead, "sent": joined[who]}}) + "\n")
        out = json.loads(self.team("unannounced", "--grace", "-1")[1])
        self.assertEqual((out["unchecked"], out["undelivered"]), ([builder, pm], []))
        with open(log, "a") as f:                                           # the lead checks the PM's join
            f.write(json.dumps({"logged": joined[pm], "direction": "received",
                                "msg": {"type": "join", "from": pm, "to": lead, "sent": joined[pm]}}) + "\n")
        out = json.loads(self.team("unannounced", "--grace", "-1")[1])
        self.assertEqual((out["unchecked"], out["undelivered"]), ([], [builder]))   # the lead checks; this one never arrived
        standup = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("so you haven't been running `msg.py check`", standup)

    def test_pause_lives_in_the_team_record(self):
        self.join("lead", "s-lead")
        self.assertEqual(self.team("paused")[0], 1)
        self.assertEqual(self.team("pause")[0], 2)                                     # a reason is required
        code, out, _ = self.team("pause", "the user is away until Monday")
        self.assertEqual(code, 0)
        self.assertEqual(self.record()["paused"]["reason"], "the user is away until Monday")
        code, out, _ = self.team("paused")
        self.assertEqual(code, 0)
        self.assertIn("the user is away until Monday", out)
        self.team("resume")
        self.assertNotIn("paused", self.record())
        duties = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        self.assertIn("never as prose in the inbox", duties)
        self.assertIn("If `team.py paused` says the team is paused", slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md")))

    def test_a_reload_rechecks_the_title_and_the_mode(self):
        team = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("re-check what Joining checks, since a resumed session never ran it", team)

    def test_the_standup_batches_joins_and_waits_for_join_messages(self):
        standup = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("run `team.py unannounced`", standup)
        self.assertIn("Wait for it, and send nothing yet.", standup)
        self.assertIn("never reached you, so don't assume delivery", standup)
        self.assertIn("Run one standup for all of them, and give one Status update.", standup)
        self.assertIn("make it one decision covering all of them", standup)
        self.assertIn("referred to by its ID, not listed again in full", standup)
        self.assertIn("send each joiner it covers its own `relay`", standup)

    def test_only_the_lead_agent_holds_lead_duties(self):
        team_id = self.join("lead", "s-lead")[1]["team_id"]
        self.assertEqual(self.join("product_manager", "s-pm")[0], 0)
        code, out, _ = self.team("mark-gone", "Lead Agent")              # a plain title still works
        self.assertIn("no Lead Agent is on the team now", json.loads(out)["events"][0])
        self.assertEqual(self.team("lead")[0], 1)                         # the PM doesn't take over
        code, err = self.join("builder", "s-b1")
        self.assertEqual(code, 3)
        self.assertIn("Start the Lead Agent first", err)
        # A replacement Lead can join once the old one is gone, and takes the duties.
        self.assertTrue(self.join("lead", "s-lead-2")[1]["lead"].endswith("Lead Agent"))
        self.assertEqual(self.record()["team_id"], team_id)               # the team outlives any one Lead
        record = self.record()                                             # a record that names the PM as lead
        record["lead"] = next(m["session"] for m in record["members"] if m["persona"] == "product_manager")
        with open(os.path.join(self.repo, ".agent-team/team/team.json"), "w") as f:
            json.dump(record, f)
        self.assertEqual(self.team("lead")[0], 1)

    def test_no_lead_blocks_new_members(self):
        self.join("lead", "s-lead")
        self.team("leave", "--session", "s-lead")                 # no PM to pass duties to
        self.assertEqual(self.team("lead")[0], 1)
        self.assertEqual(self.join("reviewer", "s-rev")[0], 3)

    def test_rejoining_with_a_new_item_updates_it(self):
        self.join("lead", "s-lead")
        self.join("builder", "s-b1", "--item", "ITEM-1")
        out = self.join("builder", "s-b1", "--item", "ITEM-2")[1]
        self.assertIn("item ITEM-1 -> ITEM-2", out["events"])
        self.assertEqual([m["item"] for m in self.record()["members"] if m["persona"] == "builder"], ["ITEM-2"])

    def test_restart_frees_only_seats_not_heard_from_after_a_standup_round(self):
        self.join("lead", "s-lead", "--ref", "aaaaaa")
        team_id = self.record()["team_id"]
        self.join("product_manager", "s-pm", "--ref", "bbbbbb")
        builder = self.join("builder", "s-b1", "--ref", "cccccc")[1]["title"]
        self.join("design", "s-design", "--ref", "eeeeee")
        out = json.loads(self.team("restart", "--live", "bbbbbb dddddd")[1])     # only the PM's ref is unchanged
        self.assertEqual(out["marked_gone"], [])                                  # first run marks nobody
        self.assertEqual([t.split(" · ")[-1] for t in out["pending"]], ["Lead Agent", "Builder Agent 1", "Design Agent"])
        with open(os.path.join(self.repo, ".agent-team/team/messages.jsonl"), "a") as f:   # the builder resumed and spoke
            f.write(json.dumps({"logged": "x", "direction": "received",
                                "msg": {"type": "report", "from": builder, "sent": "9999-01-01T00:00:00"}}) + "\n")
        out = json.loads(self.team("restart", "--live", "bbbbbb dddddd")[1])     # after one standup round
        self.assertEqual([t.split(" · ")[-1] for t in out["marked_gone"]], ["Lead Agent", "Design Agent"])
        self.assertEqual([t.split(" · ")[-1] for t in out["kept_heard_from"]], ["Builder Agent 1"])
        self.assertEqual(self.team("lead")[0], 1)                                  # no one holds lead duties now
        self.assertNotIn("restart", self.record())
        self.assertEqual(self.join("lead", "s-lead-new")[0], 0)                   # the seat is free again
        self.assertEqual(self.record()["team_id"], team_id)                       # same team

    def test_a_session_marked_gone_too_early_gets_its_seat_back(self):
        self.join("lead", "s-lead")
        title = self.join("builder", "s-b2-session")[1]["title"]
        self.join("builder", "s-b-other")                                         # Builder Agent 2
        self.team("mark-gone", title)
        out = self.join("builder", "s-b2-session")[1]                            # the same session rejoins
        self.assertEqual(out["title"], title)
        self.assertIn(f"rejoined your old seat as {title}", out["events"])
        self.assertEqual(sum(1 for m in self.record()["members"] if m["session"] == "s-b2-session"), 1)

    def test_membership_checks(self):
        self.join("lead", "s-lead")
        self.join("devops", "s-gh")
        self.assertEqual(self.team("is-member", "s-gh")[0], 0)
        self.assertEqual(self.team("is-member", "s-guest")[0], 1)  # a guest is outside the team
        self.team("mark-gone", "devops")
        self.assertEqual(self.team("is-member", "s-gh")[0], 1)
        self.assertEqual(self.join("devops", "s-gh-2")[0], 0)      # the persona is free again


class AgentIntroduction(unittest.TestCase):
    """intro.py and the agent-introduction skill: a persona's card on joining."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.tool = os.path.join(self.repo, ".agent-team/skills/a-team-agent-introduction/intro.py")
        self.team_tool = os.path.join(self.repo, ".agent-team/skills/a-team/team.py")

    def intro(self, *args, env=None):
        return subprocess.run([sys.executable, self.tool, *args], cwd=self.repo, capture_output=True, text=True,
                              env=env or AGENT_ENV)

    def test_the_skill_and_tool_are_installed_and_joining_points_to_them(self):
        self.assertTrue(os.access(self.tool, os.X_OK))
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-agent-introduction/SKILL.md"))
        self.assertIn(f"python3 {self.tool} card", skill)
        self.assertIn("Never redraw or edit it.", skill)
        self.assertIn("never in a message to another member", skill)
        team = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("Then introduce yourself to the user (`agent-introduction` skill).", team)

    def test_every_card_is_plain_ascii_and_fits_sixty_columns(self):
        r = self.intro("preview", "all", "--color", "never")
        self.assertEqual(r.returncode, 0, r.stderr)
        for name in ("LEAD AGENT", "PRODUCT MANAGER AGENT", "DESIGN AGENT", "DEVOPS AGENT", "CODE REVIEW AGENT",
                     "BUILDER AGENT 1"):
            self.assertIn(name, r.stdout)
        lines = [l for l in r.stdout.splitlines() if l]
        self.assertEqual(len(lines), 6 * 8)
        for line in lines:
            self.assertLessEqual(len(line), 60, line)
            self.assertTrue(line.isascii(), line)
            self.assertTrue(line.startswith(("|", "+")) and line.endswith(("|", "+")), line)

    def test_colour_only_when_asked_or_in_a_real_terminal(self):
        self.assertNotIn("\033[", self.intro("preview", "lead").stdout)                  # captured output: auto is plain
        self.assertIn("\033[34m", self.intro("preview", "lead", "--color", "always").stdout)
        self.assertNotIn("\033[", self.intro("preview", "lead", env=dict(AGENT_ENV, NO_COLOR="1")).stdout)
        self.assertEqual(self.intro("preview", "lead", "--color", "loud").returncode, 2)

    def test_a_members_card_comes_from_the_team_record(self):
        subprocess.run([sys.executable, self.team_tool, "join", "lead", "--session", "s-lead"], cwd=self.repo,
                       capture_output=True, text=True, env=AGENT_ENV, check=True)
        subprocess.run([sys.executable, self.team_tool, "join", "builder", "--session", "s-b1"], cwd=self.repo,
                       capture_output=True, text=True, env=AGENT_ENV, check=True)
        with open(os.path.join(self.repo, ".agent-team/team/team.json")) as f:
            team_id = json.load(f)["team_id"]
        out = self.intro("card", "--session", "s-b1", "--color", "never").stdout
        self.assertIn("BUILDER AGENT 1", out)
        self.assertIn(team_id, out)
        self.assertIn("Status: waiting for your go-ahead", out)
        out = self.intro("card", "--session", "s-b1", "--status", "working on ITEM-4", "--color", "never").stdout
        self.assertIn("Status: working on ITEM-4", out)

    def test_a_non_member_gets_no_card(self):
        r = self.intro("card", "--session", "s-nobody")
        self.assertEqual(r.returncode, 3)
        self.assertIn("Join first", r.stderr)
        self.assertEqual(r.stdout, "")


class ReviewTool(unittest.TestCase):
    """review.py: the review file's fixed shape, and the Code Review Agent's page."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.tool = os.path.join(self.repo, ".agent-team/skills/a-team-code-review-agent/review.py")

    def review(self, *args):
        r = subprocess.run([sys.executable, self.tool, *args], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        return r.returncode, r.stdout.strip(), r.stderr

    def test_rounds_get_fixed_headings_and_the_page_reads_them(self):
        code, rel, err = self.review("start", "feat/save-cart", "--pr", "https://github.com/o/r/pull/40", "--sha", "a1b2c3d")
        self.assertEqual(code, 0, err)
        self.assertEqual(rel, ".agent-team/team/reviews/feat-save-cart.md")
        path = os.path.join(self.repo, rel)
        text = slurp(path)
        for heading in ("# Review: feat/save-cart", "PR: https://github.com/o/r/pull/40", "## Round 1 · ",
                        " · a1b2c3d", "### Gates", "| Gate | Command | Result |", "### Findings",
                        "| # | Where | Issue | Needed | Kind | Status |", "- Verdict: "):
            self.assertIn(heading, text)
        text = text.replace("| Gate | Command | Result |\n|---|---|---|", "| Gate | Command | Result |\n|---|---|---|\n| Test | `npm test` | pass |")
        text = text.replace("| # | Where | Issue | Needed | Kind | Status |\n|---|---|---|---|---|---|",
                            "| # | Where | Issue | Needed | Kind | Status |\n|---|---|---|---|---|---|\n| 1 | src/cart.ts:42 | no </script> guard | a test | blocking | open |")
        text = text.replace("- Verdict: \n", "- Verdict: changes needed\n")
        with open(path, "w") as f:
            f.write(text)
        self.review("start", "feat/save-cart", "--pr", "https://github.com/o/r/pull/40", "--sha", "b2c3d4e")
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.rstrip("\n").rsplit("- Verdict: ", 1)[0] + "- Verdict: approved at b2c3d4e\n")
        self.assertTrue(slurp(path).rstrip().endswith("approved at b2c3d4e"))     # the DevOps Agent reads the last line
        code, out, err = self.review("html")
        self.assertEqual(code, 0, err)
        self.assertIn("1 PRs, 2 rounds -> .agent-team/assets/reviews.html", out)
        page = slurp(os.path.join(self.repo, ".agent-team/assets/reviews.html"))
        self.assertNotIn("no </script> guard", page)                         # content can't end the script
        data = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))
        pr = data["reviews"][0]
        self.assertEqual((pr["branch"], pr["pr"]), ("feat/save-cart", "https://github.com/o/r/pull/40"))
        self.assertEqual([r["kind"] for r in pr["rounds"]], ["changes", "approved"])
        self.assertEqual(pr["rounds"][0]["gates"][0]["result"], "pass")
        self.assertEqual(pr["rounds"][0]["findings"][0]["kind"], "blocking")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-code-review-agent/SKILL.md"))
        self.assertIn("review.py start <branch> --pr <url> --sha <head SHA>", skill)
        self.assertIn("## Your page", skill)
        self.assertIn("assets.py link reviews <link>", skill)


class InboxTool(unittest.TestCase):
    """inbox.py: the lead's decisions, with IDs from the tool and answers word for word."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.tool = os.path.join(self.repo, ".agent-team/skills/a-team/inbox.py")
        self.path = os.path.join(self.repo, ".agent-team/team/inbox.md")

    def inbox(self, *args):
        r = subprocess.run([sys.executable, self.tool, *args], cwd=self.repo, capture_output=True, text=True,
                           env=AGENT_ENV)
        return r.returncode, r.stdout.strip(), r.stderr

    def test_a_hand_written_inbox_is_never_overwritten_and_adopt_keeps_its_numbering(self):
        self.assertEqual(self.inbox("add", "A fresh question?", "--rec", "yes", "--waiting", "the user")[:2], (0, "D1"))
        with open(self.path, "w") as f:                                    # a lead's inbox from before the tool
            f.write("# Decisions\n\n- D1: first call, approved (2026-10-01)\n- **D41** pick a name, answered\n"
                    "- D42: one owner, answered\n\nSee D12 in passing.\n")
        code, _, err = self.inbox("add", "New question?", "--rec", "yes", "--waiting", "the user")
        self.assertEqual(code, 4)
        self.assertIn("Run `inbox.py adopt` first", err)
        self.assertIn("- D42: one owner", slurp(self.path))                # untouched
        code, out, _ = self.inbox("adopt")
        self.assertEqual(code, 0)
        self.assertIn("the next ID is D43", out)
        legacy = os.path.join(os.path.dirname(self.path), "inbox-legacy.md")
        self.assertIn("**D41** pick a name", slurp(legacy))
        self.assertEqual(self.inbox("add", "New question?", "--rec", "yes", "--waiting", "the user")[:2], (0, "D43"))
        self.assertEqual(self.inbox("adopt")[:2], (0, "nothing to adopt: every decision in the inbox is already in its tables"))

    def test_the_lead_page_shows_every_decision_from_the_inbox(self):
        self.inbox("add", "Start the builder?", "--rec", "Yes", "--waiting", "Builder Agent 1")
        self.inbox("add", "Merge PR 4 </script>?", "--rec", "Yes", "--waiting", "DevOps Agent")
        self.inbox("add", "Delete the old branch?", "--rec", "No", "--waiting", "DevOps Agent", "--stop-and-ask")
        self.inbox("answer", "D1", "yes, after the review")
        self.inbox("supersede", "D2", "the user merged it themselves")
        code, out, err = self.inbox("html")
        self.assertEqual(code, 0, err)
        self.assertIn("1 open, 1 answered, 1 settled -> .agent-team/assets/decisions.html", out)
        page = slurp(os.path.join(self.repo, ".agent-team/assets/decisions.html"))
        self.assertNotIn("/*THEME*/", page)                                 # the shared theme is in
        self.assertIn("--accent:", page)
        self.assertNotIn("Merge PR 4 </script>", page)                       # content can't end the script
        data = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))
        self.assertEqual([o["id"] for o in data["open"]], ["D3"])
        self.assertTrue(data["open"][0]["stop"])
        self.assertEqual(data["answered"][0]["words"], "yes, after the review")
        self.assertEqual(data["closed"][0]["settled"], "the user merged it themselves")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")        # the page is personal
        tool = os.path.join(self.repo, ".agent-team/skills/a-team/assets.py")
        run_tool = lambda *a: subprocess.run([sys.executable, tool, *a], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(run_tool("link", "decisions").returncode, 1)        # nothing published yet
        self.assertEqual(run_tool("link", "decisions", "https://claude.ai/artifact/abc").returncode, 0)
        self.assertEqual(run_tool("link", "decisions").stdout.strip(), "https://claude.ai/artifact/abc")
        self.assertIn("decisions\thttps://claude.ai/artifact/abc", run_tool("links").stdout)
        duties = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        self.assertIn("## Your page", duties)
        self.assertIn("inbox.py html", duties)
        self.assertIn("assets.py link decisions <link>", duties)

    def test_ids_come_from_the_tool_and_answers_are_kept_word_for_word(self):
        self.assertEqual(self.inbox("add", "Start the builder?", "--rec", "Yes", "--waiting", "Builder Agent 1")[1], "D1")
        self.assertEqual(self.inbox("add", "Merge PR 4?", "--rec", "Yes", "--waiting", "DevOps Agent")[1], "D2")
        words = "yes | but only after the review, and keep    the spacing"
        self.assertEqual(self.inbox("answer", "D1", words)[0], 0)
        code, out, _ = self.inbox("show", "D1")
        row = json.loads(out)
        self.assertEqual(row["table"], "Answered")
        self.assertEqual(row["The user's answer, word for word"], "yes | but only after the review, and keep the spacing")
        self.assertEqual(self.inbox("list")[1].split("\t")[0], "D2")
        self.assertEqual(self.inbox("answer", "D1", "again")[0], 1)                     # no longer open
        self.assertEqual(self.inbox("add", "Third?", "--rec", "No", "--waiting", "PM")[1], "D3")   # never reused

    def test_a_decision_settled_by_events_is_closed_but_never_approved(self):
        self.inbox("add", "Which personas next?", "--rec", "Design", "--waiting", "Lead Agent")
        self.inbox("add", "Delete the old branch?", "--rec", "Yes", "--waiting", "DevOps Agent", "--stop-and-ask")
        code, out, _ = self.inbox("supersede", "D1", "the user started the Design Agent")
        self.assertEqual((code, out), (0, "D1 closed: superseded"))
        self.assertEqual(json.loads(self.inbox("show", "D1")[1])["table"], "Closed")
        code, _, err = self.inbox("supersede", "D2", "it was deleted anyway")
        self.assertEqual(code, 4)
        self.assertIn("needs the user's answer", err)

    def test_rows_written_before_the_tool_are_kept(self):
        with open(self.path, "a") as f:
            pass
        text = slurp(self.path).replace("|---|---|---|---|---|\n", "|---|---|---|---|---|\n| D7 | Old question | Yes | PM | no |\n", 1)
        with open(self.path, "w") as f:
            f.write(text)
        self.assertEqual(self.inbox("add", "New?", "--rec", "Yes", "--waiting", "PM")[1], "D8")
        self.assertIn("| D7 | Old question | Yes | PM | no |", slurp(self.path))

    def test_lead_duties_send_every_decision_through_the_tool(self):
        duties = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        self.assertIn(f"python3 {self.tool}", duties)
        self.assertIn("Take the ID from the tool, never by counting.", duties)
        self.assertIn("It's never the user's approval", duties)
        self.assertIn("## Closed", slurp(self.path))


class JoiningAndStartGate(unittest.TestCase):
    """The permission mode, message syntax, and the start gate."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.read = lambda rel: slurp(skill_path(self.repo, rel))

    def test_joining_starts_with_the_permission_mode(self):
        team = self.read("team/SKILL.md")
        self.assertIn("**First, the permission mode.**", team)
        self.assertIn("send no message until they confirm. Never change the mode yourself.", team)
        self.assertLess(team.index("First, the permission mode"), team.index("1. Run ListAgents"))

    def test_sending_spells_out_comments_and_json_values(self):
        team = self.read("team/SKILL.md")
        self.assertIn('A free-text comment is `--comment "<text>"`, never `comment=…`.', team)
        self.assertIn("A list or object value is written as JSON", team)

    def test_the_gate_acknowledges_and_records_answers_given_in_place(self):
        standup = self.read("standup/SKILL.md")
        self.assertIn('`--comment "held until go-ahead"`', standup)
        self.assertIn("tell the lead at once in a `note` quoting the user's words", standup)
        self.assertIn("never put to the user again or relayed back", self.read("team/lead-duties.md"))
        self.assertIn("Approved in this session: <the user's words>", self.read("builder-agent/SKILL.md"))
        self.assertIn("is already approved: don't ask the user again", self.read("product-manager-agent/SKILL.md"))
class ReloadsBetweenItems(unittest.TestCase):
    """A reload is sent at once, applied at the next gap between items, and checked before every assign."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.tool = os.path.join(self.repo, ".agent-team/skills/a-team/msg.py")
        self.log = os.path.join(self.repo, ".agent-team/team/messages.jsonl")

    def write(self, direction, msg):
        with open(self.log, "a") as f:
            f.write(json.dumps({"logged": msg["sent"], "direction": direction, "msg": msg}) + "\n")

    def owed(self, *args):
        r = subprocess.run([sys.executable, self.tool, "owed-reloads", *args], cwd=self.repo, capture_output=True,
                           text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_a_reload_is_owed_until_its_reloaded_arrives(self):
        builder = "app · Builder Agent 1"
        self.write("sent", {"type": "reload", "id": "M-20261015-0001", "from": "app · Lead Agent", "to": builder,
                            "sent": "2026-10-15T09:00:00",
                            "body": {"skill": "builder-agent", "rev": "5e6f7a8b", "what_changed": "x", "apply": "between_items"}})
        self.assertEqual(self.owed("Builder Agent 1"),
                         "app · Builder Agent 1\tbuilder-agent\t5e6f7a8b\tbetween_items\tM-20261015-0001")
        self.assertEqual(self.owed("Design Agent"), "")
        self.write("received", {"type": "reloaded", "id": "M-20261015-0002", "from": builder, "to": "app · Lead Agent",
                                "sent": "2026-10-15T09:20:00", "body": {"skill": "builder-agent", "rev": "5e6f7a8b"}})
        self.assertEqual(self.owed(), "")

    def test_the_rules_send_reloads_at_once_and_check_before_assigning(self):
        read = lambda rel: slurp(skill_path(self.repo, rel))
        self.assertIn("Send it at once, never held back", read("team/lead-duties.md"))
        self.assertIn("finish that item first, then reload and reply before acting on any new assignment", read("team/SKILL.md"))
        self.assertIn(f"python3 {self.tool} owed-reloads", read("product-manager-agent/SKILL.md"))
        self.assertIn("apply a reload you still owe", read("builder-agent/SKILL.md"))
        schema = json.loads(read("team/messages.schema.json"))
        self.assertEqual(schema["$defs"]["reload"]["properties"]["apply"], {"enum": ["now", "between_items"]})


class EvidenceAndPaidApis(unittest.TestCase):
    """Done needs evidence, decision IDs stay personal, paid APIs ask first."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)

    def test_the_rules_render(self):
        text = slurp(os.path.join(self.repo, "CLAUDE.local.md"))
        self.assertIn("never cites a decision ID from the lead's inbox (D-numbers) or a `.agent-team/` path", text)
        section = text[text.index("## Pull requests"):]
        commits = section.index("- **Commits and PR descriptions.**")
        personal = section.index("- **Personal references stay personal.**")
        self.assertLess(section.index("  - A PR for a board item names it"), personal)   # stays under Commits
        self.assertLess(commits, personal)
        self.assertIn("A decision alone never makes an item Done", text)
        self.assertIn("- any call to a live paid or metered external API, or any use of a production key or credential", text)
        self.assertIn("quote the decision in words, never its ID", slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md")))


class EvidenceNamesAndFastForward(unittest.TestCase):
    """Evidence is named by file name in PRs; the main checkout is only fast-forwarded."""

    def test_the_rules_render(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        builder = slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertIn("named in the PR by its file name only, such as `web-<criterion>.png`, never its path", builder)
        self.assertNotIn("from `.agent-team/team/evidence/<item>/`; never uploaded", builder)
        text = slurp(os.path.join(repo, "CLAUDE.local.md"))
        self.assertIn("never its `.agent-team/` path, and never uploads it", text)
        self.assertIn("**The main checkout is only fast-forwarded.** Update it with `git pull --ff-only`", text)
        self.assertIn("Check `git config merge.ff`", slurp(os.path.join(SKILL, "SKILL.md")))


class CiAndWorktreeSetup(unittest.TestCase):
    """The install answers git.ci and worktrees.setup."""

    def install(self, **changes):
        answers = copy.deepcopy(EXAMPLE)
        for key, value in changes.items():
            section, name = key.split("__")
            answers[section][name] = value
        repo = new_repo()
        run(answers, repo)
        self.last_repo = repo
        return lambda rel: slurp(os.path.join(repo, rel))

    def test_no_ci_drops_every_ci_rule(self):
        read = self.install(git__ci="none")
        github = read(".agent-team/skills/a-team-devops-agent/SKILL.md")
        self.assertNotIn("CI is green", github)
        self.assertNotIn("CI skips", github)
        self.assertIn("This project has no CI", github)
        self.assertNotIn("Silence never means CI passed", read(".agent-team/skills/a-team/SKILL.md"))
        self.assertNotIn("silence as a CI pass", read(".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertNotIn('"ci_failed"', read(".agent-team/skills/a-team/messages.schema.json"))
        repo_files = []
        for top in (".agent-team/skills", ".agent-team/team"):
            for dirpath, _, files in os.walk(os.path.join(self.last_repo, top)):
                repo_files += [os.path.join(dirpath, n) for n in files if n.endswith(".md")]
        repo_files.append(os.path.join(self.last_repo, "CLAUDE.local.md"))
        for path in repo_files:                                              # no rendered rule mentions it
            self.assertNotIn("ci_failed", slurp(path), path)

    def test_ci_runs_by_default(self):
        read = self.install()
        self.assertIn("CI is green, unless the user has said to skip it", read(".agent-team/skills/a-team-devops-agent/SKILL.md"))
        self.assertIn('"ci_failed"', read(".agent-team/skills/a-team/messages.schema.json"))

    def test_worktree_setup_runs_before_the_first_push(self):
        self.assertIn("run `pnpm install && pnpm build` right after creating it",
                      self.install(worktrees__setup="pnpm install && pnpm build")("CLAUDE.local.md"))
        self.assertNotIn("before its first push", self.install(worktrees__setup=None)("CLAUDE.local.md"))


class RulesAcrossSkills(unittest.TestCase):
    """Rules that several skills state together."""

    def test_rendered_rules(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        read = lambda rel: open(skill_path(repo, rel)).read()
        team, github, reviewer = read("team/SKILL.md"), read("devops-agent/SKILL.md"), read("code-review-agent/SKILL.md")
        design, lead, pm = read("design-agent/SKILL.md"), read("team/lead-duties.md"), read("product-manager-agent/SKILL.md")
        self.assertIn("names what you checked it against", team)                  # peer claims carry their evidence
        self.assertIn("The member that asked for the review, not the Code Review Agent, reports its verdict", team)
        self.assertIn("Silence never means CI passed", github)
        self.assertIn("Still check `git worktree list` before skipping the in-use question", github)
        self.assertIn("never waits on another PR's CI", pm)
        self.assertIn("never optional", reviewer)
        self.assertIn("Never announce an approval before the user's answer is recorded", lead)
        self.assertIn("One sender sets the scope", design)
        self.assertIn("Never change the app's state to reach a screen", design)

    def test_after_an_update(self):
        installer = slurp(os.path.join(SKILL, "SKILL.md"))
        self.assertIn("tell the user it needs a re-render", installer)                 # the board after an update
        self.assertIn("Don't render it from here.", installer)
        self.assertIn("a design-system link made from the old place is probably dead", installer)
        repo = new_repo()
        run(EXAMPLE, repo)
        pm = slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md"))
        self.assertIn("**After a framework update**", pm)
        self.assertIn("so the board never sits red on `main`", pm)
        local = slurp(os.path.join(repo, "CLAUDE.local.md"))
        github = slurp(os.path.join(repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        web = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["qa"]["platforms"] = ["web"]
        run(answers, web)
        self.assertIn("Show the browser pane before you start, and keep it shown",            # app-check screenshots
                      slurp(os.path.join(web, "CLAUDE.local.md")))
        self.assertIn("convert it to PNG before naming it in the PR", local)
        self.assertIn("A Builder never asks me about deleting its own worktree", local)     # one cleanup question
        self.assertIn("once five or more merged branches are waiting (docs branches included)", github)
        self.assertIn("One question covers the whole batch and says how many are waiting", github)

    def test_messages_plans_and_reviews(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        read = lambda rel: open(os.path.join(repo, rel)).read()
        team, builder = read(".agent-team/skills/a-team/SKILL.md"), read(".agent-team/skills/a-team-builder-agent/SKILL.md")
        github, reviewer = read(".agent-team/skills/a-team-devops-agent/SKILL.md"), read(".agent-team/skills/a-team-code-review-agent/SKILL.md")
        pm, design = read(".agent-team/skills/a-team-product-manager-agent/SKILL.md"), read(".agent-team/skills/a-team-design-agent/SKILL.md")
        local = read("CLAUDE.local.md")
        self.assertIn("Never trim, reformat or retype it", team)                          # unedited blocks
        self.assertIn("read its whole output, rerun the failing step on its own", builder)    # pre-push failures
        self.assertIn("Never retry the push hoping it passes", builder)
        self.assertIn("a missing one is a `blocked` message, not a guess", builder)        # files to copy exist
        self.assertIn("any approval described in words, never by a decision ID", builder)
        self.assertIn("required, even when its value is null (`hold_until`, `board_check`)", builder)
        self.assertIn("The approval reaches you once", builder)
        self.assertIn("don't send it a second one", pm)                                     # one approval sender
        self.assertIn("the design gate (a design reference for every screen it touches)", pm)
        self.assertIn("`git fetch --prune` is the remote step", github)
        self.assertIn("A docs-only PR, such as an architecture decision record, still gets a review", reviewer)
        self.assertIn("Seeing the built app yourself", design)


class OneTeamPerRepo(unittest.TestCase):
    """A Lead in every repo, but one team per repo: clones of one repo share it, worktrees join it."""

    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.env = dict(AGENT_ENV, AGENT_TEAM_HOME=self.home)

    def clone_of(self, url):
        repo = new_repo()
        git(repo, "remote", "add", "origin", url)
        run(EXAMPLE, repo)
        return repo

    def team(self, repo, *args, cwd=None):
        tool = os.path.join(repo, ".agent-team/skills/a-team/team.py")
        return subprocess.run([sys.executable, tool, *args], cwd=cwd or repo, capture_output=True, text=True,
                              env=self.env)

    def test_every_repo_gets_its_own_lead(self):
        a = self.clone_of("git@github.com:acme/alpha.git")
        b = self.clone_of("https://github.com/acme/beta")
        for repo, name in ((a, "alpha"), (b, "beta")):
            r = self.team(repo, "join", "lead", "--session", f"s-{name}")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)["title"], f"{name} · Lead Agent")   # the repo names the title
        with open(os.path.join(self.home, "teams.json")) as f:
            repos = json.load(f)["repos"]
        self.assertEqual(sorted(repos), ["github.com/acme/alpha", "github.com/acme/beta"])

    def test_a_second_clone_is_refused_and_a_worktree_is_not(self):
        first = self.clone_of("git@github.com:acme/alpha.git")
        second = self.clone_of("https://github.com/acme/alpha.git")       # same repo, another copy
        self.assertEqual(self.team(first, "join", "lead", "--session", "s-lead").returncode, 0)
        r = self.team(second, "join", "lead", "--session", "s-lead-2")
        self.assertEqual(r.returncode, 4)
        self.assertIn(first, r.stderr)                                    # says where the team lives
        self.assertFalse(os.path.exists(os.path.join(second, ".agent-team/team/team.json")))
        tree = os.path.join(tempfile.mkdtemp(), "wt")
        git(first, "worktree", "add", "-q", "-b", "feat/x", tree)
        r = self.team(first, "join", "builder", "--session", "s-b1", cwd=tree)   # run from inside the worktree
        self.assertEqual(r.returncode, 0, r.stderr)                       # a worktree shares the main checkout's team
        # Once the first copy's team has no active members, the other copy may start one.
        self.team(first, "leave", "--session", "s-b1")
        self.team(first, "leave", "--session", "s-lead")
        self.assertEqual(self.team(second, "join", "lead", "--session", "s-lead-2").returncode, 0)

    def test_a_team_alias_is_friendly_and_unique_on_the_machine(self):
        a = self.clone_of("git@github.com:acme/alpha.git")
        b = self.clone_of("git@github.com:acme/beta.git")
        out = json.loads(self.team(a, "join", "lead", "--session", "s-a").stdout)
        self.assertIsNone(out["alias"])                                       # none until it's set
        self.assertEqual(out["group"], out["team_id"])                        # the group is the bare team id
        os.makedirs(os.path.join(b, ".agent-team/team"), exist_ok=True)
        with open(os.path.join(b, ".agent-team/answers.json"), "w") as f:
            json.dump({"project": {"name": "Beta"}, "team": {"alias": "Beta Crew"}}, f)
        set_alias = json.loads(self.team(a, "alias", "Web", "Team").stdout)
        self.assertEqual((set_alias["alias"], set_alias["group"]), ("Web Team", f"Web Team ({out['team_id']})"))
        self.assertEqual(self.team(a, "name", "group").stdout.strip(), f"Web Team ({out['team_id']})")
        self.assertEqual(self.team(a, "name").stdout.strip(),
                         "Web Team (%s, github.com/acme/alpha)" % out["team_id"])
        self.assertEqual(json.loads(self.team(b, "join", "lead", "--session", "s-b").stdout)["alias"], "Beta Crew")
        r = self.team(b, "alias", "web team")                             # case doesn't make it different
        self.assertEqual(r.returncode, 4)
        self.assertIn("github.com/acme/alpha", r.stderr)
        with open(os.path.join(self.home, "teams.json")) as f:
            self.assertEqual(json.load(f)["repos"]["github.com/acme/alpha"]["alias"], "Web Team")
        self.assertTrue(json.loads(self.team(a, "show").stdout)["members"][0]["title"].startswith("alpha · "))

    def test_the_status_update_is_headed_by_the_alias(self):
        repo = self.clone_of("git@github.com:acme/alpha.git")
        with open(os.path.join(repo, ".agent-team/skills/a-team/lead-duties.md")) as f:
            self.assertIn("as `<alias> · Status`", f.read())

    def test_without_a_remote_the_folder_is_the_repo(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        self.team(repo, "join", "lead", "--session", "s-lead")
        with open(os.path.join(repo, ".agent-team/team/team.json")) as f:
            self.assertEqual(json.load(f)["repo"], repo)

    def test_a_held_seat_says_how_to_tell_whether_its_holder_is_gone(self):
        repo = self.clone_of("git@github.com:acme/alpha.git")
        self.team(repo, "join", "lead", "--ref", "7580ba")
        err = self.team(repo, "join", "lead", "--session", "s-new").stderr
        self.assertIn("ids 7580ba", err)
        self.assertIn("'alpha · Lead Agent'", err)
        self.assertIn("only the user can say so", err)

    def test_a_holder_known_only_by_a_ref_is_called_unfindable(self):
        repo = self.clone_of("git@github.com:acme/alpha.git")
        record = os.path.join(repo, ".agent-team/team/team.json")
        os.makedirs(os.path.dirname(record), exist_ok=True)
        with open(record, "w") as f:
            json.dump({"team_id": "team-0000aaaa", "created": "2026-10-01T09:00:00", "lead": "7580ba",
                       "members": [{"persona": "lead", "title": "Lead Agent", "session": "7580ba",
                                    "joined": "2026-10-01T09:00:00", "status": "active", "item": ""}]}, f)
        err = self.team(repo, "join", "lead", "--session", "local_new").stderr
        self.assertIn("can't be found again", err)
        self.assertIn("never suggest running a persona command in it", err)
        # A holder joined today carries lasting ids and the folder it joined from.
        self.team(repo, "mark-gone", "7580ba")
        self.team(repo, "join", "lead", "--session", "local_new")
        err = self.team(repo, "join", "lead", "--session", "local_other").stderr
        self.assertIn(f"It joined from {repo}.", err)
        self.assertNotIn("can't be found again", err)

    def test_an_older_record_gets_its_repo_and_its_members_are_retitled(self):
        repo = self.clone_of("git@github.com:acme/alpha.git")
        record = os.path.join(repo, ".agent-team/team/team.json")
        os.makedirs(os.path.dirname(record), exist_ok=True)
        with open(record, "w") as f:                                      # made before repos and prefixes
            json.dump({"team_id": "team-0000aaaa", "created": "2026-10-01T09:00:00", "lead": "7580ba",
                       "members": [{"persona": "lead", "title": "Lead Agent", "session": "7580ba",
                                    "joined": "2026-10-01T09:00:00", "status": "active", "item": ""}]}, f)
        err = self.team(repo, "join", "lead", "--session", "s-new").stderr
        self.assertIn("no repo prefix", err)                              # a bare title may be another repo's
        out = json.loads(self.team(repo, "register").stdout)
        self.assertEqual((out["repo"], out["project"]), ("github.com/acme/alpha", "alpha"))
        self.assertEqual((out["retitle_on_next_join"], out["unfindable"]), ([], ["Lead Agent"]))   # a ref-only seat is stale, not renamed
        events = json.loads(self.team(repo, "join", "lead", "--session", "7580ba").stdout)["events"]
        self.assertIn("retitled to alpha · Lead Agent: rename this session to match", events)

    def test_a_message_from_another_repos_team_is_invalid(self):
        a = self.clone_of("git@github.com:acme/alpha.git")
        b = self.clone_of("git@github.com:acme/beta.git")
        for repo in (a, b):
            self.team(repo, "join", "lead", "--session", "s-lead")
            self.team(repo, "join", "builder", "--session", "s-b1")
        msg_a = os.path.join(a, ".agent-team/skills/a-team/msg.py")
        sent = subprocess.run([sys.executable, msg_a, "new", "found", "--to", "Lead Agent", "what=x", "where=y",
                               "severity=minor", "--session", "s-b1"], cwd=a, capture_output=True, text=True,
                              env=self.env)
        self.assertEqual(sent.returncode, 0, sent.stderr)
        msg_b = os.path.join(b, ".agent-team/skills/a-team/msg.py")
        r = subprocess.run([sys.executable, msg_b, "check", "--from-session", "s-b1"], cwd=b, input=sent.stdout,
                           capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 6)
        self.assertIn("isn't this team", r.stdout + r.stderr)


class SessionIdentity(unittest.TestCase):
    """Plain-CLI sessions: one 'who am I', every alias stored, ticks linked to members."""

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        self.team_py = os.path.join(self.repo, ".agent-team/skills/a-team/team.py")

    def as_session(self, env_ids, *args, script=None, stdin=None):
        env = dict(AGENT_ENV, **env_ids)
        r = subprocess.run([sys.executable, script or self.team_py, *args], cwd=self.repo, env=env,
                           input=stdin, capture_output=True, text=True)
        return r

    def test_join_stores_every_alias_and_whoami_agrees(self):
        cli = {"CLAUDE_CODE_SESSION_ID": "8e245c24-cli"}                 # plain CLI: no host id
        who = json.loads(self.as_session(cli, "whoami", "--ref", "7580ba").stdout)
        self.assertEqual(who["ids"], ["7580ba", "8e245c24-cli"])
        out = json.loads(self.as_session(cli, "join", "lead", "--ref", "7580ba").stdout)
        self.assertEqual(out["title"], f"{os.path.basename(self.repo)} · Lead Agent")
        team = json.load(open(os.path.join(self.repo, ".agent-team/team/team.json")))
        self.assertEqual(team["members"][0]["aliases"], ["7580ba", "8e245c24-cli"])
        for alias in ("7580ba", "8e245c24-cli"):
            self.assertEqual(self.as_session({}, "is-member", alias).returncode, 0, alias)

    def test_msg_py_finds_the_member_from_the_cli_session_id(self):
        cli = {"CLAUDE_CODE_SESSION_ID": "8e245c24-cli"}
        self.as_session({"CLAUDE_CODE_SESSION_ID": "lead-cli"}, "join", "lead", "--ref", "1ead00")
        self.as_session(cli, "join", "product_manager", "--ref", "7580ba")
        self.as_session({"CLAUDE_CODE_SESSION_ID": "b-cli"}, "join", "builder", "--ref", "b1")
        msg_py = os.path.join(self.repo, ".agent-team/skills/a-team/msg.py")
        r = self.as_session({"CLAUDE_CODE_SESSION_ID": "b-cli"}, "new", "found", "--to", "Product Manager Agent",
                            "what=x", "where=y", "severity=minor", script=msg_py)   # no --session needed
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.as_session({}, "new", "found", "--to", "Product Manager Agent", "what=x", "where=y",
                            "severity=minor", script=msg_py)
        self.assertIn("pass --session", r.stderr)                         # the error says how to fix it


class TeamRendering(unittest.TestCase):
    def test_every_persona_joins_first_and_the_team_skill_is_installed(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        for skill in ("lead-agent", "product-manager-agent", "design-agent", "devops-agent", "code-review-agent",
                      "builder-agent"):
            self.assertIn("join the team as `", slurp(os.path.join(repo, ".agent-team/skills", SK(skill), "SKILL.md")).lower(), skill)
        self.assertTrue(os.access(os.path.join(repo, ".agent-team/skills/a-team/team.py"), os.X_OK))
        team = slurp(os.path.join(repo, ".agent-team/skills/a-team/SKILL.md"))
        for phrase in ("## Joining", "## Takeover (only on the user's explicit yes", "## Sessions outside the team",
                       "never a work handoff, an assignment or an approval"):
            self.assertIn(phrase, team)
        standup = slurp(os.path.join(repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("the active members of the team", standup)
        self.assertIn("a `join` message", standup)
        self.assertNotIn("personas in `.agent-team/team/ROSTER.md`", standup)

    def test_the_lead_agent_is_required(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["lead"] = False
        with self.assertRaises(ValueError) as e:
            render.derive(answers, new_repo())
        self.assertIn("the Lead Agent is required", str(e.exception))
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["builder"] = False                                   # the core team is recommended, not required
        plan, _ = render.build_plan(answers, new_repo())
        self.assertTrue(any(a["action"] == "note" and "the Builder Agent isn't selected" in a["detail"] for a in plan.actions))
        repo = new_repo()
        run(EXAMPLE, repo)
        pm = slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md"))
        self.assertNotIn("Acting as lead", pm)
        self.assertIn("You never hold lead duties", pm)
        team = slurp(os.path.join(repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("The Lead Agent holds them, always", team)
        self.assertIn("Start the Lead Agent first (`/a-team-lead-agent`)", team)
        self.assertNotIn("Lead Agent or Product Manager Agent", team)          # the PM never stands in as lead
        self.assertNotIn("acting as lead", slurp(os.path.join(repo, ".agent-team/skills/a-team-standup/SKILL.md")))

    def test_neither_lead_nor_pm_is_rejected(self):
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["lead"] = answers["agents"]["product_manager"] = False
        with self.assertRaises(ValueError):
            render.derive(answers, "/tmp/example")


class CommunicationLanes(unittest.TestCase):
    """Delivery runs through the PM as hub; team process through the lead."""

    def test_pm_is_the_delivery_hub(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        team = slurp(os.path.join(repo, ".agent-team/skills/a-team/SKILL.md"))
        for phrase in ("## Who talks to whom", "**Delivery,** with the Product Manager Agent as the hub",
                       "**Team process,** with the lead as the hub", "**Block triage (the Product Manager Agent).**",
                       "**`go_to`:**", "**Routes.**", "**Before you send.**"):
            self.assertIn(phrase, team)
        standup = slurp(os.path.join(repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("send the Product Manager Agent a `blocked` message", standup)
        self.assertIn("It answers with a `rollup`", standup)
        self.assertIn("A team-process block", standup)
        self.assertIn("Send the Product Manager Agent a `blocked` message",
                      slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md")))
        self.assertIn("## Delivery hub", slurp(os.path.join(repo, ".agent-team/skills/a-team-product-manager-agent/SKILL.md")))
        self.assertIn("`blocked` and `unblocked` to the Product Manager Agent", slurp(os.path.join(repo, ".agent-team/team/ROSTER.md")))

    def test_without_a_pm_the_lead_is_the_hub(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["agents"]["product_manager"] = False
        run(answers, repo)
        standup = slurp(os.path.join(repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("send the lead a `blocked` message", standup)
        self.assertNotIn("`rollup`", standup)
        self.assertIn("Send the lead a `blocked` message", slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md")))


class MessageContract(unittest.TestCase):
    """msg.py and messages.schema.json: typed messages, validated and routed."""

    SCHEMA = os.path.join(SKILL, "templates", "skills", "team", "messages.schema.json")

    def setUp(self):
        self.repo = new_repo()
        run(EXAMPLE, self.repo)
        tools = os.path.join(self.repo, ".agent-team/skills/a-team")
        self.team_py, self.msg_py = os.path.join(tools, "team.py"), os.path.join(tools, "msg.py")
        for persona, session in (("lead", "s-lead"), ("product_manager", "s-pm"), ("builder", "s-b1"),
                                 ("design", "s-design"), ("devops", "s-gh"), ("reviewer", "s-rev")):
            subprocess.run([sys.executable, self.team_py, "join", persona, "--session", session],
                           cwd=self.repo, capture_output=True, text=True, check=True, env=AGENT_ENV)

    def new(self, session, *args, ok=True):
        r = subprocess.run([sys.executable, self.msg_py, "new", *args, "--session", session],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def check(self, text, session=None):
        args = [sys.executable, self.msg_py, "check"] + (["--from-session", session] if session else [])
        r = subprocess.run(args, cwd=self.repo, input=text, capture_output=True, text=True, env=AGENT_ENV)
        return r.returncode, r.stdout

    def envelope(self, mtype, body, frm, to, **extra):
        team_id = json.load(open(os.path.join(self.repo, ".agent-team/team/team.json")))["team_id"]
        msg = {"v": 1, "type": mtype, "id": "M-20261011-0099", "team": team_id, "from": frm, "to": to,
               "item": extra.get("item"), "re": extra.get("re"), "sent": "2026-10-11T10:00:00", "body": body}
        return "SUMMARY\n```json\n" + json.dumps(msg) + "\n```"

    def test_every_type_has_a_valid_example(self):
        schema = json.load(open(self.SCHEMA))
        sys.path.insert(0, os.path.dirname(self.SCHEMA))
        import msg as msgmod
        for name, d in schema["$defs"].items():
            m = {"v": 1, "type": name, "id": "M-20261011-0001", "team": "team-0123abcd", "from": "A", "to": "B",
                 "item": "ITEM-1", "re": "M-20261011-0000", "sent": "2026-10-11T10:00:00", "body": d["x-example"]}
            self.assertEqual(msgmod.validate(m, schema, schema), [], name)
            for key in ("x-route", "x-summary", "x-item", "x-re"):
                self.assertIn(key, d, f"{name}: {key}")

    def test_new_builds_a_logged_valid_message(self):
        out = self.new("s-b1", "blocked", "--to", "Product Manager Agent", "--item", "ITEM-12",
                       "blocked_by=no copy", "needs=Design Agent to confirm", "can_continue=true",
                       "continue_with=null").stdout
        self.assertIn("· Builder Agent 1 on ITEM-12 needs Design Agent to confirm.", out.split("\n")[0])
        self.assertTrue(out.startswith("BLOCKED: "))
        msg = json.loads(out.split("```json", 1)[1].rsplit("```", 1)[0])
        self.assertEqual((msg["from"].split(" · ")[-1], msg["priority"], msg["body"]["can_continue"]),
                         ("Builder Agent 1", "urgent", True))
        self.assertTrue(msg["to"].endswith(" · Product Manager Agent"))   # a plain --to resolves to the full title
        self.assertRegex(msg["id"], r"^M-\d{8}-0001$")
        self.assertEqual(self.check(out, "s-b1")[0], 0)

    def test_the_lead_collects_every_introduction(self):
        request = self.new("s-lead", "introduction_request", "--to", "Builder Agent 1",
                           "reason=the user asked for the team's introductions").stdout
        self.assertEqual(self.check(request, "s-lead")[0], 0)
        msg_id = json.loads(request.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        intro = os.path.join(self.repo, ".agent-team/skills/a-team-agent-introduction/intro.py")
        card = subprocess.run([sys.executable, intro, "card", "--session", "s-b1", "--status", "working on ITEM-4"],
                              cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV, check=True).stdout
        self.assertIn("ITEM-4", card)
        reply = self.new("s-b1", "introduction", "--to", "Lead Agent", "--re", msg_id, f"card={card}",
                         "about=I plan and build one item at a time. I'm working on ITEM-4.").stdout
        self.assertEqual(self.check(reply, "s-b1")[0], 0)
        sent = json.loads(reply.split("```json", 1)[1].rsplit("```", 1)[0])
        self.assertEqual(sent["body"]["card"].strip(), card.strip())          # the card travels exactly as printed
        wrong = self.new("s-b1", "introduction_request", "--to", "Code Review Agent", "reason=x", ok=False)
        self.assertNotEqual(wrong.returncode, 0)                           # only the lead asks
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-team-introduction/SKILL.md"))
        for rule in ("send an `introduction_request`", "exactly as received, never redrawn",
                     "Missing:", "changes no work"):
            self.assertIn(rule, skill)
        member = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-agent-introduction/SKILL.md"))
        self.assertIn("## When the lead asks", member)
        self.assertIn("The one exception is an `introduction` the lead asks for", member)

    def test_a_fork_is_named_as_its_members_assistant_not_a_seat_dispute(self):
        builder = [m["title"] for m in json.load(open(os.path.join(self.repo, ".agent-team/team/team.json")))["members"]
                   if m["persona"] == "builder"][0]
        forked = self.envelope("note", {"text": "done in parallel"}, builder + " (fork)", "Product Manager Agent")
        code, out = self.check(forked)
        self.assertNotEqual(code, 0)
        self.assertIn("is a fork of " + builder, out)
        self.assertIn("its results reach the team through", out)
        r = subprocess.run([sys.executable, self.team_py, "join", "product_manager", "--session", "s-pm-fork"],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("If this session is a fork of that member's session, it doesn't join", r.stderr + r.stdout)
        r = subprocess.run([sys.executable, self.msg_py, "new", "note", "--to", "Lead Agent", "text=hi", "--session", "s-x"],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertIn("A fork of a member's session never joins or sends", r.stderr + r.stdout)
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("- **Forks.** A fork of a member's session", skill)

    def msg_id(self, out):
        return json.loads(out.split("```json", 1)[1].rsplit("```", 1)[0])["id"]

    def age_log(self, minutes):
        """Rewrite the log as if everything in it was sent that many minutes earlier."""
        log = os.path.join(self.repo, ".agent-team/team/messages.jsonl")
        rows = [json.loads(l) for l in open(log)]
        for r in rows:
            sent = datetime.datetime.fromisoformat(r["msg"]["sent"]) - datetime.timedelta(minutes=minutes)
            r["msg"]["sent"] = sent.isoformat(timespec="seconds")
        with open(log, "w") as f:
            f.writelines(json.dumps(r) + "\n" for r in rows)

    def test_any_member_that_opens_a_pr_can_ask_for_a_review_and_gets_the_verdict(self):
        asked = self.msg_id(self.new("s-design", "review_request", "--to", "Code Review Agent", "--item", "ITEM-9", "pr=9",
                                     "branch=design/tokens-pull", "head_sha=c0ffee1", 'gates=["npm test"]').stdout)
        self.assertEqual([r["id"] for r in self.open_for("--title", "Code Review Agent")["asked_of_me"]], [asked])
        self.new("s-rev", "review_result", "--to", "Design Agent", "--item", "ITEM-9", "--re", asked, "pr=9",
                 "sha=c0ffee1", "review_file=.agent-team/team/reviews/design-tokens-pull.md", "verdict=approved", "findings=[]")
        self.assertEqual(self.open_for("--title", "Design Agent")["waiting_on_others"], [])
        reviewer = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-code-review-agent/SKILL.md"))
        self.assertIn("from whoever opened the PR: usually a Builder, but any member whose PR touches code", reviewer)
        self.assertIn("send the requester a `review_result` with `verdict: approved`", reviewer)
        for skill in ("a-team-design-agent", "a-team-product-manager-agent"):
            self.assertIn("it needs the code review gate like a Builder's PR: send the Code Review Agent a `review_request`",
                          slurp(os.path.join(self.repo, ".agent-team/skills/%s/SKILL.md" % skill)))
        devops = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        self.assertIn("for any PR that changes code, whoever opened it, the review file", devops)

    def test_a_reply_naming_the_request_closes_it_whoever_it_goes_to(self):
        asked = self.msg_id(self.new("s-pm", "decision_needed", "--to", "Lead Agent", "--item", "ITEM-4",
                                     "question=Ship without offline?", "recommendation=Yes", "reasons=later slice",
                                     "waiting=Builder Agent 1", "stop_and_ask=false").stdout)
        self.new("s-lead", "relay", "--to", "Builder Agent 1", "--item", "ITEM-4", "--re", asked,
                 "decision_id=D12", "user_words=as recommended", "applies_to=decision")
        self.assertEqual(self.open_for("--title", "Lead Agent")["asked_of_me"], [])          # relayed to the waiter, not the asker
        self.assertEqual(self.open_for("--title", "Product Manager Agent")["waiting_on_others"], [])
        review = self.msg_id(self.new("s-b1", "review_request", "--to", "Code Review Agent", "--item", "ITEM-4", "pr=40",
                                      "branch=feat/cart", "head_sha=a1b2c3d", 'gates=["npm test"]').stdout)
        self.new("s-b1", "question", "--to", "Code Review Agent", "--re", review, "text=Still on it?", "reply_by=null")
        self.assertIn(review, [r["id"] for r in self.open_for("--title", "Code Review Agent")["asked_of_me"]])  # a question isn't a settlement
        self.new("s-rev", "note", "--to", "Builder Agent 1", "--re", review, "text=Closed: the PR was superseded by 41")
        self.assertNotIn(review, [r["id"] for r in self.open_for("--title", "Code Review Agent")["asked_of_me"]])  # a note naming it settles it by hand
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("whoever that reply is sent to", skill)
        self.assertIn("send its sender a `note` with `--re <id>` saying why", skill)

    def test_a_done_or_shipped_item_closes_what_was_asked_about_it(self):
        self.new("s-b1", "blocked", "--to", "Product Manager Agent", "--item", "ITEM-4", "blocked_by=no copy",
                 "needs=Design Agent to confirm", "can_continue=true", "continue_with=null")
        plan = self.msg_id(self.new("s-b1", "plan_ready", "--to", "Product Manager Agent", "--item", "ITEM-4",
                                    "summary=Save the cart", "ref=.agent-team/team/plans/ITEM-4.md").stdout)
        self.assertEqual(len(self.open_for("--title", "Product Manager Agent")["asked_of_me"]), 2)
        self.age_log(5)                                                                         # asked five minutes ago
        self.new("s-b1", "state", "--to", "Product Manager Agent", "--item", "ITEM-4", "state=done", "pr=null", "evidence=merged 9f8e7d6")
        self.assertEqual(self.open_for("--title", "Product Manager Agent")["asked_of_me"], [])   # done settles both
        self.assertEqual(self.open_for("--title", "Builder Agent 1")["waiting_on_others"], [])
        later = self.new("s-b1", "plan_ready", "--to", "Product Manager Agent", "--item", "ITEM-4",
                         "summary=A follow-up", "ref=.agent-team/team/plans/ITEM-4b.md").stdout
        self.assertEqual([r["id"] for r in self.open_for("--title", "Product Manager Agent")["asked_of_me"]],
                         [self.msg_id(later)])                                                  # asked after the done: still open
        self.assertNotEqual(plan, self.msg_id(later))

    def test_a_plan_approval_relayed_to_the_wrong_member_stays_open_and_is_reported(self):
        plan = self.msg_id(self.new("s-b1", "plan_ready", "--to", "Product Manager Agent", "--item", "ITEM-4",
                                    "summary=Save the cart", "ref=.agent-team/team/plans/ITEM-4.md").stdout)
        self.new("s-lead", "relay", "--to", "Product Manager Agent", "--item", "ITEM-4", "--re", plan,
                 "decision_id=D12", "user_words=as recommended", "applies_to=plan_approval")
        self.assertEqual([r["id"] for r in self.open_for("--title", "Builder Agent 1")["waiting_on_others"]], [plan])
        out = subprocess.run([sys.executable, self.msg_py, "stalled"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV).stdout
        self.assertIn("⚠️ Waiting on you: the plan approval for ITEM-4 was relayed to Product Manager Agent, not Builder Agent 1", out)
        self.assertNotIn("Nudge", out)
        self.new("s-lead", "relay", "--to", "Builder Agent 1", "--item", "ITEM-4", "--re", plan,
                 "decision_id=D12", "user_words=as recommended", "applies_to=plan_approval")
        self.assertEqual(self.open_for("--title", "Builder Agent 1")["waiting_on_others"], [])
        self.assertEqual(subprocess.run([sys.executable, self.msg_py, "stalled"], cwd=self.repo, capture_output=True,
                                        text=True, env=AGENT_ENV).stdout, "")
        duties = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        self.assertIn("A plan approval goes to the Builder that sent the `plan_ready`", duties)
        self.assertIn("Pass `--re <the decision_needed's or plan_ready's id>`", duties)
        self.assertIn("a plan approval relayed to the wrong member", duties)

    def test_a_refused_join_names_the_field_and_shows_a_body_that_passes(self):
        r = self.new("s-design", "join", "--to", "Lead Agent", "persona=design", "skill_rev=1a2b3c4d", "step=null",
                     "handoff=null", 'report={"done": "nothing", "doing": "idle", "needs": "none"}', ok=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("$.body: missing current_item", r.stderr)
        self.assertIn("$.body.report.needs: expected array, got str", r.stderr)
        self.assertIn('A join body that passes: {"persona": "builder", "skill_rev": "1a2b3c4d", "current_item": null', r.stderr)
        standup = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("`msg.py new join --to \"Lead Agent\" persona=builder skill_rev=1a2b3c4d current_item=null step=null handoff=null "
                      "'report={\"done\": \"nothing new\", \"doing\": \"idle\", \"needs\": []}'`", standup)
        self.assertIn('list it as "restart?: re-run /a-team-<persona> in its session", not as gone', standup)
        team = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("**After any restart** of the app or of this session, run that join again before anything else", team)

    def test_a_standing_instruction_is_relayed_without_an_inbox_entry(self):
        out = self.new("s-lead", "relay", "--to", "Builder Agent 1", "decision_id=null",
                       "user_words=Always run the linter before a PR", "applies_to=instruction").stdout
        self.assertTrue(out.startswith("RELAY from the user: Always run the linter before a PR"), out)
        self.assertEqual(self.check(out, "s-lead")[0], 0)
        r = self.new("s-lead", "relay", "--to", "Builder Agent 1", "decision_id=null", "user_words=go ahead",
                     "applies_to=go_ahead", ok=False)
        self.assertIn("a relay needs body.decision_id", r.stderr)                  # an answer still names its decision
        duties = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        self.assertIn("`applies_to: instruction` and `decision_id: null`", duties)
        self.assertIn("Don't open an inbox entry for it", duties)

    def test_the_watch_nudges_once_then_tells_the_user_once_per_change(self):
        stalled = lambda: subprocess.run([sys.executable, self.msg_py, "stalled", "--agent", "15", "--user", "30"],
                                         cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        age_log = self.age_log
        self.new("s-b1", "review_request", "--to", "Code Review Agent", "--item", "ITEM-4", "pr=40",
                 "branch=feat/cart", "head_sha=a1b2c3d", 'gates=["npm test"]')
        self.new("s-pm", "decision_needed", "--to", "Lead Agent", "question=Ship without offline?", "recommendation=Yes",
                 "reasons=later slice", "waiting=Builder Agent 1", "stop_and_ask=false")
        self.new("s-design", "join", "--to", "Lead Agent", "persona=design", "skill_rev=1a2b3c4d", "current_item=null",
                 "step=null", "handoff=null", 'report={"done": "nothing", "doing": "idle", "needs": []}')
        self.assertEqual(stalled().stdout, "")                                  # nothing has waited too long
        age_log(40)
        out = stalled().stdout
        self.assertIn("Nudge Code Review Agent: send it a standup_request about", out)
        self.assertIn("⚠️ Waiting on you: ", out)
        self.assertIn("decision_needed from Product Manager Agent (40 min)", out)
        self.assertIn("Design Agent's go-ahead (40 min)", out)
        self.assertEqual(stalled().stdout, "")                                  # quiet: nudged once, nothing new
        watch = os.path.join(self.repo, ".agent-team/team/watch.json")
        state = json.load(open(watch))
        state["nudged"] = {k: (datetime.datetime.now() - datetime.timedelta(minutes=20)).isoformat(timespec="seconds")
                           for k in state["nudged"]}
        json.dump(state, open(watch, "w"))
        out = stalled().stdout
        self.assertIn("review_request ITEM-4 for Code Review Agent, no answer after a nudge", out)
        self.assertNotIn("Nudge", out)
        watch_cmd = lambda: subprocess.run([sys.executable, self.msg_py, "watch", "--sweep", "20"], cwd=self.repo,
                                           capture_output=True, text=True, env=AGENT_ENV).stdout
        self.assertEqual(watch_cmd(), "")                                       # swept just now: the loop is live
        state = json.load(open(watch))
        state["swept"] = (datetime.datetime.now() - datetime.timedelta(minutes=45)).isoformat(timespec="seconds")
        json.dump(state, open(watch, "w"))
        self.assertIn("⚠️ The watch hasn't run since ", watch_cmd())            # two sweeps missed: the loop is dead
        self.assertIn("(45 min). Its loop dies with the session that ran it", watch_cmd())
        os.remove(watch)
        self.assertIn("⚠️ The watch hasn't run yet in this team.", watch_cmd())
        duties = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md"))
        self.assertRegex(duties, r"run `python3 \S+/msg\.py watch --sweep 20`")
        self.assertIn("After any restart of your session, give the user the `/loop` line again", duties)
        self.assertIn("`/loop 20m python3 ", duties)
        self.assertIn("stalled --agent 15 --user 30`", duties)
        self.assertIn("If it prints nothing, end the turn at once, with no reply", duties)
        self.assertIn("**A nudge**", slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md")))
        self.assertIn("Stop the watch, then leave", slurp(os.path.join(self.repo, ".agent-team/skills/a-team-team-shutdown/SKILL.md")))

    def test_a_shutdown_stands_members_down_with_handoffs(self):
        request = self.new("s-lead", "stand_down_request", "--to", "Builder Agent 1",
                           "persona=builder", "reason=team shutdown: end of day").stdout
        self.assertEqual(self.check(request, "s-lead")[0], 0)             # the lead may ask any member
        msg_id = json.loads(request.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        reply = self.new("s-b1", "stood_down", "--to", "Lead Agent", "--re", msg_id,
                         "handoff_file=.agent-team/team/handoffs/builder-agent-cart-2026-10-16.md").stdout
        subprocess.run([sys.executable, self.team_py, "leave", "--session", "s-b1"],
                       cwd=self.repo, capture_output=True, text=True, check=True, env=AGENT_ENV)
        self.assertEqual(self.check(reply, "s-b1")[0], 0)                 # the lead checks it after the member left
        self.assertNotEqual(self.new("s-b1", "stood_down", "--to", "Lead Agent", "--re", msg_id,
                                     "handoff_file=x.md", ok=False).returncode, 0)   # but it can't be built after
        shutdown = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-team-shutdown/SKILL.md"))
        for rule in ('team.py pause "<the user\'s reason>"', "Ask the Product Manager Agent last", "**Reply, then leave.**",
                     "commit work in progress on your own branch", "Don't mark it gone",
                     "the open decisions, by their inbox ID", "that the sessions can now be closed",
                     "Only the user decides to mark it gone"):
            self.assertIn(rule, shutdown)
        self.assertIn('follow the team-shutdown skill ("Standing down")', slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md")))
        self.assertIn("run the team-shutdown skill", slurp(os.path.join(self.repo, ".agent-team/skills/a-team/lead-duties.md")))

    def test_the_remind_hook_flags_messages_from_other_sessions_only(self):
        def remind(stdin):
            r = subprocess.run([sys.executable, self.msg_py, "remind"], cwd=self.repo, input=stdin,
                               capture_output=True, text=True, env=AGENT_ENV)
            self.assertEqual(r.returncode, 0, r.stderr)                    # a hook never blocks a prompt
            return r.stdout
        arrived = '<cross-session-message from="uds:/tmp/x.sock" from-session="s-b1">BLOCKED: …</cross-session-message>'
        self.assertIn("msg.py check --from-session", remind(json.dumps({"prompt": arrived})))
        self.assertEqual(remind(json.dumps({"prompt": "please review the plan"})), "")
        self.assertEqual(remind("not json"), "")
        self.assertEqual(remind(json.dumps({"prompt": None})), "")
        log = os.path.join(self.repo, ".agent-team/team/messages.jsonl")
        self.assertFalse(os.path.exists(log) and "received" in slurp(log))   # a reminder never logs a receipt
        self.assertIn("It may not fire for one that arrives while you're working",
                      slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md")))

    def test_numbers_stay_text_and_long_values_come_from_files(self):
        out = self.new("s-b1", "review_request", "--to", "Code Review Agent", "--item", "ITEM-4",
                       "pr=225", "branch=feat/cart", "head_sha=a1b2c3d", 'gates=["npm test"]').stdout
        msg = json.loads(out.split("```json", 1)[1].rsplit("```", 1)[0])
        self.assertEqual(msg["body"]["pr"], "225")                         # text, as the schema says
        self.assertEqual(self.check(out, "s-b1")[0], 0)
        note = os.path.join(self.repo, "note.txt")
        with open(note, "w") as f:
            f.write('The "save cart" button moved; see the plan.\n')
        out = self.new("s-b1", "found", "--to", "Product Manager Agent", "what@=" + note,
                       "where=checkout", "severity=minor").stdout
        msg = json.loads(out.split("```json", 1)[1].rsplit("```", 1)[0])
        self.assertEqual(msg["body"]["what"], 'The "save cart" button moved; see the plan.')
        code, text = self.check("BLOCKED: no json here", "s-b1")
        self.assertEqual(code, 6)
        self.assertIn("including its ```json block", text)

    def test_a_rejected_reply_routes_to_any_member(self):
        hand_written = self.envelope("blocked", {"blocked_by": "x"}, "Builder Agent 1", "Product Manager Agent")
        self.assertEqual(self.check(hand_written, "s-b1")[0], 6)            # invalid, and never logged as sent
        orig = json.loads(hand_written.split("```json", 1)[1].rsplit("```", 1)[0])
        reply = self.new("s-gh", "rejected", "--to", "Builder Agent 1", "--re", orig["id"],
                         "reason=missing body.needs").stdout              # an answer to a message that was never logged
        self.assertEqual(self.check(reply, "s-gh")[0], 0)                # was refused as misrouted

    def open_for(self, *args):
        r = subprocess.run([sys.executable, self.msg_py, "open", "--json", *args], cwd=self.repo,
                           capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_every_request_type_names_what_closes_it(self):
        schema = json.load(open(self.SCHEMA))
        for name, d in schema["$defs"].items():
            for t in d.get("x-answered-by", []):
                self.assertIn(t, schema["$defs"], f"{name}: {t}")
        for name in ("review_request", "merge_request", "question", "reload", "assign", "blocked"):
            self.assertTrue(schema["$defs"][name].get("x-answered-by"), name)
        self.assertIn("open until `review_result`", slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md")))

    def test_open_lists_what_each_member_owes_and_awaits(self):
        sent = self.new("s-b1", "review_request", "--to", "Code Review Agent", "--item", "ITEM-4", "pr=40",
                        "branch=feat/cart", "head_sha=a1b2c3d", 'gates=["npm test"]').stdout
        req = json.loads(sent.split("```json", 1)[1].rsplit("```", 1)[0])
        self.assertEqual(self.check(sent, "s-b1")[0], 0)                  # the Code Review Agent logs its receipt
        builder = self.open_for("--title", "Builder Agent 1")
        reviewer = self.open_for("--title", "Code Review Agent")
        self.assertEqual([r["id"] for r in builder["waiting_on_others"]], [req["id"]])
        self.assertEqual(builder["waiting_on_others"][0]["with"], "Code Review Agent")
        self.assertFalse(builder["waiting_on_others"][0]["acknowledged"])
        self.assertEqual([r["id"] for r in reviewer["asked_of_me"]], [req["id"]])
        ack = self.new("s-rev", "received", "--to", "Builder Agent 1", "--re", req["id"]).stdout
        self.assertEqual(self.check(ack, "s-rev")[0], 0)
        builder = self.open_for("--title", "Builder Agent 1")
        self.assertTrue(builder["waiting_on_others"][0]["acknowledged"])    # acknowledged, still open
        done = self.new("s-rev", "review_result", "--to", "Builder Agent 1", "--item", "ITEM-4", "--re", req["id"],
                        "pr=40", "sha=a1b2c3d", "verdict=approved",
                        "review_file=.agent-team/team/reviews/feat-cart.md", "findings=[]").stdout
        self.assertEqual(self.check(done, "s-rev")[0], 0, done)
        self.assertEqual(self.open_for("--title", "Builder Agent 1")["waiting_on_others"], [])   # the reply closed it
        self.assertEqual(self.open_for("--title", "Code Review Agent")["asked_of_me"], [])
        asked = self.new("s-pm", "decision_needed", "--to", "Lead Agent", "--item", "ITEM-4", "question=Ship without offline?",
                         "recommendation=Yes", "reasons=later slice", "waiting=Builder Agent 1", "stop_and_ask=false").stdout
        asked_id = json.loads(asked.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        self.assertEqual([r["id"] for r in self.open_for("--title", "Lead Agent")["asked_of_me"]], [asked_id])
        self.new("s-lead", "answer", "--to", "Product Manager Agent", "--item", "ITEM-4", "--re", asked_id, "text=Yes, per the user")
        self.assertEqual(self.open_for("--title", "Lead Agent")["asked_of_me"], [])      # the lead's answer closes it
        self.assertEqual(self.open_for("--title", "Product Manager Agent")["waiting_on_others"], [])
        team = self.open_for("--team")
        self.assertEqual({e["member"].split(" · ")[-1] for e in team} >= {"Builder Agent 1", "Code Review Agent", "Lead Agent"}, True)
        r = subprocess.run([sys.executable, self.msg_py, "open"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 2)                                    # no session, no --title
        text = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("## Your notes", text)
        self.assertIn("**What's still open:** `msg.py open`", text)

    def test_the_github_page_shows_each_pr_in_its_stage(self):
        req = lambda pr, branch, hold="null": self.new("s-b1", "merge_request", "--to", "DevOps Agent", f"pr={pr}",
                                                       f"branch={branch}", 'files_touched=["a.py"]', 'gates=["npm test"]',
                                                       "reviewed_sha=a1b2c3d", "worktree=null", f"hold_until={hold}",
                                                       "board_check=null").stdout
        first = json.loads(req("https://github.com/o/r/pull/40", "feat/cart").split("```json", 1)[1].rsplit("```", 1)[0])
        req("https://github.com/o/r/pull/41", "feat/banner </script>")
        req("https://github.com/o/r/pull/42", "feat/later", hold="PR 40 merged")
        self.new("s-gh", "merged", "--to", "Builder Agent 1", "--re", first["id"], "pr=https://github.com/o/r/pull/40", "merge_sha=9f8e7d6")
        self.new("s-gh", "cleanup_done", "--to", "Builder Agent 1", "branch=feat/cart", 'removed=["worktree", "local_branch"]', "kept=null")
        second = [json.loads(l)["msg"] for l in open(os.path.join(self.repo, ".agent-team/team/messages.jsonl"))
                  if '"pull/41"' in l and '"merge_request"' in l][0]
        self.new("s-gh", "merge_blocked", "--to", "Builder Agent 1", "--re", second["id"], "pr=https://github.com/o/r/pull/41",
                 "blocker=conflict", 'files=["a.py"]', "failing_check=null", "log_line=null", "needed=rebase onto main")
        tool = os.path.join(self.repo, ".agent-team/skills/a-team-devops-agent/merges.py")
        r = subprocess.run([sys.executable, tool, "html"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("3 PRs (1 held, 1 blocked, 1 done) -> .agent-team/assets/merges.html", r.stdout)
        page = slurp(os.path.join(self.repo, ".agent-team/assets/merges.html"))
        self.assertNotIn("banner </script>", page)                           # content can't end the script
        data = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))
        stages = {p["pr"].rsplit("/", 1)[1]: p["stage"] for p in data["prs"]}
        self.assertEqual(stages, {"40": "done", "41": "blocked", "42": "held"})
        listed = subprocess.run([sys.executable, tool, "list"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV).stdout
        self.assertTrue(listed.startswith("held\t"), listed)
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        self.assertIn("## Your page", skill)
        self.assertIn("assets.py link merges <link>", skill)

    def test_the_github_page_shows_each_pr_in_its_stage(self):
        def req(pr, branch, hold="null"):
            out = self.new("s-b1", "merge_request", "--to", "DevOps Agent", f"pr={pr}", f"branch={branch}",
                           'files_touched=["a.py"]', 'gates=["npm test"]', "reviewed_sha=a1b2c3d", "worktree=null",
                           f"hold_until={hold}", "board_check=null").stdout
            return json.loads(out.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        first = req("https://github.com/o/r/pull/40", "feat/cart")
        second = req("https://github.com/o/r/pull/41", "feat/banner </script>")
        req("https://github.com/o/r/pull/42", "feat/later", hold="PR 40 merged")
        self.new("s-gh", "merged", "--to", "Builder Agent 1", "--re", first, "pr=https://github.com/o/r/pull/40", "merge_sha=9f8e7d6")
        self.new("s-gh", "cleanup_done", "--to", "Builder Agent 1", "branch=feat/cart", 'removed=["worktree", "local_branch"]', "kept=null")
        self.new("s-gh", "merge_blocked", "--to", "Builder Agent 1", "--re", second, "pr=https://github.com/o/r/pull/41",
                 "blocker=conflict", 'files=["a.py"]', "failing_check=null", "log_line=null", "needed=rebase onto main")
        tool = os.path.join(self.repo, ".agent-team/skills/a-team-devops-agent/merges.py")
        r = subprocess.run([sys.executable, tool, "html"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("3 PRs (1 held, 1 blocked, 1 done) -> .agent-team/assets/merges.html", r.stdout)
        page = slurp(os.path.join(self.repo, ".agent-team/assets/merges.html"))
        self.assertNotIn("banner </script>", page)                           # content can't end the script
        data = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))
        stages = {p["pr"].rsplit("/", 1)[1]: p["stage"] for p in data["prs"]}
        self.assertEqual(stages, {"40": "done", "41": "blocked", "42": "held"})
        listed = subprocess.run([sys.executable, tool, "list"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV).stdout
        self.assertTrue(listed.startswith("held\t"), listed)
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-devops-agent/SKILL.md"))
        self.assertIn("## Your page", skill)
        self.assertIn("assets.py link merges <link>", skill)

    def test_the_design_page_follows_each_item_from_request_to_qa(self):
        self.new("s-pm", "design_request", "--to", "Design Agent", "--item", "ITEM-7", "story_path=docs/product/items/ITEM-7.md",
                 'screens=["Cart"]', 'states=["empty", "saved"]', "waiting=Builder Agent 1")
        self.new("s-pm", "design_request", "--to", "Design Agent", "--item", "ITEM-8", "story_path=docs/product/items/ITEM-8.md",
                 'screens=["Share"]', "states=[]", "waiting=Builder Agent 1")
        briefs = os.path.join(self.repo, ".agent-team/design/briefs")
        os.makedirs(briefs, exist_ok=True)
        with open(os.path.join(briefs, "ITEM-8.md"), "w") as f:
            f.write("# ITEM-8: Share a cart </script>\n\nA share sheet with a link.\n")
        self.new("s-design", "design_approved", "--to", "Product Manager Agent", "--item", "ITEM-7",
                 "reference=https://claude.ai/artifact/X (artboard Cart.dc.html)", "pr=null", 'screens=["Cart"]')
        qa = self.new("s-pm", "design_qa_request", "--to", "Design Agent", "--item", "ITEM-7", "pr=https://github.com/o/r/pull/40",
                      'screens=["Cart"]', "how_to_run=npm run dev").stdout
        qa_id = json.loads(qa.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        self.new("s-design", "design_qa_result", "--to", "Product Manager Agent", "--item", "ITEM-7", "--re", qa_id,
                 "result=differences", 'differences=[{"screen": "Cart", "artboard": "Cart.dc.html", "what": "badge is 2px low"}]')
        tool = os.path.join(self.repo, ".agent-team/skills/a-team-design-agent/screens.py")
        r = subprocess.run([sys.executable, tool, "html"], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 items -> .agent-team/assets/screens.html", r.stdout)
        page = slurp(os.path.join(self.repo, ".agent-team/assets/screens.html"))
        self.assertNotIn("Share a cart </script>", page)                     # content can't end the script
        data = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))
        items = {d["item"]: d for d in data["items"]}
        self.assertEqual((items["ITEM-7"]["stage"], items["ITEM-8"]["stage"]), ("qa_differences", "briefed"))
        self.assertEqual(items["ITEM-7"]["qa"]["differences"][0]["what"], "badge is 2px low")
        self.assertEqual(items["ITEM-7"]["pr"], "https://github.com/o/r/pull/40")
        self.assertEqual(items["ITEM-8"]["brief"]["title"], "ITEM-8: Share a cart </script>")
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-design-agent/SKILL.md"))
        self.assertIn("## Your page", skill)
        self.assertIn("assets.py link screens <link>", skill)

    def test_a_handoff_is_built_from_the_log_and_the_notes(self):
        sent = self.new("s-b1", "merge_request", "--to", "DevOps Agent", "pr=40", "branch=feat/cart",
                        'files_touched=["a.py"]', 'gates=["npm test"]', "reviewed_sha=a1b2c3d",
                        "worktree=../wt/feat-cart", "hold_until=null", "board_check=null").stdout
        self.assertTrue(sent.startswith("MERGE"), sent)
        notes = os.path.join(self.repo, ".agent-team/team/notes")
        self.assertTrue(os.path.isdir(notes))                               # the installer makes the folder
        with open(os.path.join(notes, "builder-agent-1.md"), "w") as f:
            f.write("- 2026-10-17 10:00 Parked at the app check; next: rerun it on Android.\n")
        r = subprocess.run([sys.executable, self.team_py, "handoff", "--session", "s-b1", "--branch", "feat/cart"],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        self.assertEqual(r.returncode, 0, r.stderr)
        rel = r.stdout.strip()
        self.assertTrue(rel.startswith(".agent-team/team/handoffs/builder-agent-1-"), rel)
        text = slurp(os.path.join(self.repo, rel))
        self.assertIn("## Waiting on others", text)
        self.assertIn("`merge_request`", text)
        self.assertIn("to DevOps Agent", text)
        self.assertIn("Parked at the app check", text)
        self.assertIn("- Branch: feat/cart", text)
        standup = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-standup/SKILL.md"))
        self.assertIn("handoff [--item ITEM-n] [--branch B] [--pr URL]", standup)
        self.assertIn("never from memory", standup)
        self.assertIn("run `msg.py open`", standup)

    def test_the_builder_plan_is_a_file_and_the_builds_page_follows_it(self):
        tool = os.path.join(self.repo, ".agent-team/skills/a-team-builder-agent/plan.py")
        plan = lambda *a: subprocess.run([sys.executable, tool, *a], cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV)
        r = plan("new", "ITEM-12", "--branch", "feat/save-cart", "--title", "Save cart </script>")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), ".agent-team/team/plans/ITEM-12.md")
        self.assertNotEqual(plan("new", "ITEM-12", "--branch", "feat/save-cart").returncode, 0)   # never a second plan
        path = os.path.join(self.repo, ".agent-team/team/plans/ITEM-12.md")
        text = slurp(path).replace("|---|---|---|---|---|\n",
                                   "|---|---|---|---|---|\n| 1 | Saved carts list | a list | app check | web-1.png, test_saves_cart |\n")
        with open(path, "w") as f:
            f.write(text)
        self.assertIn("Status: draft", plan("show", "ITEM-12").stdout)
        self.assertEqual(plan("approve", "ITEM-12", "--words", "yes, go ahead").returncode, 0)
        self.assertIn("Status: approved", plan("show", "ITEM-12").stdout)
        self.assertIn("approved: yes, go ahead", slurp(path))
        os.makedirs(os.path.join(self.repo, ".agent-team/team/evidence/ITEM-12"))
        open(os.path.join(self.repo, ".agent-team/team/evidence/ITEM-12/web-1.png"), "w").close()
        self.new("s-b1", "plan_ready", "--to", "Product Manager Agent", "--item", "ITEM-12",
                 "summary=Save cart, 1 criterion", "ref=.agent-team/team/plans/ITEM-12.md")
        asked = self.new("s-b1", "review_request", "--to", "Code Review Agent", "--item", "ITEM-12", "pr=https://github.com/o/r/pull/40",
                         "branch=feat/save-cart", "head_sha=a1b2c3d", 'gates=["npm test"]').stdout
        asked_id = json.loads(asked.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        self.new("s-rev", "review_result", "--to", "Builder Agent 1", "--item", "ITEM-12", "--re", asked_id, "pr=https://github.com/o/r/pull/40",
                 "verdict=changes_needed", "sha=a1b2c3d", "review_file=.agent-team/team/reviews/feat-save-cart.md",
                 'findings=[{"file": "a.py", "line": 3, "issue": "x", "needed": "y", "blocking": true}]')
        r = plan("html")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 plans -> .agent-team/assets/builds.html", r.stdout)
        page = slurp(os.path.join(self.repo, ".agent-team/assets/builds.html"))
        self.assertNotIn("Save cart </script>", page)                         # content can't end the script
        data = json.loads(re.search(r"const DATA = (.*);\n", page).group(1).replace("<\\/", "</"))
        p = data["plans"][0]
        self.assertEqual((p["item"], p["stage"], p["pr"]), ("ITEM-12", "changes", "https://github.com/o/r/pull/40"))
        self.assertEqual(p["criteria"][0]["evidence"], [{"name": "web-1.png", "file": True, "present": True},
                                                        {"name": "test_saves_cart", "file": False, "present": False}])
        self.assertEqual(p["title"], "ITEM-12: Save cart </script>")
        skill = slurp(os.path.join(self.repo, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertIn("plan.py new <item> --branch <branch>", skill)
        self.assertIn("`ref` set to the plan file's path", skill)
        self.assertIn("copied from the plan file", skill)
        self.assertIn("plan.py show <item>", skill)
        self.assertIn("assets.py link builds <link>", skill)

    def test_check_takes_the_message_as_it_arrived_in_one_step(self):
        out = self.new("s-b1", "blocked", "--to", "Product Manager Agent", "--item", "ITEM-12",
                       "blocked_by=no copy", "needs=Design Agent to confirm", "can_continue=true",
                       "continue_with=null").stdout
        for args in (["--text", out], [out]):                               # an argument, summary line and all
            r = subprocess.run([sys.executable, self.msg_py, "check", "--from-session", "s-b1", *args],
                               cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV, stdin=subprocess.DEVNULL)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = subprocess.run([sys.executable, self.msg_py, "check", "--from-session", "s-pm", "--text", out],
                           cwd=self.repo, capture_output=True, text=True, env=AGENT_ENV, stdin=subprocess.DEVNULL)
        self.assertEqual(r.returncode, 6)                                  # the sender is still checked
        with open(os.path.join(self.repo, ".agent-team/team/messages.jsonl")) as f:
            directions = [json.loads(line)["direction"] for line in f]
        self.assertEqual(directions.count("received"), 2)
        team = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("check every message as it arrives, in a burst too", team)
        self.assertIn("Skipping a check raises no error", team)
        self.assertIn("Never put a message's text inside quotes on a command line", team)       # it could run as a command
        self.assertNotIn("--text '", team + slurp(self.msg_py))

    def test_invalid_messages_are_rejected(self):
        missing = self.envelope("blocked", {"blocked_by": "x", "can_continue": False, "continue_with": None},
                                "Builder Agent 1", "Product Manager Agent")
        code, out = self.check(missing, "s-b1")
        self.assertEqual(code, 6)
        self.assertIn("missing needs", out)
        extra = self.envelope("found", {"what": "x", "where": "y", "severity": "huge", "extra": 1},
                              "Builder Agent 1", "Product Manager Agent")
        code, out = self.check(extra, "s-b1")
        self.assertEqual(code, 6)
        self.assertIn("unexpected field extra", out)
        self.assertEqual(self.check("hello, plain text", "s-b1")[0], 6)          # a member must send typed messages
        r = self.new("s-b1", "assign", "--to", "Builder Agent 1", "story_path=x", "plan_path=null", ok=False)
        self.assertIn("not sent", r.stderr)                                        # builders can't assign

    def test_misrouted_and_outside_messages(self):
        wrong_way = self.envelope("blocked", {"blocked_by": "x", "needs": "y", "can_continue": False, "continue_with": None},
                                  "Builder Agent 1", "DevOps Agent")
        self.assertEqual(self.check(wrong_way, "s-b1")[0], 7)
        code, out = self.check("can you help me with something?", "s-guest")
        self.assertEqual(code, 5)
        self.assertIn("outside the contract", out)
        stranger = self.envelope("note", {"text": "hi"}, "Somebody", "Product Manager Agent")
        self.assertEqual(self.check(stranger)[0], 5)

    def test_github_tells_a_builder_only_about_ci_and_cleanup(self):
        self.new("s-gh", "ci_failed", "--to", "Builder Agent 1", "pr=https://github.com/o/r/pull/4", "sha=3f9a2c1",
                 "check=test", "log_line=FAIL totals", "needed=fix and push")
        self.new("s-gh", "cleanup_done", "--to", "Builder Agent 1", "branch=feat/x", 'removed=["worktree"]', "kept=null")
        self.assertNotEqual(self.new("s-rev", "ci_failed", "--to", "Builder Agent 1", "pr=p", "sha=3f9a2c1",
                                     "check=c", "log_line=l", "needed=n", ok=False).returncode, 0)

    def test_the_builder_not_the_reviewer_reports_the_verdict(self):
        self.assertNotEqual(self.new("s-rev", "state", "--to", "Product Manager Agent", "--item", "ITEM-1",
                                     "state=in_review", "pr=null", "evidence=3f9a2c1", ok=False).returncode, 0)
        self.new("s-b1", "state", "--to", "Product Manager Agent", "--item", "ITEM-1", "state=in_review",
                 "pr=null", "evidence=3f9a2c1")

    def test_a_join_carries_a_validated_report(self):
        base = {"persona": "design", "skill_rev": "1a2b3c4d", "current_item": None, "step": None, "handoff": None}
        good = self.envelope("join", dict(base, report={"done": "nothing new", "doing": "idle", "needs": []}),
                             "Design Agent", "Lead Agent")
        self.assertEqual(self.check(good, "s-design")[0], 0)
        bad = self.envelope("join", dict(base, report={"done": "nothing new"}), "Design Agent", "Lead Agent")
        self.assertEqual(self.check(bad, "s-design")[0], 6)            # a report missing doing and needs

    def test_a_merge_request_may_say_the_branch_is_free(self):
        schema = json.load(open(self.SCHEMA))
        body = dict(schema["$defs"]["merge_request"]["x-example"], branch_free_after_merge=True)
        msg = self.envelope("merge_request", body, "Builder Agent 1", "DevOps Agent")
        self.assertEqual(self.check(msg, "s-b1")[0], 0)

    def test_free_text_follows_routes_go_to_pairs_and_replies(self):
        # Builder and Design may exchange factual questions (an explicit free pair).
        q = self.new("s-b1", "question", "--to", "Design Agent", "--item", "ITEM-12", "text=Which copy?", "reply_by=null").stdout
        qid = json.loads(q.split("```json", 1)[1].rsplit("```", 1)[0])["id"]
        self.new("s-design", "answer", "--to", "Builder Agent 1", "--re", qid, "text=The approved one.")
        # Without that named pair, no route lets the Design Agent start a note to a Builder...
        path = os.path.join(self.repo, ".agent-team/skills/a-team/messages.schema.json")
        schema = json.loads(slurp(path))
        schema["x-free-pairs"] = []
        with open(path, "w") as f:
            json.dump(schema, f)
        note = lambda text, ok: self.new("s-design", "note", "--to", "Builder Agent 1", "--item", "ITEM-12", f"text={text}", ok=ok)
        self.assertEqual(note("hi", False).returncode, 1)
        # ...until a 'go to X' triage opens that pair; the blocked member's UNBLOCKED closes it.
        self.new("s-pm", "triage", "--to", "Design Agent", "--item", "ITEM-12", "--re", qid,
                 "action=go_to", "answer=null", "go_to=Builder Agent 1", "ask=which screen it is", "settled_by=null")
        note("Which screen?", True)
        self.new("s-design", "unblocked", "--to", "Product Manager Agent", "--item", "ITEM-12", "how=the builder explained")
        self.assertEqual(note("more", False).returncode, 1)                    # the pair closed with UNBLOCKED

    def test_triage_answer_must_cite_what_settles_it(self):
        r = self.new("s-pm", "triage", "--to", "Builder Agent 1", "--item", "ITEM-12", "--re", "M-20261011-0001",
                     "action=answer", "answer=Ship without offline", "go_to=null", "ask=null", "settled_by=null", ok=False)
        self.assertIn("settled_by", r.stderr)
        self.new("s-pm", "triage", "--to", "Builder Agent 1", "--item", "ITEM-12", "--re", "M-20261011-0001",
                 "action=answer", "answer=Ship without offline", "go_to=null", "ask=null", "settled_by=D12")

    def test_stats(self):
        self.new("s-b1", "blocked", "--to", "Product Manager Agent", "--item", "ITEM-12", "blocked_by=x", "needs=y",
                 "can_continue=false", "continue_with=null")
        self.new("s-b1", "unblocked", "--to", "Product Manager Agent", "--item", "ITEM-12", "how=z")
        self.new("s-b1", "question", "--to", "Product Manager Agent", "text=?", "reply_by=null")
        out = subprocess.run([sys.executable, self.msg_py, "stats"], cwd=self.repo, capture_output=True, text=True,
                             env=AGENT_ENV).stdout
        self.assertIn("blocks: 1, resolved 1, still open 0", out)
        self.assertIn("questions: 1, unanswered 1", out)

    def test_catalog_is_generated_into_the_team_skill(self):
        team = slurp(os.path.join(self.repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertIn("## Messages", team)
        self.assertIn("| `blocked` | @any | @hub |", team)
        self.assertIn("| `relay` | @lead | @any |", team)
        rendered = json.load(open(os.path.join(self.repo, ".agent-team/skills/a-team/messages.schema.json")))
        for name in rendered["$defs"]:
            self.assertIn(f"| `{name}` |", team)                    # one row per type this team uses
        # Claude Design owns this team's design values, so a design-system push can't happen here.
        self.assertNotIn("design_system_push", rendered["$defs"])
        self.assertNotIn("`design_system_push`", team)
        self.assertIn("Free text is also allowed between builder and design", team)


class Presentation(unittest.TestCase):
    """The presentation is written by hand, so its counts and message map are checked against the source."""

    @classmethod
    def setUpClass(cls):
        cls.index = slurp(os.path.join(ROOT, "presentation/index.html"))
        cls.map = slurp(os.path.join(ROOT, "presentation/message-map.html"))
        cls.types = {t: d for t, d in json.loads(slurp(os.path.join(
            SKILL, "templates/skills/team/messages.schema.json")))["$defs"].items() if "x-route" in d}
        cls.manifest = json.loads(slurp(os.path.join(SKILL, "templates/manifest.json")))

    def fact(self, label):
        m = re.search(r'<b class="mono">(\d+)</b><span>' + re.escape(label), self.index)
        self.assertIsNotNone(m, label)
        return int(m.group(1))

    def test_the_message_map_matches_the_schema(self):
        rows = {m["t"]: m for m in json.loads(re.search(r"const MSGS = (\[.*?\]);\n", self.map).group(1))}
        self.assertEqual(set(rows), set(self.types))
        groups = json.loads(re.search(r"const GROUPS = (\[.*?\]);", self.map).group(1))
        labels = re.search(r"const LABEL = \{(.*?)\};", self.map, re.S).group(1)
        for t, d in self.types.items():
            m = rows[t]
            self.assertEqual((m["f"], m["to"], m["line"], m["u"]),
                             (d["x-route"]["from"], d["x-route"]["to"], d["x-summary"], d.get("x-priority") == "urgent"), t)
            self.assertIn(m["g"], groups, t)
            for who in m["f"] + m["to"]:
                self.assertRegex(labels, r'(?<!\w)"?' + re.escape(who) + r'"?:', f"{t}: no label for {who}")

    def test_the_counts_match_the_source(self):
        self.assertEqual(self.fact("message types"), len(self.types))
        self.assertIn(f"One of {len(self.types)} types", self.index)
        self.assertEqual(self.fact("Python tools"), sum(c["src"].endswith(".py") for c in self.manifest["copy"]))
        self.assertEqual(self.fact("areas of interview answers"), len(EXAMPLE))
        shared = {f["out"].split("/")[-2] for f in self.manifest["files"]
                  if f["out"].endswith("/SKILL.md") and f["when"] == "team.enabled"}
        self.assertEqual(self.fact("shared skills"), len(shared))
        reference = slurp(os.path.join(ROOT, "docs/reference.md"))
        for skill in shared:
            self.assertIn(f'<span class="cmd">/{skill}</span>', self.index)
            self.assertIn(f"- `/{skill}`:", reference)
        readme = slurp(os.path.join(ROOT, "README.md"))
        self.assertIn(f"**{len(EXAMPLE['agents'])} agents**", readme)
        self.assertIn(f"**{len(shared)} shared skills**", readme)
        self.assertIn(f"**{len(self.types)} message types", readme)

    def test_the_readme_links_and_images_exist(self):
        for doc in ("README.md", "docs/reference.md"):
            text = slurp(os.path.join(ROOT, doc))
            links = re.findall(r'(?:src|srcset)="([^"]+)"|\]\(([^)]+)\)', text)
            self.assertTrue(links)
            for link in (a or b for a, b in links):
                if link.startswith("http"):
                    continue
                path, _, anchor = link.partition("#")
                target = os.path.normpath(os.path.join(ROOT, os.path.dirname(doc), path)) if path else os.path.join(ROOT, doc)
                self.assertTrue(os.path.exists(target), f"{doc}: {link}")
                if anchor:
                    heads = [h.lower().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", slurp(target), re.M)]
                    self.assertIn(anchor, heads, f"{doc}: {link}")

    def test_the_readme_images_are_current(self):
        images = os.path.join(ROOT, "docs/images")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, os.path.join(images, "build.py"), tmp], check=True, capture_output=True)
            self.assertEqual(sorted(os.listdir(tmp)), sorted(n for n in os.listdir(images) if n.endswith(".svg")))
            for name in os.listdir(tmp):
                self.assertEqual(slurp(os.path.join(tmp, name)), slurp(os.path.join(images, name)),
                                 f"{name} is out of date: run docs/images/build.py")

    def test_only_the_never_relayed_approvals_stay_in_the_agents_session(self):
        self.assertNotIn("A yes passed along from another session doesn't count", self.index)
        self.assertIn("the Lead relays your words", self.index)
        self.assertIn("never relayed: deletions, force-pushes and production writes", self.index)


class TypedMessageSweep(unittest.TestCase):
    """Phase 2: skills speak typed messages, and each team's schema keeps only its own types."""

    OLD_FORMATS = ("`BLOCKED:", "`UNBLOCKED:", "`Received:", "`Found:", "`Shipped:", "`Plan ready for approval:",
                   "`Reviewed: approved at", "`Reload:", "`Reloaded:", "`Standup:", "roster format")

    def test_no_text_protocol_left_in_any_skill(self):
        repo = new_repo()
        run(EXAMPLE, repo)
        for dirpath, _, files in os.walk(os.path.join(repo, ".claude")):
            for name in files:
                if name.endswith(".md"):
                    text = slurp(os.path.join(dirpath, name))
                    for old in self.OLD_FORMATS:
                        self.assertNotIn(old, text, f"{dirpath}/{name}: {old}")
        local = slurp(os.path.join(repo, "CLAUDE.local.md")) + slurp(os.path.join(repo, ".agent-team/team/ROSTER.md"))
        for old in self.OLD_FORMATS:
            self.assertNotIn(old, local, old)

    def test_schema_keeps_only_this_teams_types(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        for agent in ("design", "devops", "reviewer"):
            answers["agents"][agent] = False
        answers["design"]["tool"] = "none"
        run(answers, repo)
        types = set(json.load(open(os.path.join(repo, ".agent-team/skills/a-team/messages.schema.json")))["$defs"])
        for gone in ("design_request", "design_qa_result", "review_request", "merge_request", "design_system_push"):
            self.assertNotIn(gone, types, gone)
        for kept in ("assign", "blocked", "triage", "rollup", "relay", "note", "lead_handover"):
            self.assertIn(kept, types, kept)
        team = slurp(os.path.join(repo, ".agent-team/skills/a-team/SKILL.md"))
        self.assertNotIn("`review_request`", team)
        self.assertNotIn("Free text is also allowed between builder and design", team)


class InstallDetails(unittest.TestCase):
    """What an install says about its own project."""

    def render_with(self, claude_md=False, **changes):
        repo = new_repo()
        if claude_md:
            with open(os.path.join(repo, "CLAUDE.md"), "w") as f:
                f.write("# Project rules\n")
            git(repo, "add", "CLAUDE.md")
            git(repo, "commit", "-q", "-m", "rules")
        answers = copy.deepcopy(EXAMPLE)
        for dotted, value in changes.items():
            section, key = dotted.split("__")
            answers[section][key] = value
        run(answers, repo)
        return repo

    def test_equal_deciders_read_once(self):
        repo = self.render_with(deciders__design="the user")
        local = slurp(os.path.join(repo, "CLAUDE.local.md"))
        self.assertIn("Product and design decisions belong to me.", local)
        builder = slurp(os.path.join(repo, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertIn("Product and design decisions stay with the user.", builder)
        for rel in (".agent-team/skills/a-team-builder-agent/SKILL.md", ".agent-team/skills/a-team-design-agent/SKILL.md", "CLAUDE.local.md"):
            self.assertNotRegex(slurp(os.path.join(repo, rel)), r"the user (and|or) the user|to me, and design decisions to me", rel)

    def test_no_design_system_drops_the_pull_machinery(self):
        repo = new_repo()
        answers = copy.deepcopy(EXAMPLE)
        answers["design"]["claude"]["design_system"] = "none"     # Claude Design, but no design system
        run(answers, repo)
        tool = slurp(os.path.join(repo, ".agent-team/skills/a-team-design-claude/SKILL.md"))
        design = slurp(os.path.join(repo, ".agent-team/skills/a-team-design-agent/SKILL.md"))
        self.assertNotIn("## Pulling the design system", tool)
        self.assertNotIn("Start watching the design system", design)
        self.assertNotIn("PULL.json", design)
        self.assertIn("ask the user which one to use, if any", tool)
        self.assertFalse(os.path.exists(os.path.join(repo, ".agent-team/skills/a-team-design-claude/ds_tool.py")))

    def test_rule_files_named_only_when_present(self):
        without = self.render_with()
        with_md = self.render_with(claude_md=True)
        b0 = slurp(os.path.join(without, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        b1 = slurp(os.path.join(with_md, ".agent-team/skills/a-team-builder-agent/SKILL.md"))
        self.assertIn("The stop-and-ask list in CLAUDE.local.md applies unchanged.", b0)
        self.assertIn("The stop-and-ask list in CLAUDE.md and CLAUDE.local.md applies unchanged.", b1)
        for dirpath, _, files in os.walk(os.path.join(without, ".claude")):
            for name in files:
                if name.endswith(".md"):
                    text = slurp(os.path.join(dirpath, name))
                    self.assertNotIn("CLAUDE.md and", text, name)
                    self.assertNotIn("contradicts CLAUDE.md", text, name)

    def test_inbox_is_rendered_once(self):
        repo = self.render_with()
        inbox = slurp(os.path.join(repo, ".agent-team/team/inbox.md"))
        self.assertIn("## Open", inbox)
        self.assertIn("## Answered", inbox)

    def test_dry_run_shows_the_claude_local_text(self):
        repo = new_repo()
        answers = os.path.join(repo, "answers.json")
        with open(answers, "w") as f:
            json.dump(EXAMPLE, f)
        out = subprocess.run([sys.executable, os.path.join(SKILL, "render.py"), "--answers", answers, "--target", repo,
                              "--dry-run", "--show-sections"], capture_output=True, text=True).stdout
        self.assertIn("----- CLAUDE.local.md (create) -----", out)
        self.assertIn("<!-- agent-team:begin stop-and-ask -->", out)
        self.assertFalse(os.path.exists(os.path.join(repo, "CLAUDE.local.md")))   # still a dry run


class InstallScript(unittest.TestCase):
    def test_links_excludes_and_is_rerunnable(self):
        repo = new_repo()
        script = os.path.join(ROOT, "install.sh")
        for _ in range(2):
            subprocess.run(["bash", script, repo], capture_output=True, text=True, check=True)
        link = os.path.join(repo, ".claude/skills/agent-team")
        self.assertTrue(os.path.islink(link))
        self.assertEqual(os.path.realpath(link), os.path.realpath(SKILL))
        with open(os.path.join(repo, ".git/info/exclude")) as f:
            self.assertEqual(f.read().count("/.claude/skills/agent-team"), 1)
        self.assertEqual(git(repo, "status", "--porcelain"), "")

    def test_refuses_linked_worktree(self):
        repo = new_repo()
        wt = os.path.realpath(tempfile.mkdtemp()) + "/wt"
        git(repo, "worktree", "add", "-q", "-b", "feat/x", wt)
        result = subprocess.run(["bash", os.path.join(ROOT, "install.sh"), wt], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("linked worktree", result.stderr)


if __name__ == "__main__":
    unittest.main()
