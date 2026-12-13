#!/usr/bin/env python3
"""Refresh the tax-guard repository with the whole project, so anyone can rerun the checks the README claims.
Usage: python3 tools/build_repo.py /path/to/tax-guard   (needs `npm i --no-save esbuild` once)

1. tools/build_plugin.py writes what the server needs at run time and the bundle (mcp/server.bundle.mjs).
2. This adds the sources and checks: rules/, params/, tools/, tests/, docs/, the MCP server sources, every
   pinned IRS document, and the notes. The FDX sample files are not copied (their publisher doesn't allow
   redistribution); tests/fetch_tdx_samples.sh downloads them.
3. package.json `files` keeps the npm package small: only the blank forms the filler writes on ship there.
The repo's own files (README, LICENSE, .claude-plugin/, .github/, server.json, package.json fields other than
`files`) are left alone."""
import json, os, shutil, subprocess, sys
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.path.abspath(sys.argv[1])
subprocess.run([sys.executable, os.path.join(SRC, 'tools', 'build_plugin.py'), DST], check=True)
skip = shutil.ignore_patterns('__pycache__', '*.pyc', 'node_modules', 'tdx', '.DS_Store')
for d in ('rules', 'params', 'tools', 'tests', 'docs'):
    shutil.rmtree(os.path.join(DST, d), ignore_errors=True)
    shutil.copytree(os.path.join(SRC, d), os.path.join(DST, d), ignore=skip)
for f in ('fetch_irs_sources.py', 'sources.md', 'design.md'):
    shutil.copy(os.path.join(SRC, f), DST)
for f in os.listdir(os.path.join(SRC, 'mcp')):   # server sources next to the bundle, so the bundle can be rebuilt and compared
    if f.endswith('.mjs') and f != 'server.bundle.mjs':
        shutil.copy(os.path.join(SRC, 'mcp', f), os.path.join(DST, 'mcp'))
runtime = sorted(os.listdir(os.path.join(DST, 'irs_sources')))   # what build_plugin copied: the filler's blank forms + manifest
for f in os.listdir(os.path.join(SRC, 'irs_sources')):
    if f.endswith('.pdf') or f.endswith('.json') or f.endswith('.txt'):
        shutil.copy(os.path.join(SRC, 'irs_sources', f), os.path.join(DST, 'irs_sources'))
pj = os.path.join(DST, 'package.json')
pkg = json.load(open(pj))
pkg['files'] = ['mcp/server.bundle.mjs', 'mcp/engine.mjs', 'mcp/fill2025_fields.json', 'mcp/prior2025_fields.json', 'engine/', 'graph/',
                'build/rules.json', 'build/rules_2025.json', 'skills/', 'PRIVACY.md', 'THIRD_PARTY_LICENSES.txt'] + [f'irs_sources/{f}' for f in runtime]
json.dump(pkg, open(pj, 'w'), indent=2); open(pj, 'a').write('\n')
print(f'repo refreshed at {DST}: sources, tests and {len(os.listdir(os.path.join(DST, "irs_sources")))} IRS files; npm package ships {len(runtime)} of them')
