#!/usr/bin/env python3
"""
The scheduled IRS check: has anything we rely on changed at the IRS since the last check?

Run it in a scratch copy of the project (it pins new downloads into irs_sources/, which is the point,
but the person decides whether a new release ships them):

  python3 tools/check_irs_updates.py [--report build/irs_update_report.md] [--state irs_check_state.json]

--state keeps what earlier runs already reported, so a final form is news once, not every week.

Steps:
  1. fetch_irs_sources.py: downloads every pinned IRS document and keeps any new version beside the old.
  2. Which documents got a new version in THIS run.
  3. tools/irs_changes.py revisions: for those, which of our rules quote them, and whether each quote
     survived (TOUCHED = quote gone or an amount changed).
  4. Finals watch: for every document we pin as a draft, is the final for that tax year out at
     irs.gov/pub/irs-pdf/? (The draft URL can stay up after the final appears, so step 1 alone misses it.)
  5. The quote and amount checks for both years.

Exit code: 0 nothing new, 10 something changed (read the report), 1 the check itself failed.
Needs the network (irs.gov); the tax tool itself never does.
"""
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAN = ROOT / 'irs_sources' / 'manifest.json'
UA = {'User-Agent': 'tax-guard-source-check/1.0'}


def run(cmd, timeout=1800):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).strip()


def versions():
    m = json.loads(MAN.read_text())
    return {k: [v['sha256'] for v in e['versions']] for k, e in m.items()}


def first_page_year(pdf_bytes):
    with tempfile.NamedTemporaryFile(suffix='.pdf') as f:
        f.write(pdf_bytes); f.flush()
        t = subprocess.run(['pdftotext', '-l', '1', f.name, '-'], capture_output=True, text=True).stdout
    years = re.findall(r'\b(20[2-3]\d)\b', t[:1500])
    return max(set(years), key=years.count) if years else None


# Our name for a document when the IRS file name differs. Without this the 2026 Schedule 8812 went unnoticed.
IRS_FILE = {'f1040s8812': 'f1040s8', 'i1040s8812': 'i1040s8'}


def finals_watch(tax_year):
    """Drafts we pin whose final for tax_year is now at irs-pdf."""
    out = []
    m = json.loads(MAN.read_text())
    for name in sorted(k for k in m if k.endswith('-draft')):
        base = name[:-len('-draft')]
        if f'{base}-{tax_year}' in m:
            continue   # final already pinned
        irs = IRS_FILE.get(base, base)
        # The final can appear in either place first (2026: Form 8959 was in irs-prior before irs-pdf).
        for url in (f'https://www.irs.gov/pub/irs-prior/{irs}--{tax_year}.pdf', f'https://www.irs.gov/pub/irs-pdf/{irs}.pdf'):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                    data = r.read()
            except Exception:   # not every draft has a final yet
                continue
            if data[:4] == b'%PDF' and first_page_year(data) == str(tax_year):
                out.append({'draft': name, 'final_url': url}); break
    return out


def main():
    report = ROOT / 'build' / 'irs_update_report.md'
    if '--report' in sys.argv:
        report = Path(sys.argv[sys.argv.index('--report') + 1])
    # From October the IRS is finishing this year's forms; until then, filing season works on last year's.
    tax_year = date.today().year if date.today().month >= 10 else date.today().year - 1
    before = versions()
    code, fetch_out = run([sys.executable, 'fetch_irs_sources.py'])
    after = versions()
    new = sorted(k for k in after if after[k] != before.get(k))
    added = sorted(k for k in after if k not in before)
    changes_code, changes_out = run([sys.executable, 'tools/irs_changes.py', 'revisions'])
    touched = []
    if new:
        block = None
        for line in changes_out.splitlines():
            if line.startswith('== '):
                block = line[3:].split(':')[0]
            elif block in new and 'TOUCHED' in line:
                touched.append(f'{block}: {line.strip()}')
    finals = finals_watch(tax_year)
    checks = {}
    for label, cmd in [('quotes 2026', ['tools/check_quotes.py']), ('quotes 2025', ['tools/check_quotes.py', '--year', '2025']),
                       ('amounts 2026', ['tools/check_params.py']), ('amounts 2025', ['tools/check_params.py', '2025'])]:
        c, o = run([sys.executable, *cmd])
        checks[label] = 'pass' if c == 0 else 'FAIL: ' + (o.splitlines()[-1] if o else '')
    state_file = Path(sys.argv[sys.argv.index('--state') + 1]) if '--state' in sys.argv else None
    prior = json.loads(state_file.read_text()) if state_file and state_file.exists() else {}
    seen_finals = set(prior.get('finals', []))
    fresh_finals = [f for f in finals if f['draft'] not in seen_finals]
    # Only news counts: a final already reported last time isn't reported again.
    changed = bool(new or fresh_finals or touched or code or any(v != 'pass' for v in checks.values()))
    if state_file:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps({'checked': date.today().isoformat(), 'finals': sorted(seen_finals | {f['draft'] for f in finals})}, indent=1))
    L = [f'# IRS source check, {date.today().isoformat()}', '',
         f'Result: {"something changed, see below" if changed else "nothing new"}.', '',
         f'- Documents with a new version this run: {", ".join(new) or "none"}',
         f'- Rules whose quote or amount is affected: {len(touched)}']
    L += [f'  - {t}' for t in touched]
    L += [f'- Finals published for tax year {tax_year} that we still pin as drafts: {len(finals)} ({len(fresh_finals)} new since the last check)']
    L += [f'  - {f["draft"]}: {f["final_url"]}{" (new)" if f in fresh_finals else ""}' for f in finals]
    L += ['- Checks: ' + '; '.join(f'{k} {v}' for k, v in checks.items())]
    if code:
        L += [f'- Some downloads failed (exit {code}): ' + fetch_out[-400:]]
    if new:
        L += ['', '## Change finder output for the new versions', '', '```']
        keep = False
        for line in changes_out.splitlines():
            if line.startswith('== '):
                keep = line[3:].split(':')[0] in new
            if keep and not line.startswith('   ok'):
                L.append(line)
        L += ['```']
    L += ['', 'Next steps when something changed: pin the finals (add them to fetch_irs_sources.py), run '
          '`python3 tools/irs_changes.py year` for the full list, update rules and params, run the tests, then set '
          'RULES_CHECKED and PENDING_IRS in mcp/freshness.mjs and release a new version.']
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('\n'.join(L) + '\n')
    print('\n'.join(L))
    if added:
        print('new manifest entries:', ', '.join(added))
    sys.exit(10 if changed else 0)


if __name__ == '__main__':
    main()
