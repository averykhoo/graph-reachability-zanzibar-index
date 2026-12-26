#!/bin/bash
# ci.sh "message" : commits every changed or new path of the worktree, by path
cd /tmp/claude-0/s/625499367457/scratchpad/wtseam; m="$1"
new=$(git ls-files -o --exclude-standard); [ -n "$new" ] && git add -- $new
git commit -q -o $(git diff --name-only HEAD) -m "$m

Session: 2026-12-23a
Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01NTUtEFBVzqMLqzkHSoeD2X" && git log --oneline | head -1
