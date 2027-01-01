#!/usr/bin/env python3
"""
Do the checks actually catch errors? Plant one realistic mistake at a time in a
scratch copy of the project and confirm the matching check fails.
"""
import shutil, subprocess, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
MUTANTS = [
    ("invented citation wording", "rules/1099div.yaml", "Box 1b. Shows the portion of the amount in box 1a", "Box 1b. Shows the amount in addition to box 1a", ["python3", "tools/check_quotes.py"]),
    ("Schedule B threshold misread as $1,000", "params/ty2026.yaml", "schedule_b: {value: 1500", "schedule_b: {value: 1000", ["python3", "tools/check_params.py"]),
    ("2025 zero-rate cap used for 2026", "params/ty2026.yaml", "zero_rate_max:    {single: 49450", "zero_rate_max:    {single: 48350", ["python3", "tools/check_params.py"]),
    ("capital loss limit misread as $4,000", "params/ty2026.yaml", "capital_loss_limit: {value: 3000", "capital_loss_limit: {value: 4000", ["python3", "tools/check_params.py"]),
    ("RSU quote reworded", "rules/sales.yaml", "Increase your basis by any amount you included in income", "Increase your basis by any amount you received", ["python3", "tools/check_quotes.py"]),
    ("SALT cap misread as $40,500", "params/ty2026.yaml", "salt: {cap: 40400", "salt: {cap: 40500", ["python3", "tools/check_params.py"]),
    ("charity floor quote reworded", "rules/scheduleA.yaml", "you can only deduct charitable contributions that are more than 0.5%", "you can only deduct charitable contributions that are more than 1%", ["python3", "tools/check_quotes.py"]),
    ("SALT phase-down rate read as 20%", "params/ty2026.yaml", "phase_rate: 0.30", "phase_rate: 0.20", ["node", "tests/scenarios.test.mjs"]),
    ("12% bracket base off by $10", "params/ty2026.yaml", "- {floor: 50400,  rate: 0.22, base: 5800,      subtraction: 5288.00}\n    - {floor: 105700, rate: 0.24, base: 17966,     subtraction: 7402.00}\n    - {floor: 201775, rate: 0.32, base: 41024,     subtraction: 23544.00}\n    - {floor: 256225, rate: 0.35, base: 58448,     subtraction: 31230.75}\n    - {floor: 640600",
     "- {floor: 50400,  rate: 0.22, base: 5810,      subtraction: 5288.00}\n    - {floor: 105700, rate: 0.24, base: 17966,     subtraction: 7402.00}\n    - {floor: 201775, rate: 0.32, base: 41024,     subtraction: 23544.00}\n    - {floor: 256225, rate: 0.35, base: 58448,     subtraction: 31230.75}\n    - {floor: 640600", ["python3", "tools/check_params.py"]),
    ("2025 social security maximum ($10,918) used for 2026", "params/ty2026.yaml", "ss_max_tax: {value: 11439", "ss_max_tax: {value: 10918", ["python3", "tools/check_params.py"]),
    ("2025 deferral limit ($23,500) used for 2026", "params/ty2026.yaml", "elective_deferral_limit: {value: 24500", "elective_deferral_limit: {value: 23500", ["python3", "tools/check_params.py"]),
    ("nonqualified pension quote flipped", "rules/w2.yaml", "Form W-2, do not include this", "Form W-2, include this", ["python3", "tools/check_quotes.py"]),
    ("2025 QCD limit ($108,000) used for 2026", "params/ty2026.yaml", "qcd_limit: {value: 111000", "qcd_limit: {value: 108000", ["python3", "tools/check_params.py"]),
    ("IRA line 4a quote flipped", "rules/1099r.yaml", "line 4b;\n      don’t make an entry", "line 4b;\n      make an entry", ["python3", "tools/check_quotes.py"]),
    ("Social Security base amount misread as $20,000", "params/ty2026.yaml", "base_amount: {mfj: 32000, other: 25000", "base_amount: {mfj: 32000, other: 20000", ["python3", "tools/check_params.py"]),
    ("worksheet quote changed from line 2a to 2b", "rules/ssa.yaml", "quote: Enter the amount, if any, from Form 1040 or 1040-SR, line 2a", "quote: Enter the amount, if any, from Form 1040 or 1040-SR, line 2b", ["python3", "tools/check_quotes.py"]),
    ("tips cap misread as $20,000", "params/ty2026.yaml", "tips_max: {value: 25000", "tips_max: {value: 20000", ["python3", "tools/check_params.py"]),
    ("2025 wage base ($176,100) used on Schedule SE", "params/ty2026.yaml", "ss_wage_base: {value: 184500, sources: [f1040sse-2026", "ss_wage_base: {value: 176100, sources: [f1040sse-2026", ["python3", "tools/check_params.py"]),
    ("Schedule SE quote changed to 92.5%", "rules/selfemployment.yaml", "multiply line 3 by 92.35% (0.9235)", "multiply line 3 by 92.5% (0.925)", ["python3", "tools/check_quotes.py"]),
    ("tips step rounding quote flipped to 'increase'", "rules/schedule1a.yaml", "isn't a whole number, decrease the result", "isn't a whole number, increase the result", ["python3", "tools/check_quotes.py"]),
    ("2025 qualifying relative income limit ($5,200) used for 2026", "params/ty2026.yaml", "qualifying_relative_income: {value: 5300", "qualifying_relative_income: {value: 5200", ["python3", "tools/check_params.py"]),
    ("EIC maximum for three children off by $10", "params/ty2026.yaml", "max_credit: [664, 4427, 7316, 8231]", "max_credit: [664, 4427, 7316, 8241]", ["python3", "tools/check_params.py"]),
    ("2025 child care rate (35% start) used for 2026", "params/ty2026.yaml", "rate: {start: 0.50,", "rate: {start: 0.35,", ["python3", "tools/check_params.py"]),
    ("HSA self-only limit left at 2025's $4,300", "params/ty2026.yaml", "limit: {self_only: 4400", "limit: {self_only: 4300", ["python3", "tools/check_params.py"]),
    ("HSA quote: employer contributions said to go on line 2", "rules/other_forms.yaml", "are treated as employer contributions and are not included on line 2.", "are treated as employer contributions and are included on line 2.", ["python3", "tools/check_quotes.py"]),
    ("dependent care exclusion left at 2025's $5,000", "params/ty2026.yaml", "benefit_exclusion: {value: 7500", "benefit_exclusion: {value: 5000", ["python3", "tools/check_params.py"]),
    ("EIC investment income quote changed to $12,000", "rules/family_credits.yaml", "Is your investment income more than $12,200?", "Is your investment income more than $12,000?", ["python3", "tools/check_quotes.py"]),
    ("QBI threshold left at 2025's $197,300", "params/ty2026.yaml", "threshold: {mfj: 403500, mfs: 201775, other: 201750", "threshold: {mfj: 403500, mfs: 201775, other: 197300", ["python3", "tools/check_params.py"]),
    ("QBI minimum quote changed to $500", "rules/qbi.yaml", "Enter $400 if your active qualified business income is at least $1,000", "Enter $500 if your active qualified business income is at least $1,000", ["python3", "tools/check_quotes.py"]),
]
R15 = ["node", "tests/random_layer15.test.mjs", "800"]
R17 = ["node", "tests/random_layer17_19.test.mjs", "600"]
GRAPH_MUTANTS = [
    ("box 1b added to box 1a in the graph", "tools/build_graph.py",
     'fact("/form1040/line3b", rnd(csum(f"{DIV}/box1a"))', 'fact("/form1040/line3b", rnd(add(csum(f"{DIV}/box1a"), csum(f"{DIV}/box1b")))', ["node", "tests/scenarios.test.mjs"]),
    ("wash sale subtracted instead of added back", "tools/build_graph.py",
     'add(D("../washSaleDisallowed"), D("../basisCorrection"), D("../washBasisCorrection"))', 'sub(D("../basisCorrection"), D("../washSaleDisallowed"))', ["node", "tests/scenarios.test.mjs"]),
    ("carryover worksheet line 4 skips the 'smaller of'", "tools/build_graph.py",
     'lesser(D(C+"2"), D(C+"3"))', 'D(C+"2")', ["node", "tests/random_sales.test.mjs", "800"]),
    ("QDCGT line 3 takes Schedule D line 15 instead of the smaller of 15 and 16", "tools/build_graph.py",
     'lesser(D("/scheduleD/line15"), D("/scheduleD/line16"))', 'D("/scheduleD/line15")', ["node", "tests/random_sales.test.mjs", "800"]),
    ("mortgage insurance steps rounded down instead of up", "tools/build_graph.py", '(TRUE, ceil_steps(sub(agi, dollar(MI["start"]))', '(TRUE, floor_steps(sub(agi, dollar(MI["start"]))', ["node", "tests/scenarios.test.mjs"]),
    ("old 10% medical floor used instead of 7.5%", "params/ty2026.yaml", "medical_floor: {rate: 0.075}", "medical_floor: {rate: 0.10}", ["node", "tests/random_deductions.test.mjs", "800"]),
    ("line 1a taken from W-2 box 5 (Medicare wages)", "tools/build_graph.py", 'rnd(csum(f"{X}/box1"))', 'rnd(csum(f"{X}/box5"))', ["node", "tests/scenarios.test.mjs"]),
    ("excess social security figured on both spouses together", "tools/build_graph.py", 'csum(f"{X}/ssCreditable{who}")', 'csum(f"{X}/ssCreditable")', ["node", "tests/scenarios.test.mjs"]),
    ("one employer's over-withholding counted as a credit", "tools/build_graph.py", 'lesser(D("../box4"), dollar(SS))', 'D("../box4")', ["node", "tests/random_wages.test.mjs", "800"]),
    ("regular Medicare withholding rate misread", "params/ty2026.yaml", "regular_rate: 0.0145", "regular_rate: 0.0124", ["node", "tests/random_wages.test.mjs", "800"]),
    ("traditional IRA taxed on box 2a instead of box 1", "tools/build_graph.py", 'switch((D("../isTraditionalIra"), D("../box1")), (TRUE, D("../box2a")))', 'D("../box2a")', ["node", "tests/scenarios.test.mjs"]),
    ("60-day rollover not subtracted", "tools/build_graph.py", 'sub(D("../taxableBase"), D("../rolledOver"), D("../qcd"))', 'sub(D("../taxableBase"), D("../qcd"))', ["node", "tests/scenarios.test.mjs"]),
    ("10% early tax charged on the gross payout", "tools/build_graph.py", 'not_(D("../earlyExceptionClaimed"))), D("../taxable"))', 'not_(D("../earlyExceptionClaimed"))), D("../box1"))', ["node", "tests/random_retirement.test.mjs", "800"]),
    ("tax-exempt interest left out of the Social Security worksheet", "tools/build_graph.py", 'add(D(W + "2"), D(W + "3"), D(W + "4"))', 'add(D(W + "2"), D(W + "3"))', ["node", "tests/scenarios.test.mjs"]),
    ("85% ceiling on taxable benefits dropped", "tools/build_graph.py", 'lesser(D(W + "16"), D(W + "17"))', 'D(W + "16")', ["node", "tests/random_ssa.test.mjs", "800"]),
    ("separate filer living with spouse run through the 50% step", "tools/build_graph.py", 'switch((mfs_together, mul(D(W + "7"), rational(SP["second_rate"]["rate"]))), (TRUE, add(D(W + "14"), D(W + "15"))))', 'add(D(W + "14"), D(W + "15"))', ["node", "tests/random_ssa.test.mjs", "800"]),
    ("gross benefits (box 3) used instead of net (box 5)", "tools/build_graph.py", 'switch((complete(D("../writableBox5")), D("../writableBox5")), (TRUE, sub(D("../box3"), D("../box4"))))', 'D("../box3")', ["node", "tests/scenarios.test.mjs"]),
    ("full-$1,000 steps taken from a cent-rounded quotient", "tools/build_graph.py", 'return switch((gt(mul(q, rational(step)), excess), sub(q, dollar(1))), (TRUE, q))', 'return q', ["node", "tests/random_sch1a.test.mjs", "800"]),
    ("car interest steps rounded down instead of up", "tools/build_graph.py", 'ceil_steps(D(L1 + "33")', 'floor_steps(D(L1 + "33")', ["node", "tests/scenarios.test.mjs"]),
    ("senior deduction given once per return", "tools/build_graph.py", 'all_(D("/schedule1AEligible"), mfj, D("/spouseBornBefore1962"))', 'FALSE', ["node", "tests/scenarios.test.mjs"]),
    ("separate filers allowed the tips deduction", "tools/build_graph.py", 'fact("/schedule1AEligible", all_(not_(mfs1), D("/schedule1AValidSsn"))', 'fact("/schedule1AEligible", D("/schedule1AValidSsn")', ["node", "tests/scenarios.test.mjs"]),
    ("year-end IRA value left out of line 9 (pro-rata trap missed)", "tools/build_graph.py", 'add(D(B + "6"), D(B + "7"), D(B + "8"))', 'add(D(B + "7"), D(B + "8"))', ["node", "tests/random_8606.test.mjs", "800"]),
    ("line 10 not capped at 1.000", "tools/build_graph.py", 'lesser(dollar(1000), el("Divide"', 'greater(dollar(0), el("Divide"', ["node", "tests/random_8606.test.mjs", "800"]),
    ("conversion not taken out of line 7", "tools/build_graph.py", 'D("../qcd"), D("../convertedToRoth")), dollar(0))', 'D("../qcd")), dollar(0))', ["node", "tests/scenarios.test.mjs"]),
    ("spouses pooled on one Form 8606", "tools/build_graph.py", 'own = (lambda: D("../isSpouse8606")) if is_sp else (lambda: not_(D("../isSpouse8606")))', 'own = (lambda: FALSE) if is_sp else (lambda: TRUE)', ["node", "tests/random_8606.test.mjs", "800"]),
    ("SE tax on 100% of profit (92.35% step skipped)", "tools/build_graph.py", 'mul(D(S + "3"), rational(SEP["net_earnings_rate"]["rate"]))', 'D(S + "3")', ["node", "tests/scenarios.test.mjs"]),
    ("W-2 wages not subtracted from the $184,500 base", "tools/build_graph.py", 'greater(sub(dollar(SEP["ss_wage_base"]["value"]), D(S + "8a")), dollar(0))', 'dollar(SEP["ss_wage_base"]["value"])', ["node", "tests/random_se.test.mjs", "800"]),
    ("half of SE tax not deducted on line 10", "tools/build_graph.py", 'fact("/form1040/line10", add(D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18"), D("/schedule1/line21"))', 'fact("/form1040/line10", add(D("/schedule1/line13"), D("/schedule1/line18"), D("/schedule1/line21"))', ["node", "tests/random_se.test.mjs", "800"]),
    ("meals deducted in full", "tools/build_graph.py", 'mul(D("../mealsPaid"), rational(SCP["meals_rate"]["rate"]))', 'D("../mealsPaid")', ["node", "tests/scenarios.test.mjs"]),
    ("one mileage rate for the whole year", "tools/build_graph.py", 'mul(D("../milesJulDec"), rational(MR["jul_dec"]))', 'mul(D("../milesJulDec"), rational(MR["jan_jun"]))', ["node", "tests/random_se.test.mjs", "800"]),
    ("home office not capped at 300 sq ft", "tools/build_graph.py", 'lesser(D("../homeOfficeSqFt"), dollar(HO["max_sqft"]))', 'D("../homeOfficeSqFt")', ["node", "tests/scenarios.test.mjs"]),
    ("spouses' wages pooled on Schedule SE", "tools/build_graph.py", 'fact("/w2s/*/ssWagesSpouse", switch((D("../isSpouse"), add(D("../box3"), D("../box7"))), (TRUE, dollar(0)))', 'fact("/w2s/*/ssWagesSpouse", add(D("../box3"), D("../box7"))', ["node", "tests/random_se.test.mjs", "800"]),
    ("gambling losses deducted in full (no 90% limit)", "tools/build_graph.py", 'mul(D("/gamblingLosses"), rational(GB["loss_rate"]["rate"]))', 'D("/gamblingLosses")', ["node", "tests/scenarios.test.mjs"]),
    ("gambling losses not capped at winnings", "tools/build_graph.py", 'rnd(lesser(mul(D("/gamblingLosses"), rational(GB["loss_rate"]["rate"])), D("/gamblingWinnings")))', 'rnd(mul(D("/gamblingLosses"), rational(GB["loss_rate"]["rate"])))', ["node", "tests/scenarios.test.mjs"]),
    ("gambling winnings netted against losses", "tools/build_graph.py", 'fact("/schedule1/line8b", rnd(D("/gamblingWinnings"))', 'fact("/schedule1/line8b", rnd(greater(sub(D("/gamblingWinnings"), D("/gamblingLosses")), dollar(0)))', ["node", "tests/scenarios.test.mjs"]),
    ("section 1256 long-term part dropped from Schedule D", "tools/build_graph.py", 'fact("/scheduleD/line11", rnd(D("/form6781/line9"))', 'fact("/scheduleD/line11", dollar(0)', ["node", "tests/random_sales.test.mjs", "800"]),
    ("Tax Table midpoint dropped", "tools/build_graph.py", "dollar(25))),\n                  (TRUE, x))", "dollar(0))),\n                  (TRUE, x))", ["node", "tests/tax_table.test.mjs"]),
    ("child tax credit given to children under 18", "tools/build_graph.py", 'under(FM["ctc_age"]["under"])', 'under(18)', ["node", "tests/scenarios.test.mjs"]),
    ("ACTC figured on all earned income (no $2,500 floor)", "tools/build_graph.py", 'sub(D(S8 + "18a"), dollar(FM["actc_earned_floor"]["value"]))', 'D(S8 + "18a")', ["node", "tests/scenarios.test.mjs"]),
    ("child care credit on the higher earner's income", "tools/build_graph.py", 'greater(lesser(D(F2 + "3"), D(F2 + "4"), D(F2 + "5")), dollar(0))', 'greater(lesser(D(F2 + "3"), greater(D(F2 + "4"), D(F2 + "5"))), dollar(0))', ["node", "tests/scenarios.test.mjs"]),
    ("excluded benefits not taken off the $3,000 limit", "tools/build_graph.py", 'fact(F2 + "29", greater(sub(D(F2 + "27"), D(F2 + "25")), dollar(0))', 'fact(F2 + "29", D(F2 + "27")', ["node", "tests/random_family.test.mjs", "600"]),
    ("EIC looked up on earned income only (AGI lookup skipped)", "tools/build_graph.py", 'lesser(D(E + "byEarnedIncome"), D(E + "byAgi"))', 'D(E + "byEarnedIncome")', ["node", "tests/random_family.test.mjs", "600"]),
    ("qualifying child's own-support test skipped", "tools/build_graph.py", 'D("../livedWithYouOverHalfYear"), not_(D("../providedOverHalfOwnSupport")), not_(D("../filesJointReturn"))', 'D("../livedWithYouOverHalfYear"), not_(D("../filesJointReturn"))', ["node", "tests/random_family.test.mjs", "600"]),
    ("HSA: employer contributions (code W) not taken off the limit", "tools/build_graph.py", 'fact(f"{H}/line11", add(D("../line9"), D("../fundingDistribution"))', 'fact(f"{H}/line11", D("../fundingDistribution")', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("HSA: married filer gets the $1,000 in line 3 for family months", "tools/build_graph.py", 'switch((all_(c55, not_(married)), CU), (TRUE, z))', 'switch((c55, CU), (TRUE, z))', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("HSA: limit prorated even when eligible all year with a coverage change", "tools/build_graph.py", '(eq(mT, I(12)), greater(D("../worksheet"), D("../decemberAmount"))),', '', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("HSA: family limit not split between spouses", "tools/build_graph.py", '(TRUE, mul(D("../line5"), rational("1/2")))), ["hsa.spouses"]', '(TRUE, D("../line5"))), ["hsa.spouses"]', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("HSA: 20% tax on payouts after 65", "tools/build_graph.py", 'mul(greater(sub(D("../line16"), D("../exceptedAmount")), z), rational(HS["additional_tax_rate"]["rate"]))', 'mul(D("../line16"), rational(HS["additional_tax_rate"]["rate"]))', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("HSA: returned excess (code 2) taxed as a payout", "tools/build_graph.py", 'fact(f"{SA}/excessReturned", switch((D("../code2"), D("../box1")), (TRUE, z))', 'fact(f"{SA}/excessReturned", z', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("1099-K personal losses added to income", "tools/build_graph.py", 'D("/schedule1/line8i"), D("/schedule1/line8z"), switch(', 'D("/schedule1/line8i"), D("/schedule1/line8z"), D("/schedule1/form1099KEntry"), switch(', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("1099-MISC box 8 treated as not income", "tools/build_graph.py", 'z), (TRUE, D("../box3"))), D("../box8"))', 'z), (TRUE, D("../box3"))))', ["node", "tests/random_layer12.test.mjs", "800"]),
    ("1099-MISC withholding left off line 25b", "tools/build_graph.py", 'csum("/form1099Miscs/*/box4"), ', '', ["node", "tests/scenarios.test.mjs"]),
    ("EIC figured at the bottom of each $50 row, not the middle", "tools/build_graph.py", '(TRUE, add(lo, dollar(25))))', '(TRUE, lo))', ["node", "tests/eic_table.test.mjs"]),
    ("QBI: SE tax deduction not taken off Schedule C profit", "tools/build_graph.py", 'sub(sub(D("/schedule1/line3"), D("/schedule1/line15")), rnd(', 'sub(sub(D("/schedule1/line3"), z), rnd(', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: no income limit (line 14 ignored)", "tools/build_graph.py", 'fact(F95 + "15", lesser(D(F95 + "10"), D(F95 + "14"))', 'fact(F95 + "15", D(F95 + "10")', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: qualified dividends left in the income limit", "tools/build_graph.py", 'fact(F95 + "12", D("/qdcgt/line4")', 'fact(F95 + "12", z', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: REIT dividends counted without the 45-day test", "tools/build_graph.py", 'switch((D("../box5HeldOver45Days"), D("../box5")), (TRUE, z))', 'D("../box5")', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: carryforward ignored", "tools/build_graph.py", 'fact(F95 + "3", sub(z, D("/qbiLossCarryforward"))', 'fact(F95 + "3", z', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: $400 minimum without material participation", "tools/build_graph.py", 'switch((not_(some(f"{B}/qbiPassive")), add(D(F95 + "2"), D(F95 + "3"))), (TRUE, z))', 'add(D(F95 + "2"), D(F95 + "3"))', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: Form 8995 used above the threshold", "tools/build_graph.py", 'lte(D(F95 + "11"), D("/form8995/threshold"))),\n     ["qbi.form8995_threshold"]', 'TRUE),\n     ["qbi.form8995_threshold"]', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("QBI: a typed amount accepted with only wages", "tools/build_graph.py", 'any_(D("/form8995/hasBusiness"), gt(D("/form8995/qualifiedReitDividends"), z), D("/hasOtherIncomeOrAdjustments"))', 'TRUE', ["node", "tests/random_wages.test.mjs", "800"]),
    ("NIIT: tax on all investment income, not the smaller amount", "tools/build_graph.py", 'fact(N8 + "16", lesser(D(N8 + "12"), D(N8 + "15"))', 'fact(N8 + "16", D(N8 + "12")', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("NIIT: capital loss left out of line 5a", "tools/build_graph.py", 'fact(N8 + "5a", D("/form1040/line7a")', 'fact(N8 + "5a", greater(D("/form1040/line7a"), z)', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: senior deduction kept for the AMT", "tools/build_graph.py", 'fact(A6 + "1a", sub(D("/form1040/line14"), D(L1 + "43"))', 'fact(A6 + "1a", D("/form1040/line14")', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: standard deduction not added back", "tools/build_graph.py", 'fact(A6 + "2a", switch((D("/itemizes"), D("/scheduleA/line7")), (TRUE, D("/form1040/line12e")))', 'fact(A6 + "2a", switch((D("/itemizes"), D("/scheduleA/line7")), (TRUE, z))', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: ISO lot sold the same year still adjusted", "tools/build_graph.py", 'switch((D("../soldSameYear"), z), (TRUE, D("../bargainElement")))', 'D("../bargainElement")', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: no exemption phase-out", "tools/build_graph.py", 'mul(greater(sub(D(A6 + "4"), by3(AM["phaseout_start"])), z), rational(AM["phaseout_rate"]["rate"]))', 'z', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: no MFS line 4 addition", "tools/build_graph.py", 'fact(A6 + "4", add(D("/form6251/line4Before"), D("/form6251/mfsAddition"))', 'fact(A6 + "4", D("/form6251/line4Before")', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: Part III skipped (28% on qualified dividends)", "tools/build_graph.py", '(D("/form6251/partIIIApplies"), D(A6 + "40"))', '(FALSE, D(A6 + "40"))', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: line 10 ignores the foreign tax credit", "tools/build_graph.py", 'fact(A6 + "10", greater(sub(D("/form1040/line16"), D("/schedule3/line1")), z)', 'fact(A6 + "10", D("/form1040/line16")', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT: not carried to Form 1040 line 17", "tools/build_graph.py", '(all_(not_(D("/owesScheduleTwoPartOne")), D("/form6251/figured")), D("/schedule2/line2"))', '(all_(not_(D("/owesScheduleTwoPartOne")), D("/form6251/figured")), z)', ["node", "tests/random_layer14.test.mjs", "800"]),
    ("AMT exemption left at 2025's $88,100", "params/ty2026.yaml", "exemption: {single: 90100, hoh: 90100", "exemption: {single: 88100, hoh: 90100", ["python3", "tools/check_params.py"]),
    ("AMT phase-out rate quote changed to 25%", "rules/niit_amt.yaml", "50% (0.50)", "25% (0.25)", ["python3", "tools/check_quotes.py"]),
    ("Education: LLC $10,000 cap applied per student", "tools/build_graph.py", 'lesser(D(F63 + "10"), dollar(ED["llc_expense_cap"]["value"]))', 'D(F63 + "10")', R15),
    ("Education: scholarships not subtracted", "tools/build_graph.py", 'sub(base, D("../taxFreeAssistance"), D("../refunds"), D("../paidWith529"))', 'sub(base, D("../refunds"), D("../paidWith529"))', R15),
    ("Education: course materials counted for the LLC", "tools/build_graph.py", 'fact(f"{ST}/adjustedLlc", less(D("../tuitionPaid"))', 'fact(f"{ST}/adjustedLlc", less(add(D("../tuitionPaid"), D("../courseMaterials")))', R15),
    ("Education: refund paid to an under-24 student", "tools/build_graph.py", 'switch((D("/aotcRefundNotAllowed"), z), (TRUE, rnd(', 'switch((FALSE, z), (TRUE, rnd(', R15),
    ("Education: no Credit Limit Worksheet", "tools/build_graph.py", 'lesser(add(D(F63 + "18"), D(F63 + "9")), D("/form8863/limitLine6"))', 'add(D(F63 + "18"), D(F63 + "9"))', R15),
    ("Education: married filing separately allowed", "tools/build_graph.py", 'all_(not_(D("/isFilingStatusMFS")), not_(D("/canBeClaimedAsDependent")))', 'not_(D("/canBeClaimedAsDependent"))', R15),
    ("Education: AOTC for a graduate student", "tools/build_graph.py", 'D("../halfTimeDegree"), not_(D("../firstFourYearsDone"))', 'D("../halfTimeDegree")', R15),
    ("Student loan: no $2,500 cap", "tools/build_graph.py", 'dollar(SL["max_deduction"]["value"])', 'dollar(25000)', R15),
    ("Student loan: worksheet MAGI lowered by the deduction", "tools/build_graph.py", 'fact(SW + "4", sub(D("/form1040/line9"), D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18"))', 'fact(SW + "4", sub(D("/form1040/line9"), D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18"), D(SW + "1"))', R15),
    ("Education credit taken after the child tax credit", "tools/build_graph.py", 'D("/schedule3/line2"), D("/schedule3/line3")), dollar(0)), ["ctc.limit", "edu.order_with_ctc"]', 'D("/schedule3/line2")), dollar(0)), ["ctc.limit", "edu.order_with_ctc"]', ["node", "tests/scenarios.test.mjs"]),
    ("Student loan 2026 joint phase-out left at 2025's $170,000", "params/ty2026.yaml", "phaseout_start: {mfj: 175000", "phaseout_start: {mfj: 170000", ["python3", "tools/check_params.py"]),
    ("AOTC refundable rate quote changed to 30%", "rules/education.yaml", "Multiply line 7 by 40% (0.40)", "Multiply line 7 by 30% (0.30)", ["python3", "tools/check_quotes.py"]),
    ("Roth recapture ignored (taxed part of recent conversions)", "tools/build_graph.py", 'lesser(D(f"/form8606{who}/recaptureLeft{k}"), t), RC', 'dollar(0), RC', ["node", "tests/random_8606.test.mjs", "800"]),
    ("Roth payouts not taken from contributions first (line 22 ignored)", "tools/build_graph.py", 'fact(B + "23", greater(sub(D(B + "21"), D(B + "22")), dollar(0))', 'fact(B + "23", D(B + "21")', ["node", "tests/random_8606.test.mjs", "800"]),
    ("IRA record: untaxed conversion part used before the taxed part", "mcp/ira_ledger.mjs", "const t = Math.min(left, num(c.taxable)); left = c2(left - t)\n    const n = Math.min(left, num(c.nontaxable)); left = c2(left - n)", "const n = Math.min(left, num(c.nontaxable)); left = c2(left - n)\n    const t = Math.min(left, num(c.taxable)); left = c2(left - t)", ["node", "tests/ira_ledger.test.mjs"]),
    ("Estimated tax: 110% prior-year rule left at 100%", "params/ty2026.yaml", "high_income_rate: {rate: 1.1,", "high_income_rate: {rate: 1.0,", ["python3", "tools/check_params.py"]),
    ("Estimated tax: April-June 2026 rate read as 7%", "params/ty2026.yaml", "end: '2026-06-30', rate: 0.06", "end: '2026-06-30', rate: 0.07", ["python3", "tools/check_params.py"]),
    ("Penalty: 110% rule skipped in the module", "mcp/estimated_tax.mjs", "(high ? P.high_income_rate.rate : 1))\n", "1)\n", ["node", "tests/random_layer16.test.mjs", "800"]),
    ("Penalty: late days counted from the start of the rate period", "mcp/estimated_tax.mjs", "const a = pc.from > addDays(rp.start, -1) ? pc.from : addDays(rp.start, -1)", "const a = addDays(rp.start, -1)", ["node", "tests/random_layer16.test.mjs", "800"]),
    ("Penalty: payment applied to its own quarter, not the oldest unpaid one", "mcp/estimated_tax.mjs", "for (let k = 0; k < 4 && amt > 0.000001; k++) {", "for (let k = Math.max(0, due.findIndex(d => p.date <= d)); k >= 0 && k < 4 && amt > 0.000001; k++) {", ["node", "tests/random_layer16.test.mjs", "800"]),
    ("Form 8801: credit not limited by line 24", "tools/graph_layers_17_19.py", '(TRUE, lesser(D(K8 + "21"), D(K8 + "24")))), ["mtc.line25"]', '(TRUE, D(K8 + "21"))), ["mtc.line25"]', R17),
    ("Form 8582: allowance phased out at 100% instead of 50%", "params/ty2026.yaml", "allowance_phaseout_rate: {rate: 0.5", "allowance_phaseout_rate: {rate: 1.0", ["python3", "tools/check_params.py"]),
    ("Form 8582: MAGI lowered by the self-employment tax deduction", "tools/graph_layers_17_19.py", 'D("/schedule1/line13"), D("/schedule1/line18"))', 'D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18"))', R17),
    ("QBI: $400 minimum ignores the loss carryforward", "tools/build_graph.py", 'add(D(F95 + "2"), D(F95 + "3"))), (TRUE, z)), ["qbi.line16_minimum"]', 'D(F95 + "2")), (TRUE, z)), ["qbi.line16_minimum"]', ["node", "tests/random_layer13.test.mjs", "800"]),
    ("Form 8582: married filing separately living together gets the allowance", "tools/graph_layers_17_19.py", '(mfsTogether, z), (TRUE, lesser(D(PA + "4"), D(PA + "8")))', '(TRUE, lesser(D(PA + "4"), D(PA + "8")))', R17),
    ("Form 5329: 6% excess tax read as 10%", "params/ty2026.yaml", "excess_rate: {rate: 0.06", "excess_rate: {rate: 0.10", ["python3", "tools/check_params.py"]),
    ("Form 5329: Roth limit ignores traditional contributions", "tools/graph_layers_17_19.py", 'lesser(D(B5 + "rothBase"), sub(D(W2 + "Line6"), trad))', 'D(B5 + "rothBase")', R17),
    ("Wash sales: 31-day window", "mcp/wash_sales.mjs", "Math.abs(l.date - s.date) <= 30", "Math.abs(l.date - s.date) <= 31", ["node", "tests/random_wash_sales.test.mjs", "600"]),
    ("Wash sales: IRA buy-back adds to basis", "mcp/wash_sales.mjs", "if (!ira) {", "if (true) {", ["node", "tests/wash_sales.test.mjs"]),
    ("Wash sales: replacements matched latest purchase first", "mcp/wash_sales.mjs", ".sort((a, c) => a.seq - c.seq || lots.indexOf(a) - lots.indexOf(c))", ".sort((a, c) => c.seq - a.seq || lots.indexOf(a) - lots.indexOf(c))", ["node", "tests/random_wash_sales.test.mjs", "600"]),
    ("1040-ES: withholding not subtracted", "mcp/estimated_tax.mjs", "const line14a = c2(line12c - line13)", "const line14a = c2(line12c)", ["node", "tests/random_layer16.test.mjs", "800"]),
    ("head of household allowed without a qualifying person", "tools/build_graph.py",
     'all_(complete(D("/hohHomeAndQualifyingPerson")), not_(D("/hohHomeAndQualifyingPerson")))', 'all_(complete(D("/hohHomeAndQualifyingPerson")), FALSE)', ["node", "tests/scenarios.test.mjs"]),
    ("age-65 standard deduction dropped when the box count is blank", "tools/build_graph.py",
     '(TRUE, D("/ageBoxesFromAnswers"))), ["std.amount"]', '(TRUE, el("Int", "0"))), ["std.amount"]', ["node", "tests/scenarios.test.mjs"]),
]
# The 2025 build: the same kinds of planted mistakes in last year's amounts, quotes and graph.
P25, Q25 = ["python3", "tools/check_params.py", "2025"], ["python3", "tools/check_quotes.py", "--year", "2025"]
S25 = ["env", "TAX_YEAR=2025", "node", "tests/scenarios.test.mjs"]
MUTANTS_2025 = [
    ("2025: standard deduction left at the pre-law $15,000", "params/ty2025.yaml", "standard: {single: 15750", "standard: {single: 15000", P25),
    ("2025: 2024 zero-rate cap ($47,025) used", "params/ty2025.yaml", "zero_rate_max:    {single: 48350", "zero_rate_max:    {single: 47025", P25),
    # $10,000 still appears in both 2025 sources (as the phase-down floor), so the two-source amount check can't see
    # this one; the worked 2025 scenarios do. Kept here to show which check is the safety net.
    ("2025: SALT cap left at the old $10,000", "params/ty2025.yaml", "salt: {cap: 40000", "salt: {cap: 10000", S25),
    ("2025: 2024 wage base ($168,600) used", "params/ty2025.yaml", "ss_wage_base: {value: 176100, sources: [iw2w3-2025", "ss_wage_base: {value: 168600, sources: [iw2w3-2025", P25),
    ("2025: 2024 deferral limit ($23,000) used", "params/ty2025.yaml", "elective_deferral_limit: {value: 23500", "elective_deferral_limit: {value: 23000", P25),
    ("2025: 2024 QCD limit ($105,000) used", "params/ty2025.yaml", "qcd_limit: {value: 108000", "qcd_limit: {value: 105000", P25),
    ("2025: EIC one-child maximum off by $10", "params/ty2025.yaml", "max_credit: [649, 4328, 7152, 8046]", "max_credit: [649, 4338, 7152, 8046]", P25),
    ("2025: HSA self-only limit left at 2024's $4,150", "params/ty2025.yaml", "limit: {self_only: 4300", "limit: {self_only: 4150", P25),
    ("2025: qualified dividends quote reworded", "rules/ty2025/1099div.yaml", "Box 1b. Shows the portion of the amount in box 1a", "Box 1b. Shows the amount in addition to box 1a", Q25),
    ("2025: SALT phase-down rate read as 20%", "params/ty2025.yaml", "phase_rate: 0.30, sources: [i1040sca-2025", "phase_rate: 0.20, sources: [i1040sca-2025", S25),
]
caught = 0
allm = MUTANTS + GRAPH_MUTANTS + MUTANTS_2025
import sys
if len(sys.argv) > 1:   # python3 tests/mutation_test.py <regex>: only the mutants whose name matches
    import re; allm = [m for m in allm if re.search(sys.argv[1], m[0], re.I)]
for name, f, old, new, cmd in allm:
    with tempfile.TemporaryDirectory() as d:
        dst = Path(d) / "p"
        shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("node_modules", "irs_text*"))
        p = dst / f; s = p.read_text()
        assert old in s, f"mutation anchor missing: {name}"
        p.write_text(s.replace(old, new, 1))
        if f.endswith("build_graph.py") or f.endswith("graph_layers_17_19.py") or f.endswith("ty2026.yaml"):
            subprocess.run(["python3", "tools/build_graph.py"], cwd=dst, capture_output=True, check=True)
        if f.endswith("ty2025.yaml") or "/ty2025/" in f:
            subprocess.run(["env", "TY=2025", "python3", "tools/build_graph.py"], cwd=dst, capture_output=True, check=True)
        r = subprocess.run(cmd, cwd=dst, capture_output=True, text=True)
        ok = r.returncode != 0
        caught += ok
        print(f"{'caught ' if ok else 'MISSED '} {name}  ({' '.join(cmd[1:])})")
print(f"\n{caught} of {len(allm)} planted mistakes caught.")
raise SystemExit(0 if caught == len(allm) else 1)
