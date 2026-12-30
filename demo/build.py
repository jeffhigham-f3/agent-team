#!/usr/bin/env python3
"""Install the agent team into the demo project.

  python3 demo/build.py            refresh the installed files in demo/packing-list
  python3 demo/build.py <folder>   make a working copy in <folder>, or update the
                                   team's files in one made earlier

The refresh runs the real installer in a temporary git repo and copies back what
it wrote, so the demo always shows the current templates filled in. Two things
differ from a real install, to make the result the same on every machine: the
project's folder is written as /path/to/packing-list, and state.json (the
hashes an update compares) is left out.

Standard library only; Python 3.9+.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROJECT = os.path.join(HERE, "packing-list")
ANSWERS = os.path.join(HERE, "answers.json")
RENDER = os.path.join(ROOT, "skill", "agent-team", "render.py")
INSTALLED = ("CLAUDE.local.md", ".agent-team", ".claude")       # everything an install writes
NOT_THE_APP = INSTALLED + (".git", "node_modules", "dist", ".DS_Store")
SHOWN_PATH = "/path/to/packing-list"
# A git hook sets these, and they would point our git commands at the wrong repo.
ENV = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")}


def run(*cmd, ok=(0,), **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, env=ENV, **kw)
    if r.returncode not in ok:
        sys.exit(f"{' '.join(cmd)} failed:\n{r.stdout}{r.stderr}")
    return r


def copy_app(target):
    os.makedirs(target, exist_ok=True)
    for name in sorted(set(os.listdir(PROJECT)) - set(NOT_THE_APP)):
        src, dst = os.path.join(PROJECT, name), os.path.join(target, name)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)


def install(target, answers):
    """Exit code 1 means a file was edited there, so its new version went beside it."""
    return run(sys.executable, RENDER, "--answers", answers, "--target", target, ok=(0, 1))


def refresh(out=PROJECT):
    """Replace the installed files in `out` with what the installer writes today."""
    with tempfile.TemporaryDirectory() as tmp:
        repo = os.path.join(os.path.realpath(tmp), "packing-list")
        copy_app(repo)
        run("git", "init", "-q", "-b", "main", repo)
        install(repo, ANSWERS)
        os.remove(os.path.join(repo, ".agent-team", "state.json"))
        for top in INSTALLED:
            path = os.path.join(repo, top)
            files = [path] if os.path.isfile(path) else [os.path.join(d, f) for d, _, names in os.walk(path) for f in names]
            for f in files:
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
                if repo in text:
                    with open(f, "w", encoding="utf-8") as fh:
                        fh.write(text.replace(repo, SHOWN_PATH))
        os.makedirs(out, exist_ok=True)
        for top in INSTALLED:
            old = os.path.join(out, top)
            if os.path.isdir(old):
                shutil.rmtree(old)
            elif os.path.exists(old):
                os.remove(old)
            shutil.move(os.path.join(repo, top), old)


def github_account():
    """The account `gh` is signed in to, or None. Reads its config; no network, no token."""
    try:
        r = subprocess.run(["gh", "config", "get", "-h", "github.com", "user"], capture_output=True, text=True, env=ENV)
    except OSError:
        return None
    return r.stdout.strip() or None


def working_copy(folder):
    target = os.path.realpath(os.path.expanduser(folder))
    saved = os.path.join(target, ".agent-team", "answers.json")
    if os.path.isfile(saved) and os.path.isdir(os.path.join(target, ".git")):
        r = install(target, saved)
        print(r.stdout)
        print(f"Updated the team's files in {target}. Agents that are running need a reload from the Lead.")
        return
    if os.path.isdir(target) and os.listdir(target):
        sys.exit(f"{target} isn't empty, and isn't a demo made earlier. Pick another folder.")
    parent = target
    while not os.path.isdir(parent):
        parent = os.path.dirname(parent)
    if subprocess.run(["git", "-C", parent, "rev-parse"], capture_output=True, env=ENV).returncode == 0:
        sys.exit(f"{target} is inside another git repo. The team needs a repo of its own, so pick a folder outside it.")

    copy_app(target)
    run("git", "init", "-q", "-b", "main", target)
    run("git", "-C", target, "add", "-A")
    run("git", "-C", target, "commit", "-q", "-m", "feat: a packing list")
    run(os.path.join(ROOT, "install.sh"), target)
    with open(ANSWERS, encoding="utf-8") as f:
        answers = json.load(f)
    account = github_account()
    if account:
        answers["git"]["gh_account"] = account
    answers["worktrees"]["dir"] = f"../{os.path.basename(target)}-worktrees"
    os.makedirs(os.path.dirname(saved), exist_ok=True)
    with open(saved, "w", encoding="utf-8") as f:
        json.dump(answers, f, indent=2)
        f.write("\n")
    install(target, saved)
    print(f"The app and its team are in {target}.")
    if not account:
        print(f"gh isn't signed in. After `gh auth login`, put your account name in {saved} "
              "(git.gh_account), then run this command again.")
    print("Next: demo/README.md, \"Run it with real agents\".")


def main():
    args = sys.argv[1:]
    if len(args) > 1 or (args and args[0].startswith("-")):
        sys.exit(__doc__.strip())
    if args:
        working_copy(args[0])
    else:
        refresh()
        print("Refreshed the installed files in demo/packing-list.")


if __name__ == "__main__":
    main()
