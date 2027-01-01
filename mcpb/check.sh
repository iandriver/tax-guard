#!/usr/bin/env bash
# Check the packaged server as a desktop client would, from outside the checkout.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
unzip -q "$1" -d "$work"
cd "$work"
timeout 30 node mcp/server.bundle.mjs > tools.jsonl <<'JSON'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"ci","version":"0"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
JSON
jq -es 'any(.[]; .id == 2 and any(.result.tools[]?; .name == "tax1099_check_answer"))' tools.jsonl
