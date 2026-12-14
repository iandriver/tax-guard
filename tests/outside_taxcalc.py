"""Outside check: our results against PSL Tax-Calculator, an independent open-source model of federal income tax
(https://github.com/PSLmodels/Tax-Calculator), on random households (tests/outside_households.mjs).

Run:  pip install taxcalc   then   python3 tests/outside_taxcalc.py [households] [year]
Skipped (exit 0) when taxcalc isn't installed, so it never blocks the other tests.

Why it helps: every other test here checks the code against numbers we wrote down from IRS forms. If we misread a
rule, the code and the test can agree and both be wrong. Tax-Calculator was written by other people from the same
law, so agreement on thousands of mixed households is evidence from outside our own reading.

Known, expected gaps (allowed for below, not hidden):
- Tax Table: below $100,000 of taxable income the IRS tax is read from $50 rows of a table; Tax-Calculator uses the
  exact formula. Gap up to about $13 (tax) and $25 (EIC, also read from a table).
- Rounding: we round each line to whole dollars, as the forms do; Tax-Calculator keeps cents. Gap up to $5.
- Ties: when itemizing and the standard deduction give the same tax (often $0), we take the larger deduction and
  Tax-Calculator takes the standard one. Taxable income then differs but the tax doesn't; counted as a tie.
- 2026 top-bracket itemized limit: the law says 2/37 (5.4054%); the draft 2026 Schedule A instructions, which we
  follow and cite, say 5.4%. Gap up to 0.0054% of the limited amount (about $5 per $100,000). Re-check when the
  final instructions come out.
- Households that still have questions (QBI above the Form 8995 limit is typed, not figured) are not compared.
"""
import json, os, subprocess, sys, warnings
warnings.filterwarnings('ignore')
try:
    import pandas as pd, taxcalc as tc
except ImportError:
    print('outside check: skipped (pip install taxcalc to run it)'); sys.exit(0)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
N = int(sys.argv[1]) if len(sys.argv) > 1 else 1500
YEARS = [int(sys.argv[2])] if len(sys.argv) > 2 else [2026, 2025]
MARS = {'single': 1, 'mfj': 2, 'mfs': 3, 'hoh': 4}
# What to compare: our line -> Tax-Calculator variable(s), and the gap allowed (dollars)
PAIRS = [('agi', ['c00100'], 5), ('ssTaxable', ['c02500'], 5), ('seTax', ['setax'], 5), ('deduction', ['standard', 'c04470'], 5),
         ('qbi', ['qbided'], 5), ('ti', ['c04800'], 5), ('tax', ['taxbc'], 5), ('amt', ['c09600'], 5), ('niit', ['niit'], 5),
         ('ctc', ['c07220', 'odc'], 5), ('actc', ['c11070'], 5), ('eic', ['eitc'], 5)]
ITEMIZED_LIMIT = {2026: {'single': 640600, 'hoh': 640600, 'mfj': 768700, 'mfs': 384350}}   # where the 2026 top-bracket limit starts
TABLE = {'tax': 13, 'eic': 25, 'ctc': 13, 'actc': 13}   # extra gap where a $50-row table is used (TI or earned income < $100k)

def run(year):
    env = dict(os.environ, TAX_YEAR=str(year))
    H = json.loads(subprocess.run(['node', os.path.join(ROOT, 'tests', 'outside_households.mjs'), str(N), str(year)], env=env, capture_output=True, text=True, check=True).stdout)
    rows = []
    for h in H:
        k = len(h['kidAges']); mfj = h['st'] == 'mfj'
        rows.append({'RECID': h['id'] + 1, 'MARS': MARS[h['st']], 'XTOT': (2 if mfj else 1) + k, 'n24': k, 'nu18': k, 'nu06': sum(a < 6 for a in h['kidAges']), 'EIC': min(k, 3),
                     'age_head': h['age'], 'age_spouse': h['age'] if mfj else 0,
                     'e00200': h['w'] + h['ws'], 'e00200p': h['w'], 'e00200s': h['ws'], 'pencon_p': 0, 'pencon_s': 0,
                     'e00300': h['intr'], 'e00600': h['div'], 'e00650': h['qd'], 'p23250': h['cg'], 'e01100': 0,
                     'e02400': h['ss'], 'e00900': h['se'], 'e00900p': h['se'],
                     'e18400': h['salt'], 'e18500': h['prop'], 'e19200': h['mort'], 'e19800': h['gifts']})
    rec = tc.Records(data=pd.DataFrame(rows), start_year=year, gfactors=None, weights=None, adjust_ratios=None, exact_calculations=True)
    pol = tc.Policy()
    # Tax-Calculator can model that some people don't claim the EIC or ACTC; turn that off (everybody claims)
    pol.implement_reform({p: {year: 9e99} for p in ('eitc_claim_prob_scale', 'actc_claim_prob_scale')})
    calc = tc.Calculator(policy=pol, records=rec, verbose=False); calc.calc_all()
    want = sorted({v for _, vs, _ in PAIRS for v in vs} | {'standard', 'c04470'})
    by = {int(r.RECID) - 1: r for r in calc.dataframe(['RECID'] + want).itertuples()}
    compared, ties, bad = 0, 0, {k: [] for k, _, _ in PAIRS}
    for h in H:
        if h['q'] or h['stops'] or h['tax'] is None: continue
        compared += 1; r = by[h['id']]
        ordinary = (h['ti'] or 0) - min(h['ti'] or 0, h['qd'] + h['cg'])   # the part taxed at regular rates (from the Tax Table below $100k)
        tie = abs((h['tax'] or 0) - r.taxbc) <= TABLE['tax'] and (h['deduction'] or 0) > r.standard + r.c04470 and r.c04470 == 0
        ties += tie
        for k, vs, tol in PAIRS:
            theirs = sum(getattr(r, v) for v in vs)
            if k in TABLE and ordinary < 100000: tol = TABLE[k]
            if k == 'eic': tol = TABLE['eic']   # the EIC table is used at every income
            if tie and k in ('deduction', 'ti'): continue
            if k in ('deduction', 'ti', 'tax') and year in ITEMIZED_LIMIT and r.c04470 > 0:   # 5.4% vs 2/37 (see above)
                over = max(0, (h['ti'] or 0) + (h['deduction'] or 0) - ITEMIZED_LIMIT[year][h['st']])
                tol += (2 / 37 - 0.054) * min(over, h['deduction'] or 0) * (0.37 if k == 'tax' else 1)
            if abs((h[k] or 0) - theirs) > tol:
                bad[k].append({x: h[x] for x in ('id', 'st', 'age', 'w', 'ws', 'intr', 'div', 'qd', 'cg', 'ss', 'se', 'salt', 'prop', 'mort', 'gifts', 'kidAges')} | {'ours': h[k], 'theirs': round(theirs)})
    return len(H), compared, ties, bad

fail = 0
for y in YEARS:
    n, compared, ties, bad = run(y)
    print(f'{y}: {compared} of {n} households compared with Tax-Calculator {tc.__version__} (the rest still had a question; {ties} deduction ties)')
    for k, v in bad.items():
        print(f'  {k:10s} {compared - len(v)} agree' + (f'; first gap: {v[0]}' if v else ''))
        fail += len(v)
    if compared < 0.8 * n: print('  too few households compared'); fail += 1
print('outside check: ' + ('all agree' if not fail else f'{fail} gaps'))
sys.exit(1 if fail else 0)
