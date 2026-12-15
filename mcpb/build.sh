#!/usr/bin/env bash
# Build tax-guard.mcpb (a one-click install file for the Claude desktop app) from this checkout.
# It holds exactly what the npm package holds, plus mcpb/manifest.json and the icon.
# Usage: mcpb/build.sh OUT_DIR
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
out=$(mkdir -p "$1" && cd "$1" && pwd)
work=$(mktemp -d)
(cd "$root" && npm pack --silent --pack-destination "$work" >/dev/null)
tar -xzf "$work"/tax-guard-*.tgz -C "$work"
cp "$root/mcpb/manifest.json" "$work/package/manifest.json"
cp "$root/.claude-plugin/icon.png" "$work/package/icon.png"
npx -y @anthropic-ai/mcpb@2 validate "$work/package/manifest.json"
npx -y @anthropic-ai/mcpb@2 pack "$work/package" "$out/tax-guard.mcpb"
rm -rf "$work"
