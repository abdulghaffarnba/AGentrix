#!/usr/bin/env bash
# AGentrix installer by AG: installs the `agentrix` command, then runs `agentrix install "$@"`.
#   curl -fsSL https://raw.githubusercontent.com/abdulghaffarnba/AGentrix/main/install.sh | bash -s -- --global
#   curl -fsSL https://raw.githubusercontent.com/abdulghaffarnba/AGentrix/main/install.sh | bash      # current repo

set -euo pipefail

source_url="git+https://github.com/abdulghaffarnba/AGentrix"

if command -v uv >/dev/null 2>&1; then
  uv tool install --force "$source_url"
elif command -v pipx >/dev/null 2>&1; then
  pipx install --force "$source_url"
else
  echo "AGentrix needs uv (https://docs.astral.sh/uv/) or pipx to install. Install one and re-run." >&2
  exit 1
fi

if ! command -v agentrix >/dev/null 2>&1; then
  echo "Installed, but 'agentrix' is not on PATH yet. Run 'uv tool update-shell' or 'pipx ensurepath', then 'agentrix install $*'." >&2
  exit 0
fi

agentrix install "$@"
