#!/usr/bin/env python3
"""
Fetch IRS source documents and keep a provenance manifest.

Every download is checked (must really be a PDF), fingerprinted with SHA-256,
and saved under a versioned name. Nothing is ever overwritten. Re-running the
script reports which documents are unchanged and which the IRS has revised,
so every rule you formalize can cite one exact version of its source.

Standard library only. Run:  python3 fetch_irs_sources.py
Output: ./irs_sources/<name>__<hash>.pdf and ./irs_sources/manifest.json
Exit code is 1 if any download failed, so it works in cron or CI.
--only name1,name2 fetches just those entries.
"""
import hashlib
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# (short name, URL). Add or remove lines here.
SOURCES = [
    # Tax year 2026 inflation-adjusted amounts (brackets, deductions, credits)
    ("rp-25-32", "https://www.irs.gov/pub/irs-drop/rp-25-32.pdf"),
    # Tax year 2026 IRS e-file test returns (drafts; the IRS revises these)
    ("ats-2026-s1", "https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-1-09222026.pdf"),
    ("ats-2026-s2", "https://www.irs.gov/pub/irs-efile/1040-mef-ats-%20scenario-2-09222026.pdf"),
    ("ats-2026-s3", "https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-3-09222026.pdf"),
    ("ats-2026-s4", "https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-4-09222026.pdf"),
    ("ats-2026-s5", "https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-5-09222026.pdf"),
    ("ats-2026-s6", "https://www.irs.gov/pub/irs-efile/1040-mef-ats-scenario-6-09222026.pdf"),
    # Draft 2026 Form 1040 and instructions (drafts; the IRS revises these)
    ("f1040-draft", "https://www.irs.gov/pub/irs-dft/f1040--dft.pdf"),
    ("i1040gi-draft", "https://www.irs.gov/pub/irs-dft/i1040gi--dft.pdf"),
    ("i1040sb-draft", "https://www.irs.gov/pub/irs-dft/i1040sb--dft.pdf"),
    ("f1040sb-draft", "https://www.irs.gov/pub/irs-dft/f1040sb--dft.pdf"),
    # 1099 layer 1: interest and dividends (payer instructions say what each box means)
    ("i1099int", "https://www.irs.gov/pub/irs-pdf/i1099int.pdf"),
    ("i1099int-draft", "https://www.irs.gov/pub/irs-dft/i1099int--dft.pdf"),
    ("f1099int", "https://www.irs.gov/pub/irs-pdf/f1099int.pdf"),
    ("i1099div", "https://www.irs.gov/pub/irs-pdf/i1099div.pdf"),
    ("i1099div-draft", "https://www.irs.gov/pub/irs-dft/i1099div--dft.pdf"),
    ("f1099div", "https://www.irs.gov/pub/irs-pdf/f1099div.pdf"),
    # Rules the 1099 boxes route into
    ("p550", "https://www.irs.gov/pub/irs-pdf/p550.pdf"),
    ("i1116", "https://www.irs.gov/pub/irs-pdf/i1116.pdf"),
    ("i1040sd", "https://www.irs.gov/pub/irs-pdf/i1040sd.pdf"),
    ("i8949", "https://www.irs.gov/pub/irs-pdf/i8949.pdf"),
    ("i6251", "https://www.irs.gov/pub/irs-pdf/i6251.pdf"),
    ("i8960", "https://www.irs.gov/pub/irs-pdf/i8960.pdf"),
    ("p1212", "https://www.irs.gov/pub/irs-pdf/p1212.pdf"),
    # 2026 drafts of the rules the 1099 boxes route into
    ("p550-draft", "https://www.irs.gov/pub/irs-dft/p550--dft.pdf"),
    ("i1116-draft", "https://www.irs.gov/pub/irs-dft/i1116--dft.pdf"),
    ("i6251-draft", "https://www.irs.gov/pub/irs-dft/i6251--dft.pdf"),
    ("i8960-draft", "https://www.irs.gov/pub/irs-dft/i8960--dft.pdf"),
    ("i8995-draft", "https://www.irs.gov/pub/irs-dft/i8995--dft.pdf"),
    ("f8995-draft", "https://www.irs.gov/pub/irs-dft/f8995--dft.pdf"),
    ("f6251-draft", "https://www.irs.gov/pub/irs-dft/f6251--dft.pdf"),
    ("f8960-draft", "https://www.irs.gov/pub/irs-dft/f8960--dft.pdf"),
    ("i8801-draft", "https://www.irs.gov/pub/irs-dft/i8801--dft.pdf"),
    ("f6251-2025", "https://www.irs.gov/pub/irs-prior/f6251--2025.pdf"),
    ("f8960-2025", "https://www.irs.gov/pub/irs-prior/f8960--2025.pdf"),
    ("i8801-2025", "https://www.irs.gov/pub/irs-prior/i8801--2025.pdf"),
    # Layer 15: education credits (Form 8863), Form 1098-T, student loan interest (Form 1098-E)
    # Form 8863 (2026) is final in irs-prior (posted 2026-11-17, same text as the 2026-04-28 draft); keep the draft too.
    ("f8863-2026", "https://www.irs.gov/pub/irs-prior/f8863--2026.pdf"),
    ("f8863-draft", "https://www.irs.gov/pub/irs-dft/f8863--dft.pdf"),
    ("i8863-draft", "https://www.irs.gov/pub/irs-dft/i8863--dft.pdf"),
    ("f8863-2025", "https://www.irs.gov/pub/irs-prior/f8863--2025.pdf"),
    ("i8863-2025", "https://www.irs.gov/pub/irs-prior/i8863--2025.pdf"),
    # Pub. 970: only the 2025 edition exists. irs-dft/p970--dft.pdf is still the 2025 draft (Jan 27, 2026);
    # add ("p970-draft", "https://www.irs.gov/pub/irs-dft/p970--dft.pdf") only once the IRS posts the 2026 draft,
    # or port_rules_2025.py's X-draft -> X-2025 mapping will treat a 2025 text as the 2026 source.
    ("p970-2025", "https://www.irs.gov/pub/irs-prior/p970--2025.pdf"),
    # irs-pdf/f1098t.pdf and f1098e.pdf are the 2026 editions today; pin the stable irs-prior copies (byte-identical).
    ("f1098t-2026", "https://www.irs.gov/pub/irs-prior/f1098t--2026.pdf"),
    ("f1098t-2025", "https://www.irs.gov/pub/irs-prior/f1098t--2025.pdf"),
    ("f1098e-2026", "https://www.irs.gov/pub/irs-prior/f1098e--2026.pdf"),
    ("f1098e-2025", "https://www.irs.gov/pub/irs-prior/f1098e--2025.pdf"),
    # irs-dft/i1098et--dft.pdf is already the 2027 edition; the 2026 one is in irs-prior.
    ("i1098et-2026", "https://www.irs.gov/pub/irs-prior/i1098et--2026.pdf"),
    ("i1098et-2025", "https://www.irs.gov/pub/irs-prior/i1098et--2025.pdf"),
    # Already pinned and also cited: i1040gi-draft, i1040gi-2025, f1040-draft, f1040-2025, f1040s1-draft,
    # f1040s1-2025, f1040s3-draft, f1040s3-2025, i1040s8812-draft, i1040s8812-2025, rp-25-32, rp-24-40.
    ("i1040sd-draft", "https://www.irs.gov/pub/irs-dft/i1040sd--dft.pdf"),
    ("f1040s1-draft", "https://www.irs.gov/pub/irs-dft/f1040s1--dft.pdf"),
    ("f1040s3-draft", "https://www.irs.gov/pub/irs-dft/f1040s3--dft.pdf"),
    # 1099 layer 2: sales of stock, funds and digital assets
    ("i8949-draft", "https://www.irs.gov/pub/irs-dft/i8949--dft.pdf"),
    ("f8949-draft", "https://www.irs.gov/pub/irs-dft/f8949--dft.pdf"),
    ("f1040sd-draft", "https://www.irs.gov/pub/irs-dft/f1040sd--dft.pdf"),
    # irs-pdf/f1099b.pdf is already the 2027 form; the 2026 form lives under irs-prior
    ("f1099b-2026", "https://www.irs.gov/pub/irs-prior/f1099b--2026.pdf"),
    ("f1099da", "https://www.irs.gov/pub/irs-pdf/f1099da.pdf"),
    ("i1099b-draft", "https://www.irs.gov/pub/irs-dft/i1099b--dft.pdf"),
    ("i1099da", "https://www.irs.gov/pub/irs-pdf/i1099da.pdf"),
    # Layer 3: itemized deductions (Schedule A)
    ("f1040sa-draft", "https://www.irs.gov/pub/irs-dft/f1040sa--dft.pdf"),
    ("i1040sca-draft", "https://www.irs.gov/pub/irs-dft/i1040sca--dft.pdf"),
    ("p936-draft", "https://www.irs.gov/pub/irs-dft/p936--dft.pdf"),
    ("f1098", "https://www.irs.gov/pub/irs-pdf/f1098.pdf"),
    ("i1098", "https://www.irs.gov/pub/irs-pdf/i1098.pdf"),
    ("p526", "https://www.irs.gov/pub/irs-pdf/p526.pdf"),
    ("p502", "https://www.irs.gov/pub/irs-pdf/p502.pdf"),
    # Layer 4: W-2 wages and AGI
    ("iw2w3-draft", "https://www.irs.gov/pub/irs-dft/iw2w3--dft.pdf"),
    ("fw2-draft", "https://www.irs.gov/pub/irs-dft/fw2--dft.pdf"),
    ("iw2w3", "https://www.irs.gov/pub/irs-pdf/iw2w3.pdf"),
    ("p525-draft", "https://www.irs.gov/pub/irs-dft/p525--dft.pdf"),
    ("i8959-draft", "https://www.irs.gov/pub/irs-dft/i8959--dft.pdf"),
    ("f8959-draft", "https://www.irs.gov/pub/irs-dft/f8959--dft.pdf"),
    ("f1040s1a-draft", "https://www.irs.gov/pub/irs-dft/f1040s1a--dft.pdf"),
    # Layer 5: Form 1099-R retirement distributions
    ("i1099r-draft", "https://www.irs.gov/pub/irs-dft/i1099r--dft.pdf"),
    # the irs-dft 1099-R form is already the 2027 edition; use the 2026 one
    ("f1099r-2026", "https://www.irs.gov/pub/irs-prior/f1099r--2026.pdf"),
    ("p590b-draft", "https://www.irs.gov/pub/irs-dft/p590b--dft.pdf"),
    ("p575-draft", "https://www.irs.gov/pub/irs-dft/p575--dft.pdf"),
    ("i5329-draft", "https://www.irs.gov/pub/irs-dft/i5329--dft.pdf"),
    ("f5329-draft", "https://www.irs.gov/pub/irs-dft/f5329--dft.pdf"),
    ("i8606-draft", "https://www.irs.gov/pub/irs-dft/i8606--dft.pdf"),
    ("f8606-draft", "https://www.irs.gov/pub/irs-dft/f8606--dft.pdf"),
    # Layer 6: Social Security benefits (SSA-1099 itself is on ssa.gov, outside the allowlist; Pub. 915 describes its boxes)
    ("p915-draft", "https://www.irs.gov/pub/irs-dft/p915--dft.pdf"),
    # Layer 9: self-employment (1099-NEC, Schedule C, Schedule SE)
    ("f1040sc-draft", "https://www.irs.gov/pub/irs-dft/f1040sc--dft.pdf"),
    ("i1040sc-draft", "https://www.irs.gov/pub/irs-dft/i1040sc--dft.pdf"),
    ("f1040sse-draft", "https://www.irs.gov/pub/irs-dft/f1040sse--dft.pdf"),
    ("i1040sse-draft", "https://www.irs.gov/pub/irs-dft/i1040sse--dft.pdf"),
    ("f1040s2-draft", "https://www.irs.gov/pub/irs-dft/f1040s2--dft.pdf"),
    ("i1099mec-draft", "https://www.irs.gov/pub/irs-dft/i1099mec--dft.pdf"),
    ("f1099nec-draft", "https://www.irs.gov/pub/irs-dft/f1099nec--dft.pdf"),
    ("f1099nec-2026", "https://www.irs.gov/pub/irs-prior/f1099nec--2026.pdf"),
    ("p334-draft", "https://www.irs.gov/pub/irs-dft/p334--dft.pdf"),
    ("i461-draft", "https://www.irs.gov/pub/irs-dft/i461--dft.pdf"),
    # Prior-year intake: final 2025 forms (fillable), to read a filed 2025 return
    ("f1040-2025", "https://www.irs.gov/pub/irs-prior/f1040--2025.pdf"),
    ("f1040s1-2025", "https://www.irs.gov/pub/irs-prior/f1040s1--2025.pdf"),
    ("f1040s2-2025", "https://www.irs.gov/pub/irs-prior/f1040s2--2025.pdf"),
    ("f1040sb-2025", "https://www.irs.gov/pub/irs-prior/f1040sb--2025.pdf"),
    ("f1040sc-2025", "https://www.irs.gov/pub/irs-prior/f1040sc--2025.pdf"),
    ("f1040sd-2025", "https://www.irs.gov/pub/irs-prior/f1040sd--2025.pdf"),
    ("f1040sse-2025", "https://www.irs.gov/pub/irs-prior/f1040sse--2025.pdf"),
    ("f8606-2025", "https://www.irs.gov/pub/irs-prior/f8606--2025.pdf"),
    # Tax year 2025 rule set (final 2025 instructions; checks last year's return)
    ("rp-24-40", "https://www.irs.gov/pub/irs-drop/rp-24-40.pdf"),
    ("n-25-05", "https://www.irs.gov/pub/irs-drop/n-25-05.pdf"),
    ("i1040gi-2025", "https://www.irs.gov/pub/irs-prior/i1040gi--2025.pdf"),
    ("i1040sca-2025", "https://www.irs.gov/pub/irs-prior/i1040sca--2025.pdf"),
    ("f1040sa-2025", "https://www.irs.gov/pub/irs-prior/f1040sa--2025.pdf"),
    ("f1040s1a-2025", "https://www.irs.gov/pub/irs-prior/f1040s1a--2025.pdf"),
    ("i1040sse-2025", "https://www.irs.gov/pub/irs-prior/i1040sse--2025.pdf"),
    ("iw2w3-2025", "https://www.irs.gov/pub/irs-prior/iw2w3--2025.pdf"),
    ("p915-2025", "https://www.irs.gov/pub/irs-prior/p915--2025.pdf"),
    ("p590b-2025", "https://www.irs.gov/pub/irs-prior/p590b--2025.pdf"),
    ("i8606-2025", "https://www.irs.gov/pub/irs-prior/i8606--2025.pdf"),
    ("i1040sd-2025", "https://www.irs.gov/pub/irs-prior/i1040sd--2025.pdf"),
    ("i1040sc-2025", "https://www.irs.gov/pub/irs-prior/i1040sc--2025.pdf"),
    ("f8959-2025", "https://www.irs.gov/pub/irs-prior/f8959--2025.pdf"),
    ("i8959-2025", "https://www.irs.gov/pub/irs-prior/i8959--2025.pdf"),
    ("i8960-2025", "https://www.irs.gov/pub/irs-prior/i8960--2025.pdf"),
    ("p936-2025", "https://www.irs.gov/pub/irs-prior/p936--2025.pdf"),
    ("i1116-2025", "https://www.irs.gov/pub/irs-prior/i1116--2025.pdf"),
    ("i1040sb-2025", "https://www.irs.gov/pub/irs-prior/i1040sb--2025.pdf"),
    ("p334-2025", "https://www.irs.gov/pub/irs-prior/p334--2025.pdf"),
    ("i461-2025", "https://www.irs.gov/pub/irs-prior/i461--2025.pdf"),
    ("i1099mec-2025", "https://www.irs.gov/pub/irs-prior/i1099mec--2025.pdf"),
    ("f1040s3-2025", "https://www.irs.gov/pub/irs-prior/f1040s3--2025.pdf"),
    ("f8995-2025", "https://www.irs.gov/pub/irs-prior/f8995--2025.pdf"),
    # Prediction markets / gambling / section 1256 (layer 10)
    ("f6781-2025", "https://www.irs.gov/pub/irs-prior/f6781--2025.pdf"),
    ("f6781-draft", "https://www.irs.gov/pub/irs-dft/f6781--dft.pdf"),
    ("p529", "https://www.irs.gov/pub/irs-pdf/p529.pdf"),
    ("p525-2025", "https://www.irs.gov/pub/irs-prior/p525--2025.pdf"),
    ("f8275", "https://www.irs.gov/pub/irs-pdf/f8275.pdf"),
    ("i8275", "https://www.irs.gov/pub/irs-pdf/i8275.pdf"),
    ("f8949-2025", "https://www.irs.gov/pub/irs-prior/f8949--2025.pdf"),
    ("f1099b-2025", "https://www.irs.gov/pub/irs-prior/f1099b--2025.pdf"),
    ("f1099r-2025", "https://www.irs.gov/pub/irs-prior/f1099r--2025.pdf"),
    ("f1099nec-2025", "https://www.irs.gov/pub/irs-prior/f1099nec--2025.pdf"),
    ("i8995-2025", "https://www.irs.gov/pub/irs-prior/i8995--2025.pdf"),
    ("i6251-2025", "https://www.irs.gov/pub/irs-prior/i6251--2025.pdf"),
    ("i5329-2025", "https://www.irs.gov/pub/irs-prior/i5329--2025.pdf"),
    ("f5329-2025", "https://www.irs.gov/pub/irs-prior/f5329--2025.pdf"),
    ("fw2-2025", "https://www.irs.gov/pub/irs-prior/fw2--2025.pdf"),
    # Later layers: retirement, nonemployee pay
    ("i1099b", "https://www.irs.gov/pub/irs-pdf/i1099b.pdf"),
    ("i1099r", "https://www.irs.gov/pub/irs-pdf/i1099r.pdf"),
    ("i1099mec", "https://www.irs.gov/pub/irs-pdf/i1099mec.pdf"),
    # Layer 11: family credits (child tax credit, earned income credit, child and dependent care)
    ("f1040s8812-2025", "https://www.irs.gov/pub/irs-prior/f1040s8--2025.pdf"),
    ("i1040s8812-2025", "https://www.irs.gov/pub/irs-prior/i1040s8--2025.pdf"),
    ("f1040s8812-draft", "https://www.irs.gov/pub/irs-dft/f1040s8--dft.pdf"),
    ("i1040s8812-draft", "https://www.irs.gov/pub/irs-dft/i1040s8--dft.pdf"),
    ("f1040sei-2025", "https://www.irs.gov/pub/irs-prior/f1040sei--2025.pdf"),
    ("f1040sei-draft", "https://www.irs.gov/pub/irs-dft/f1040sei--dft.pdf"),
    ("p596-2025", "https://www.irs.gov/pub/irs-prior/p596--2025.pdf"),
    ("p596-draft", "https://www.irs.gov/pub/irs-dft/p596--dft.pdf"),
    ("f2441-2025", "https://www.irs.gov/pub/irs-prior/f2441--2025.pdf"),
    ("i2441-2025", "https://www.irs.gov/pub/irs-prior/i2441--2025.pdf"),
    ("f2441-draft", "https://www.irs.gov/pub/irs-dft/f2441--dft.pdf"),
    ("i2441-draft", "https://www.irs.gov/pub/irs-dft/i2441--dft.pdf"),
    ("p501-2025", "https://www.irs.gov/pub/irs-prior/p501--2025.pdf"),
    ("p501-draft", "https://www.irs.gov/pub/irs-dft/p501--dft.pdf"),
    ("p503-2025", "https://www.irs.gov/pub/irs-prior/p503--2025.pdf"),
    ("p503-draft", "https://www.irs.gov/pub/irs-dft/p503--dft.pdf"),
    # Layer 12: Form 1099-K, Form 1099-MISC, HSAs (Form 8889, 1099-SA)
    ("f8889-2025", "https://www.irs.gov/pub/irs-prior/f8889--2025.pdf"),
    ("i8889-2025", "https://www.irs.gov/pub/irs-prior/i8889--2025.pdf"),
    ("f8889-draft", "https://www.irs.gov/pub/irs-dft/f8889--dft.pdf"),
    ("i8889-draft", "https://www.irs.gov/pub/irs-dft/i8889--dft.pdf"),
    ("p969-2025", "https://www.irs.gov/pub/irs-prior/p969--2025.pdf"),
    ("p969-draft", "https://www.irs.gov/pub/irs-dft/p969--dft.pdf"),
    ("f1099sa", "https://www.irs.gov/pub/irs-pdf/f1099sa.pdf"),
    ("i1099sa-2025", "https://www.irs.gov/pub/irs-prior/i1099sa--2025.pdf"),
    ("i1099sa-draft", "https://www.irs.gov/pub/irs-dft/i1099sa--dft.pdf"),
    ("f1099k-2026", "https://www.irs.gov/pub/irs-prior/f1099k--2026.pdf"),
    # Rev. March 2024: the edition issued for 2024 and 2025 (irs-prior names it by its first year)
    ("f1099k-2025", "https://www.irs.gov/pub/irs-prior/f1099k--2024.pdf"),
    ("i1099k", "https://www.irs.gov/pub/irs-pdf/i1099k.pdf"),
    ("i1099k-draft", "https://www.irs.gov/pub/irs-dft/i1099k--dft.pdf"),
    ("f1099misc-2025", "https://www.irs.gov/pub/irs-prior/f1099msc--2025.pdf"),
    ("f1099misc-2026", "https://www.irs.gov/pub/irs-prior/f1099msc--2026.pdf"),
    ("i1099mec-2025", "https://www.irs.gov/pub/irs-prior/i1099mec--2025.pdf"),
    ("p525-2025", "https://www.irs.gov/pub/irs-prior/p525--2025.pdf"),
    ("i5329-2025", "https://www.irs.gov/pub/irs-prior/i5329--2025.pdf"),
    # Layer 16 (2026-12-12): Roth IRA payouts (Form 8606 Part III, Form 5329 Part I), underpayment penalty (Form 2210),
    # next year's estimated tax (Form 1040-ES). The 2026 Form 5329 and its instructions are final (irs-prior).
    # The 2026 Form 2210 is a draft; its instructions are not out yet (irs-dft/i2210--dft.pdf is still the 2025 draft).
    ("f5329-2026", "https://www.irs.gov/pub/irs-prior/f5329--2026.pdf"),
    ("i5329-2026", "https://www.irs.gov/pub/irs-prior/i5329--2026.pdf"),
    ("f2210-draft", "https://www.irs.gov/pub/irs-dft/f2210--dft.pdf"),
    ("f2210-2025", "https://www.irs.gov/pub/irs-prior/f2210--2025.pdf"),
    ("i2210-2025", "https://www.irs.gov/pub/irs-prior/i2210--2025.pdf"),
    # Form 1040-ES (2026) is for 2026 estimated tax: the "next year" of a 2025 return. The 2027 edition comes out in January 2027.
    ("f1040es-2026", "https://www.irs.gov/pub/irs-prior/f1040es--2026.pdf"),
    ("p505-2026", "https://www.irs.gov/pub/irs-prior/p505--2026.pdf"),
    # Underpayment interest rates for the Form 2210 rate periods of tax year 2026 (Apr 2026 - Apr 2027).
    # 2nd quarter 2026: Rev. Rul. 2026-5 (IRB 2026-8); 3rd: Rev. Rul. 2026-10 (IRB 2026-22); 4th: Rev. Rul. 2026-15 (IRB 2026-36);
    # 1st quarter 2027: Rev. Rul. 2026-25 (IR-2026-144). Tax year 2025's rates (7%) are printed in the 2025 Form 2210 instructions.
    ("irb26-08", "https://www.irs.gov/pub/irs-irbs/irb26-08.pdf"),
    ("irb26-22", "https://www.irs.gov/pub/irs-irbs/irb26-22.pdf"),
    ("irb26-36", "https://www.irs.gov/pub/irs-irbs/irb26-36.pdf"),
    ("rr-26-25", "https://www.irs.gov/pub/irs-drop/rr-26-25.pdf"),
    # Final 2026 versions (published 2026-12-01 onward; found by tools/check_irs_updates.py on 2026-12-12).
    # 2026 rules cite these in place of the drafts where the quote is unchanged.
    ("f1040-2026", "https://www.irs.gov/pub/irs-prior/f1040--2026.pdf"),
    ("f1040s1-2026", "https://www.irs.gov/pub/irs-prior/f1040s1--2026.pdf"),
    ("f1040s1a-2026", "https://www.irs.gov/pub/irs-prior/f1040s1a--2026.pdf"),
    ("f1040s2-2026", "https://www.irs.gov/pub/irs-prior/f1040s2--2026.pdf"),
    ("f1040s3-2026", "https://www.irs.gov/pub/irs-prior/f1040s3--2026.pdf"),
    ("f1040sb-2026", "https://www.irs.gov/pub/irs-prior/f1040sb--2026.pdf"),
    ("f1040sc-2026", "https://www.irs.gov/pub/irs-prior/f1040sc--2026.pdf"),
    ("f1040sei-2026", "https://www.irs.gov/pub/irs-prior/f1040sei--2026.pdf"),
    ("f1040sse-2026", "https://www.irs.gov/pub/irs-prior/f1040sse--2026.pdf"),
    ("f6781-2026", "https://www.irs.gov/pub/irs-prior/f6781--2026.pdf"),
    ("f8606-2026", "https://www.irs.gov/pub/irs-prior/f8606--2026.pdf"),
    ("f8889-2026", "https://www.irs.gov/pub/irs-prior/f8889--2026.pdf"),
    ("f8960-2026", "https://www.irs.gov/pub/irs-prior/f8960--2026.pdf"),
    ("i1040sb-2026", "https://www.irs.gov/pub/irs-prior/i1040sb--2026.pdf"),
    ("i1040sc-2026", "https://www.irs.gov/pub/irs-prior/i1040sc--2026.pdf"),
    ("i1040sse-2026", "https://www.irs.gov/pub/irs-prior/i1040sse--2026.pdf"),
    ("i1099k-2026", "https://www.irs.gov/pub/irs-prior/i1099k--2026.pdf"),
    ("i1099mec-2026", "https://www.irs.gov/pub/irs-prior/i1099mec--2026.pdf"),
    ("i1099r-2026", "https://www.irs.gov/pub/irs-prior/i1099r--2026.pdf"),
    ("i1099sa-2026", "https://www.irs.gov/pub/irs-prior/i1099sa--2026.pdf"),
    ("i1099b-2026", "https://www.irs.gov/pub/irs-prior/i1099b--2026.pdf"),
    ("i1099int-2026", "https://www.irs.gov/pub/irs-prior/i1099int--2026.pdf"),
    ("i8606-2026", "https://www.irs.gov/pub/irs-prior/i8606--2026.pdf"),
    ("i8959-2026", "https://www.irs.gov/pub/irs-prior/i8959--2026.pdf"),
    ("iw2w3-2026", "https://www.irs.gov/pub/irs-prior/iw2w3--2026.pdf"),
    ("p596-2026", "https://www.irs.gov/pub/irs-prior/p596--2026.pdf"),
    ("p915-2026", "https://www.irs.gov/pub/irs-prior/p915--2026.pdf"),
    ("f8959-2026", "https://www.irs.gov/pub/irs-prior/f8959--2026.pdf"),
    # Layers 17-19 (2026-12-13): Form 8801 (credit for prior-year AMT), the rest of Form 5329, Schedule E rentals with
    # Form 8582's $25,000 allowance and residential rental depreciation (Pub. 946 Table A-6). Finals where the IRS has them.
    ("f8801-2026", "https://www.irs.gov/pub/irs-prior/f8801--2026.pdf"),
    ("f8801-2025", "https://www.irs.gov/pub/irs-prior/f8801--2025.pdf"),
    ("f1040se-2026", "https://www.irs.gov/pub/irs-prior/f1040se--2026.pdf"),
    ("f1040se-2025", "https://www.irs.gov/pub/irs-prior/f1040se--2025.pdf"),
    ("i1040se-2026", "https://www.irs.gov/pub/irs-prior/i1040se--2026.pdf"),
    ("i1040se-2025", "https://www.irs.gov/pub/irs-prior/i1040se--2025.pdf"),
    ("f8582-2026", "https://www.irs.gov/pub/irs-prior/f8582--2026.pdf"),
    ("f8582-2025", "https://www.irs.gov/pub/irs-prior/f8582--2025.pdf"),
    ("i8582-draft", "https://www.irs.gov/pub/irs-dft/i8582--dft.pdf"),
    ("i8582-2025", "https://www.irs.gov/pub/irs-prior/i8582--2025.pdf"),
    ("p527-2025", "https://www.irs.gov/pub/irs-prior/p527--2025.pdf"),
    ("p925-2025", "https://www.irs.gov/pub/irs-prior/p925--2025.pdf"),
    ("p946-2025", "https://www.irs.gov/pub/irs-prior/p946--2025.pdf"),
    ("p590a-draft", "https://www.irs.gov/pub/irs-dft/p590a--dft.pdf"),
    ("p590a-2025", "https://www.irs.gov/pub/irs-prior/p590a--2025.pdf"),
    # IRA contribution limits and Roth income ranges: Notice 2025-67 (2026), Notice 2024-80 (2025)
    ("n-25-67", "https://www.irs.gov/pub/irs-drop/n-25-67.pdf"),
    ("n-24-80", "https://www.irs.gov/pub/irs-drop/n-24-80.pdf"),
    # 2024 amounts (AMT exemption, rate break, capital gain breakpoints) that the 2025 Form 8801 uses: Rev. Proc. 2023-34
    ("rp-23-34", "https://www.irs.gov/pub/irs-drop/rp-23-34.pdf"),
    # More final 2026 versions, posted 2026-11-09 to 2026-12-31 (found 2027-01-01).
    ("f1040s8812-2026", "https://www.irs.gov/pub/irs-prior/f1040s8--2026.pdf"),
    ("i1040s8812-2026", "https://www.irs.gov/pub/irs-prior/i1040s8--2026.pdf"),
    ("f1040sd-2026", "https://www.irs.gov/pub/irs-prior/f1040sd--2026.pdf"),
    ("f2441-2026", "https://www.irs.gov/pub/irs-prior/f2441--2026.pdf"),
    ("i2441-2026", "https://www.irs.gov/pub/irs-prior/i2441--2026.pdf"),
    ("f6251-2026", "https://www.irs.gov/pub/irs-prior/f6251--2026.pdf"),
    ("i6251-2026", "https://www.irs.gov/pub/irs-prior/i6251--2026.pdf"),
    ("f8995-2026", "https://www.irs.gov/pub/irs-prior/f8995--2026.pdf"),
    ("i8995-2026", "https://www.irs.gov/pub/irs-prior/i8995--2026.pdf"),
    ("i8582-2026", "https://www.irs.gov/pub/irs-prior/i8582--2026.pdf"),
    ("i8801-2026", "https://www.irs.gov/pub/irs-prior/i8801--2026.pdf"),
    ("i8889-2026", "https://www.irs.gov/pub/irs-prior/i8889--2026.pdf"),
    ("i461-2026", "https://www.irs.gov/pub/irs-prior/i461--2026.pdf"),
    ("p503-2026", "https://www.irs.gov/pub/irs-prior/p503--2026.pdf"),
    # Identity Protection PIN: the application (who can use it, and that the IRS calls to verify) and the scam warning
    ("f15227", "https://www.irs.gov/pub/irs-pdf/f15227.pdf"),
    ("p5477", "https://www.irs.gov/pub/irs-pdf/p5477.pdf"),
    ("p5027", "https://www.irs.gov/pub/irs-pdf/p5027.pdf"),
]
OUT = Path(__file__).resolve().parent / "irs_sources"
MANIFEST = OUT / "manifest.json"
USER_AGENT = "irs-source-fetcher/1.0 (personal tax research)"
PAUSE_SECONDS = 1.0  # be polite to irs.gov


def fetch(url, tries=4):
    """Download with retries and backoff. 404/410 fail immediately."""
    last_error = None
    for attempt in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read(), resp.headers
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                raise
            last_error = e
        except (urllib.error.URLError, TimeoutError) as e:
            last_error = e
        time.sleep(2 ** attempt)
    raise last_error


def is_placeholder(body):
    r = subprocess.run(["pdftotext", "-l", "1", "-", "-"], input=body, capture_output=True)
    return b"IRS.GOV Placeholder page" in r.stdout


def main():
    OUT.mkdir(exist_ok=True)
    manifest = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    changed = failed = 0

    only = None
    if "--only" in sys.argv:   # --only a,b,c: fetch just these (adding new sources without re-checking every other one)
        only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
    for name, url in SOURCES:
        if only is not None and name not in only:
            continue
        try:
            body, headers = fetch(url)
        except Exception as e:
            print(f"FAIL     {name}: {e}")
            failed += 1
            continue

        # Servers sometimes return an HTML error page with status 200.
        if not body.startswith(b"%PDF"):
            print(f"FAIL     {name}: response is not a PDF (starts {body[:15]!r})")
            failed += 1
            continue

        # The IRS sometimes takes a document down for rework and serves a one-page "Placeholder page" PDF at its
        # address (the 2026 Form 8606 instructions, December 2026). Keep the version already pinned.
        if is_placeholder(body):
            print(f"PULLED   {name}: the IRS is serving a placeholder page; kept the pinned version")
            continue

        sha = hashlib.sha256(body).hexdigest()
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = manifest.setdefault(name, {"url": url, "versions": []})
        entry["url"] = url
        versions = entry["versions"]

        if versions and versions[-1]["sha256"] == sha:
            versions[-1]["last_checked"] = now
            print(f"same     {name}")
        else:
            path = OUT / f"{name}__{sha[:10]}.pdf"
            path.write_bytes(body)
            versions.append({
                "sha256": sha,
                "bytes": len(body),
                "file": path.name,
                "first_seen": now,
                "last_checked": now,
                "server_last_modified": headers.get("Last-Modified"),
                "server_etag": headers.get("ETag"),
            })
            label = "NEW     " if len(versions) == 1 else "CHANGED "
            print(f"{label} {name} -> {path.name}")
            changed += 1

        time.sleep(PAUSE_SECONDS)

    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print(f"\n{changed} new or changed, {failed} failed. Manifest: {MANIFEST}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
