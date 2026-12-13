#!/usr/bin/env python3
"""Refresh the tax-guard plugin folder from this project.
Usage: python3 tools/build_plugin.py /path/to/tax-guard   (needs `npm i --no-save esbuild` once)
Copies only what the server needs at run time, bundles the server and its npm
libraries into mcp/server.bundle.mjs, and rewrites THIRD_PARTY_LICENSES.txt.
The plugin's own files (README, LICENSE, .claude-plugin/, .mcp.json, package.json) are left alone."""
import json, os, re, shutil, subprocess, sys
SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DST = os.path.abspath(sys.argv[1])
NM = os.path.join(SRC, 'node_modules')
for d in ('engine', 'graph', 'build', 'skills', 'irs_sources', 'mcp'):
    shutil.rmtree(os.path.join(DST, d), ignore_errors=True)
for d in ('engine', 'graph', 'skills'):
    shutil.copytree(os.path.join(SRC, d), os.path.join(DST, d))
os.makedirs(os.path.join(DST, 'build'))
for f in ('rules.json', 'rules_2025.json'):   # the server reads only these; the rest of build/ is working files
    shutil.copy(os.path.join(SRC, 'build', f), os.path.join(DST, 'build'))
os.makedirs(os.path.join(DST, 'mcp')); os.makedirs(os.path.join(DST, 'irs_sources'))
for f in ('engine.mjs', 'fill2025_fields.json', 'prior2025_fields.json'):   # engine.mjs stays separate: it is imported once per tax year (engine.mjs?year=2025)
    shutil.copy(os.path.join(SRC, 'mcp', f), os.path.join(DST, 'mcp'))
man = json.load(open(os.path.join(SRC, 'irs_sources', 'manifest.json')))
for doc in json.load(open(os.path.join(SRC, 'mcp', 'fill2025_fields.json'))):   # only the blank forms the filler writes on
    shutil.copy(os.path.join(SRC, 'irs_sources', man[doc]['versions'][-1]['file']), os.path.join(DST, 'irs_sources'))
shutil.copy(os.path.join(SRC, 'irs_sources', 'manifest.json'), os.path.join(DST, 'irs_sources'))
meta = os.path.join(DST, '.meta.json')
subprocess.run([os.path.join(NM, '.bin', 'esbuild'), os.path.join(SRC, 'mcp', 'server.mjs'), '--bundle', '--platform=node', '--format=esm',
                '--target=node20', '--outfile=' + os.path.join(DST, 'mcp', 'server.bundle.mjs'), '--external:./engine.mjs*',
                '--external:../engine/factgraph.js', '--legal-comments=none', '--log-level=error', '--metafile=' + meta,
                "--banner:js=import { createRequire as __cr } from 'node:module'; const require = __cr(import.meta.url);"], check=True)
pk = sorted({m.group(1) for f in json.load(open(meta))['inputs'] if (m := re.match(r'.*?node_modules/((?:@[^/]+/)?[^/]+)/', f))})
os.remove(meta)
out = ['Third-party code bundled into mcp/server.bundle.mjs, with each license as shipped.\n']
for p in pk:
    j = json.load(open(os.path.join(NM, p, 'package.json')))
    lic = next(x for x in sorted(os.listdir(os.path.join(NM, p))) if x.upper().startswith(('LICEN', 'COPYING')))
    out += ['=' * 72, f"{p} {j['version']} ({j.get('license')})", '=' * 72, open(os.path.join(NM, p, lic), encoding='utf-8').read().strip(), '']
open(os.path.join(DST, 'THIRD_PARTY_LICENSES.txt'), 'w').write('\n'.join(out) + '\n')
print(f'{len(pk)} bundled packages; plugin refreshed at {DST}')
