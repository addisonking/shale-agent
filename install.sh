#!/bin/sh
# puts the agent next to the app's own data with its own python, so it doesn't run out of a checkout.
# Shale picks this up automatically unless spoken commands are turned off in Settings (or `command` overrides it)
set -e
cd "$(dirname "$0")"
to="$(dscl . -read "/Users/$(id -un)" NFSHomeDirectory | cut -d' ' -f2-)/Library/Application Support/shale-agent"
mkdir -p "$to" && chmod 700 "$to"
cp sky.py agent.py button.py guard.py speech.py backend.py quirks.py keep.py console.py player.py pointer.py controls.py hands.py mcp_server.py pyproject.toml uv.lock run mcp "$to/"
(cd "$to" && uv sync -q --frozen --no-dev)
echo "$to/run"
