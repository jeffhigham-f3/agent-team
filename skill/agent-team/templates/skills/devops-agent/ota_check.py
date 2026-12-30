#!/usr/bin/env python3
"""Can a fix ship over the air, as a Shorebird patch on a store release?

  ota_check.py RELEASE_TAG [REF] [--json]
      Compare REF (default: the remote's default branch, as fetched) with the
      store release's tag, and list every changed path that an over-the-air
      patch can't carry. Exit 0 when the change is eligible, 3 when it isn't.

A Shorebird patch replaces the app's Dart code (and its assets) on a release
already in the stores. It can't change native code, the native parts of
plugins, the build's settings or the SDK version. Those need a store
release. This tool is strict: anything that might need one refuses the patch,
and a store patch release (x.y.Z+1) is proposed instead.

Refused:
  - ios/, android/, macos/, windows/, linux/: native code and build settings;
  - pubspec.yaml and pubspec.lock: dependencies, whose plugins may be native,
    and the SDK environment;
  - the files that pin the SDK version, listed in ota.json beside this tool
    (from the install's answers, release.sdk_files);
  - shorebird.yaml: the app's Shorebird settings;
  - packages/<name>/ios/ and the like: a local plugin's native code.

Everything else (lib/, assets/, tests, docs) can ship over the air.

Standard library only; Python 3.9+.
"""

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NATIVE_DIRS = ("ios/", "android/", "macos/", "windows/", "linux/")


def sdk_files():
    path = os.path.join(HERE, "ota.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [x for x in json.load(f).get("sdk_files", []) if x]


SDK_FILES = sdk_files()
REASONS = (
    (lambda p: p.startswith(NATIVE_DIRS), "native code or build settings"),
    (lambda p: p in ("pubspec.yaml", "pubspec.lock"), "dependencies or the SDK environment"),
    (lambda p: any(p == f or p.startswith(f.rstrip("/") + "/") for f in SDK_FILES), "the SDK version"),
    (lambda p: p == "shorebird.yaml", "the app's Shorebird settings"),
    (lambda p: re.match(r"(packages|plugins)/[^/]+/(ios|android|macos|windows|linux)/", p) is not None,
     "a local plugin's native code"),
)


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def default_ref():
    try:
        head = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD").strip()
        return head or "HEAD"
    except subprocess.CalledProcessError:
        return "HEAD"


def check(tag, ref):
    changed = [p for p in git("diff", "--name-only", f"{tag}..{ref}").splitlines() if p]
    refused = []
    for path in changed:
        why = next((reason for test, reason in REASONS if test(path)), None)
        if why:
            refused.append({"path": path, "why": why})
    return {"tag": tag, "ref": ref, "changed": len(changed), "refused": refused, "eligible": not refused}


def main(argv):
    as_json = "--json" in argv
    args = [a for a in argv if a != "--json"]
    if not 1 <= len(args) <= 2:
        sys.stderr.write(__doc__)
        return 2
    tag, ref = args[0], (args[1] if len(args) == 2 else default_ref())
    try:
        git("rev-parse", "--verify", f"{tag}^{{commit}}")
    except subprocess.CalledProcessError:
        sys.stderr.write(f"ota_check.py: no tag or commit {tag}; fetch tags first (git fetch --tags)\n")
        return 2
    result = check(tag, ref)
    if as_json:
        print(json.dumps(result, indent=2))
    elif result["eligible"]:
        print(f"eligible: {result['changed']} changed files since {tag}, all Dart code, assets or docs")
    else:
        print(f"not eligible for an over-the-air patch on {tag}; propose a store patch release instead:")
        for r in result["refused"]:
            print(f"  {r['path']}: {r['why']}")
    return 0 if result["eligible"] else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
