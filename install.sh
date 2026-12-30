#!/usr/bin/env bash
# Install the /agent-team skill into a target git project.
#
# The skill is symlinked, not copied, so updating this repo (git pull) updates
# every project that has it. The link is added to the target's
# .git/info/exclude, so it never shows up in the target's git status.
#
# Usage: ./install.sh /path/to/project
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/skill/agent-team"
target="${1:-}"

if [[ -z "$target" ]]; then
  echo "usage: $0 /path/to/project" >&2
  exit 2
fi
target="$(cd "$target" && pwd)"

# Must be the main checkout of a git repo, not a linked worktree: personal
# files live in the main checkout, and worktrees don't see excluded files.
git_dir="$(git -C "$target" rev-parse --git-dir 2>/dev/null)" || {
  echo "not a git repository: $target" >&2
  exit 1
}
common_dir="$(git -C "$target" rev-parse --git-common-dir)"
if [[ "$(cd "$target" && cd "$git_dir" && pwd)" != "$(cd "$target" && cd "$common_dir" && pwd)" ]]; then
  echo "this is a linked worktree; run against the main checkout instead" >&2
  exit 1
fi

dest="$target/.claude/skills/agent-team"
mkdir -p "$target/.claude/skills"

if [[ -L "$dest" ]]; then
  echo "already linked: $dest -> $(readlink "$dest")"
elif [[ -e "$dest" ]]; then
  echo "refusing to overwrite existing $dest (not a symlink)" >&2
  exit 1
else
  ln -s "$src" "$dest"
  echo "linked: $dest -> $src"
fi

# Keep the link out of the target's git without touching its .gitignore.
exclude="$(cd "$target" && cd "$common_dir" && pwd)/info/exclude"
mkdir -p "$(dirname "$exclude")"
touch "$exclude"
line="/.claude/skills/agent-team"
if ! grep -qxF "$line" "$exclude" && ! grep -qxF "$line/" "$exclude"; then
  echo "$line" >> "$exclude"
  echo "excluded: $line"
fi

echo "Next: open a Claude Code session in $target and run /agent-team"
