#!/usr/bin/env bash
set -euo pipefail

SKIPCAP_MCP_PACKAGE="skipcap-mcp@0.1.3"
PLAYWRIGHT_MCP_PACKAGE="${PLAYWRIGHT_MCP_PACKAGE:-@playwright/mcp@0.0.88}"

if [[ -z "${SKIPCAP_API_KEY:-}" ]]; then
  echo "Error: export SKIPCAP_API_KEY before running this script." >&2
  exit 1
fi

for cmd in npx claude; do
  if ! command -v "${cmd}" >/dev/null 2>&1; then
    echo "Error: required command '${cmd}' was not found on PATH." >&2
    exit 1
  fi
done

MAX_TASKS="${SKIPCAP_MAX_TASKS:-25}"
WAIT_SECONDS="${SKIPCAP_WAIT_SECONDS:-45}"

if [[ ! "${MAX_TASKS}" =~ ^[0-9]+$ ]]; then
  echo "Error: SKIPCAP_MAX_TASKS must be a non-negative integer." >&2
  exit 1
fi

if [[ ! "${WAIT_SECONDS}" =~ ^[0-9]+$ ]] || (( WAIT_SECONDS < 10 || WAIT_SECONDS > 280 )); then
  echo "Error: SKIPCAP_WAIT_SECONDS must be an integer between 10 and 280." >&2
  exit 1
fi

echo "Verifying ${SKIPCAP_MCP_PACKAGE}..."
# Run --version without passing SKIPCAP_API_KEY in the child environment.
env -u SKIPCAP_API_KEY npx -y "${SKIPCAP_MCP_PACKAGE}" --version

echo "Registering skipcap MCP server in Claude Code (user scope)..."
claude mcp add \
  --env SKIPCAP_API_KEY="${SKIPCAP_API_KEY}" \
  --env SKIPCAP_MAX_TASKS="${MAX_TASKS}" \
  --env SKIPCAP_WAIT_SECONDS="${WAIT_SECONDS}" \
  --transport stdio \
  --scope user \
  skipcap -- npx -y "${SKIPCAP_MCP_PACKAGE}"

echo "Registering Playwright MCP server in Claude Code (user scope)..."
claude mcp add \
  --transport stdio \
  --scope user \
  playwright -- npx -y "${PLAYWRIGHT_MCP_PACKAGE}"

echo "Done. Restart Claude Code and run skipcap_list_types to verify."
