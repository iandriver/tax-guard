# A needed-condition that is false (not open) while its inputs are still missing, so unrelated questions don't leak.
sure = lambda c: all_(complete(c), c)
# Layers 17-19, run by tools/build_graph.py (exec'd in its namespace, before /stops/any).
#   17: Form 8801, credit for prior-year minimum tax (the AMT paid on ISO exercises and other deferral items comes back)
#   18: Form 5329 beyond the Roth part of line 1: exceptions to the 10% tax, SIMPLE 25%, excess IRA, Roth and HSA
#       contributions (6%), missed required minimum distributions (25% / 10%)
#   19: Schedule E Part I (rental real estate and royalties) with Form 8582's $25,000 special allowance
# Facts are named after the form lines. Rule ids in [brackets] resolve to rules/amt_credit.yaml, rules/form5329.yaml and
# rules/scheduleE.yaml. Dollar amounts come from params/ty<year>.yaml (amt_credit, form5329, rental).

z = dollar(0)
I0 = el("Int", "0")
def Ii(n): return el("Int", str(n))
cntp = lambda p: el("Count", D(p))
anyp = lambda p: gt(cntp(p), I0)
mfsS = D("/isFilingStatusMFS")

def money_at(path, rules, desc):
    """A money input at a nested path (/form8801/priorLine1): writable + derived that is $0 when blank."""
    head, name = path.rsplit("/", 1)
    w = f"{head}/writable{name[0].upper() + name[1:]}"
    fact(w, el("Dollar"), rules, desc, kind="Writable")
    fact(path, switch((complete(D(w)), D(w)), (TRUE, z)), rules, desc + " ($0 if blank)")

def bool_at(path, rules, desc, default=FALSE):
    head, name = path.rsplit("/", 1)
    w = f"{head}/writable{name[0].upper() + name[1:]}"
    fact(w, el("Boolean"), rules, desc, kind="Writable")
    fact(path, switch((complete(D(w)), D(w)), (TRUE, default)), rules, desc + " (no if blank)")

# =====================================================================================================================
# Layer 17: Form 8801
# =====================================================================================================================
CURRENT = "amtCredit"
AC = P["amt_credit"]
K8 = "/form8801/line"
R1 = ["mtc.part1"]
bool_at("/form8801/entered", ["mtc.who_files"], "Prior-year AMT numbers were entered (amtCredit), so Form 8801 is figured")
ent = D("/form8801/entered")
bool_at("/form8801/priorMfj", ["mtc.prior_status"], "Prior year's filing status was married filing jointly or qualifying surviving spouse")
bool_at("/form8801/priorMfs", ["mtc.prior_status"], "Prior year's filing status was married filing separately")
bool_at("/form8801/priorHoh", ["mtc.prior_status"], "Prior year's filing status was head of household")
pM, pS, pH = D("/form8801/priorMfj"), D("/form8801/priorMfs"), D("/form8801/priorHoh")
def prior3(m):   # mfj/qss, mfs, single/hoh
    return switch((pM, dollar(m["mfj"])), (pS, dollar(m["mfs"])), (TRUE, dollar(m["single"])))
def prior4(m):
    return switch((pM, dollar(m["mfj"])), (pS, dollar(m["mfs"])), (pH, dollar(m["hoh"])), (TRUE, dollar(m["single"])))
for name, rules, desc in [
    ("prior6251Line1", ["mtc.line1"], "Last year's Form 6251 line 1b (line 1 on the 2024 form): taxable income before the AMT changes"),
    ("prior6251Line2a", ["mtc.line2"], "Last year's Form 6251 line 2a: taxes or the standard deduction (an exclusion item)"),
    ("prior6251Line2b", ["mtc.line2"], "Last year's Form 6251 line 2b: tax refund (an exclusion item)"),
    ("prior6251Line2c", ["mtc.line2"], "Last year's Form 6251 line 2c: investment interest (an exclusion item)"),
    ("prior6251Line2d", ["mtc.line2"], "Last year's Form 6251 line 2d: depletion (an exclusion item)"),
    ("prior6251Line2e", ["mtc.line1", "mtc.line3"], "Last year's Form 6251 line 2e: net operating loss deduction"),
    ("prior6251Line2g", ["mtc.line2"], "Last year's Form 6251 line 2g: private activity bond interest (an exclusion item)"),
    ("prior6251Line2h", ["mtc.line2"], "Last year's Form 6251 line 2h: qualified small business stock (an exclusion item)"),
    ("prior6251Line10", ["mtc.line14"], "Last year's Form 6251 line 10: regular tax"),
    ("prior6251Line11", ["mtc.line16"], "Last year's Form 6251 line 11: alternative minimum tax paid"),
    ("priorForeignTaxCredit", ["mtc.line12"], "Last year's Schedule 3 line 1 foreign tax credit, if claimed without Form 1116 (Form 8801 line 12)"),
    ("priorCarryforward", ["mtc.line19"], "Last year's Form 8801 line 26: credit carried forward"),
    ("priorQdcgtLine4", ["mtc.part3"], "Last year's Qualified Dividends and Capital Gain Tax Worksheet line 4 (0 if you didn't use it)"),
    ("priorQdcgtLine5", ["mtc.part3"], "Last year's Qualified Dividends and Capital Gain Tax Worksheet line 5"),
    ("priorScheduleDLine19", ["mtc.part3_stop"], "Last year's Schedule D line 19 (unrecaptured section 1250 gain)"),
]:
    money_at(f"/form8801/{name}", rules, desc)
pv = lambda n: D(f"/form8801/{n}")
asked_if("/form8801/specialCases", ent, ["mtc.line3", "mtc.line2", "mtc.line12", "mtc.line20", "mtc.part3_stop", "mtc.line11_2555"],
         "Form 8801 check: did any of these apply LAST year? A net operating loss (Form 6251 line 2e or 2f); a Schedule K-1 from an estate or trust with AMT "
         "items (line 2j); exclusion-type amounts included on Form 6251 line 3; Form 2555 (foreign earned income); a foreign tax credit figured on Form 1116 "
         "for the AMT; capital gains that were different for the AMT (such as selling ISO shares, whose AMT basis is higher); an unallowed qualified electric "
         "vehicle credit; or the Schedule D Tax Worksheet")
fact(K8 + "1", add(pv("prior6251Line1"), pv("prior6251Line2e")), ["mtc.line1"], "Line 1: last year's Form 6251 line 1b plus line 2e")
fact(K8 + "2", add(*[pv(f"prior6251Line2{x}") for x in "abcdgh"]), ["mtc.line2"], "Line 2: exclusion items (last year's Form 6251 lines 2a, 2b, 2c, 2d, 2g and 2h)")
fact(K8 + "3", z, ["mtc.line3"], "Line 3: minimum tax credit net operating loss deduction (0 here; a net operating loss is a stop)")
fact(K8 + "4", add(D(K8 + "1"), D(K8 + "2"), D(K8 + "3")), R1, "Line 4: lines 1, 2 and 3 combined")
fact(K8 + "5", prior3(AC["exemption"]), ["mtc.exemption"], "Line 5: last year's AMT exemption for last year's filing status")
fact(K8 + "6", prior3(AC["phaseout_start"]), ["mtc.exemption"], "Line 6: where last year's exemption started to phase out")
fact(K8 + "7", greater(sub(D(K8 + "4"), D(K8 + "6")), z), ["mtc.exemption"], "Line 7: line 4 less line 6 (not below 0)")
fact(K8 + "8", mul(D(K8 + "7"), rational(AC["phaseout_rate"]["rate"])), ["mtc.exemption"], "Line 8: 25% of line 7")
fact(K8 + "9", greater(sub(D(K8 + "5"), D(K8 + "8")), z), ["mtc.exemption"], "Line 9: line 5 less line 8 (not below 0)")
fact(K8 + "10", greater(sub(D(K8 + "4"), D(K8 + "9")), z), R1, "Line 10: line 4 less line 9 (not below 0)")
BK8, SB8 = AC["rate_breakpoint"], AC["rate_subtraction"]
def prior_rates(x):
    brk = switch((pS, dollar(BK8["mfs"])), (TRUE, dollar(BK8["value"])))
    sb = switch((pS, dollar(SB8["mfs"])), (TRUE, dollar(SB8["value"])))
    return rnd(switch((lte(x, z), z), (lte(x, brk), mul(x, rational(0.26))), (TRUE, sub(mul(x, rational(0.28)), sb))))
fact("/form8801/partIII", gt(pv("priorQdcgtLine4"), z), ["mtc.part3"], "Part III is used: last year's tax was figured on the Qualified Dividends and Capital Gain Tax Worksheet")
R3_ = ["mtc.part3"]
fact(K8 + "27", D(K8 + "10"), R3_, "Line 27: line 10")
fact(K8 + "28", pv("priorQdcgtLine4"), R3_, "Line 28: last year's QDCGT worksheet line 4")
fact(K8 + "30", D(K8 + "28"), R3_, "Line 30: line 28 (line 29 is skipped when the QDCGT worksheet was used)")
fact(K8 + "31", lesser(D(K8 + "27"), D(K8 + "30")), R3_, "Line 31: smaller of line 27 or 30")
fact(K8 + "32", sub(D(K8 + "27"), D(K8 + "31")), R3_, "Line 32: line 27 less line 31")
fact(K8 + "33", prior_rates(D(K8 + "32")), R3_, "Line 33: 26%/28% of line 32 (last year's break point)")
fact(K8 + "34", prior4(AC["zero_rate_max"]), R3_, "Line 34: top of last year's 0% capital gain rate")
fact(K8 + "35", pv("priorQdcgtLine5"), R3_, "Line 35: last year's QDCGT worksheet line 5")
fact(K8 + "36", greater(sub(D(K8 + "34"), D(K8 + "35")), z), R3_, "Line 36: line 34 less line 35 (not below 0)")
fact(K8 + "37", lesser(D(K8 + "27"), D(K8 + "28")), R3_, "Line 37: smaller of line 27 or 28")
fact(K8 + "38", lesser(D(K8 + "36"), D(K8 + "37")), R3_, "Line 38: smaller of line 36 or 37 (taxed at 0%)")
fact(K8 + "39", sub(D(K8 + "37"), D(K8 + "38")), R3_, "Line 39: line 37 less line 38")
fact(K8 + "40", prior4(AC["fifteen_rate_max"]), R3_, "Line 40: top of last year's 15% capital gain rate")
fact(K8 + "41", D(K8 + "36"), R3_, "Line 41: line 36")
fact(K8 + "42", pv("priorQdcgtLine5"), R3_, "Line 42: last year's QDCGT worksheet line 5")
fact(K8 + "43", add(D(K8 + "41"), D(K8 + "42")), R3_, "Line 43: lines 41 and 42")
fact(K8 + "44", greater(sub(D(K8 + "40"), D(K8 + "43")), z), R3_, "Line 44: line 40 less line 43 (not below 0)")
fact(K8 + "45", lesser(D(K8 + "39"), D(K8 + "44")), R3_, "Line 45: smaller of line 39 or 44 (taxed at 15%)")
fact(K8 + "46", rnd(mul(D(K8 + "45"), rational(0.15))), R3_, "Line 46: 15% of line 45")
fact(K8 + "47", add(D(K8 + "38"), D(K8 + "45")), R3_, "Line 47: lines 38 and 45")
fact(K8 + "48", greater(sub(D(K8 + "37"), D(K8 + "47")), z), R3_, "Line 48: line 37 less line 47 (taxed at 20%)")
fact(K8 + "49", rnd(mul(D(K8 + "48"), rational(0.20))), R3_, "Line 49: 20% of line 48")
fact(K8 + "53", add(D(K8 + "33"), D(K8 + "46"), D(K8 + "49")), R3_, "Line 53: lines 33, 46 and 49 (50-52 skipped: line 29 is 0)")
fact(K8 + "54", prior_rates(D(K8 + "27")), R3_, "Line 54: 26%/28% of line 27")
fact(K8 + "55", lesser(D(K8 + "53"), D(K8 + "54")), R3_, "Line 55: smaller of line 53 or 54")
fact(K8 + "11", switch((D("/form8801/partIII"), D(K8 + "55")), (TRUE, prior_rates(D(K8 + "10")))), ["mtc.line11", "mtc.part3"],
     "Line 11: 26%/28% of line 10 at last year's break point, or Part III line 55")
fact(K8 + "12", pv("priorForeignTaxCredit"), ["mtc.line12"], "Line 12: minimum tax foreign tax credit on exclusion items")
fact(K8 + "13", greater(sub(D(K8 + "11"), D(K8 + "12")), z), R1, "Line 13: tentative minimum tax on exclusion items")
fact(K8 + "14", pv("prior6251Line10"), ["mtc.line14"], "Line 14: last year's Form 6251 line 10")
fact(K8 + "15", greater(sub(D(K8 + "13"), D(K8 + "14")), z), ["mtc.line15"], "Line 15: net minimum tax on exclusion items (the part of last year's AMT that never comes back)")
R2_ = ["mtc.part2"]
fact(K8 + "16", pv("prior6251Line11"), ["mtc.line16"], "Line 16: last year's AMT (Form 6251 line 11)")
fact(K8 + "17", D(K8 + "15"), R2_, "Line 17: line 15")
fact(K8 + "18", sub(D(K8 + "16"), D(K8 + "17")), R2_, "Line 18: line 16 less line 17 (can be negative): AMT from deferral items, such as ISOs")
fact(K8 + "19", pv("priorCarryforward"), ["mtc.line19"], "Line 19: credit carried forward from last year's Form 8801")
fact(K8 + "20", z, ["mtc.line20"], "Line 20: unallowed qualified electric vehicle credit (0 here; a special case)")
fact(K8 + "21", add(D(K8 + "18"), D(K8 + "19"), D(K8 + "20")), R2_, "Line 21: lines 18 through 20 (zero or less: no credit and no Form 8801)")
fact(K8 + "22", greater(sub(D("/form1040/line16"), D("/form1040/line19"), D("/schedule3/line1"), D("/schedule3/line2"), D("/schedule3/line3")), z), ["mtc.line22"],
     "Line 22: this year's regular tax (Form 1040 line 16) less the credits on line 19 and Schedule 3 lines 1-3 (Schedule 2 line 1z and other credits are stops)")
fact(K8 + "23", D("/form6251/line9"), ["mtc.line23"], "Line 23: this year's tentative minimum tax (Form 6251 line 9)")
fact(K8 + "24", greater(sub(D(K8 + "22"), D(K8 + "23")), z), ["mtc.line24"], "Line 24: line 22 less line 23 (not below 0): how much room this year's tax leaves for the credit")
fact(K8 + "25", switch((lte(D(K8 + "21"), z), z), (TRUE, lesser(D(K8 + "21"), D(K8 + "24")))), ["mtc.line25"],
     "Line 25: minimum tax credit, the smaller of line 21 or line 24 (to Schedule 3 line 6b)")
fact(K8 + "26", switch((lte(D(K8 + "21"), z), z), (TRUE, sub(D(K8 + "21"), D(K8 + "25")))), ["mtc.line26"], "Line 26: credit carried forward to next year (keep this number)")
fact("/schedule3/line6b", switch((not_(ent), z), (not_(D("/form8801/specialCases")), rnd(D(K8 + "25")))), ["mtc.line25"],
     "Schedule 3 line 6b: credit for prior-year minimum tax (Form 8801 line 25)")
fact("/stops/form8801SpecialCase", all_(ent, D("/form8801/specialCases")), ["mtc.line3", "mtc.line2", "mtc.line12", "mtc.line20", "mtc.part3_stop", "mtc.line11_2555"],
     "Form 8801 with a prior-year net operating loss, estate or trust AMT items, Form 2555, a Form 1116 AMT foreign tax credit, AMT capital gains that differed, "
     "an unallowed electric vehicle credit, or the Schedule D Tax Worksheet: not encoded")
fact("/stops/form8801PriorScheduleD", all_(ent, any_(gt(pv("priorScheduleDLine19"), z), gt(pv("prior6251Line2e"), z))), ["mtc.part3_stop", "mtc.line3"],
     "Last year had unrecaptured section 1250 gain (Schedule D line 19) or a net operating loss: Form 8801 lines 29 and 50-52, or line 3, are not encoded")
fact("/stops/form8801MfsLimit", all_(ent, pS, gt(D(K8 + "4"), dollar(AC["mfs_line4_limit"]["value"]))), ["mtc.mfs_line4"],
     "Married filing separately last year with Form 8801 line 4 over the limit printed on the form: the extra amount is not encoded")
STOPS += ["form8801SpecialCase", "form8801PriorScheduleD", "form8801MfsLimit"]
fact("/flags/amtCreditCarryforward", all_(ent, gt(D(K8 + "26"), z)), ["mtc.line26"],
     "Form 8801 line 26 is more than 0: keep it; it is next year's Form 8801 line 19")
fact("/flags/amtCreditNoRoomThisYear", all_(ent, gt(D(K8 + "21"), z), lte(D(K8 + "24"), z)), ["mtc.line24"],
     "You have a prior-year minimum tax credit, but this year's tentative minimum tax is at or above your regular tax: none of it is used this year; all of it carries forward")

# =====================================================================================================================
# Layer 18: Form 5329 (per person). Part I's Roth part (line1Roth) is figured in the retirement module (layer 16).
# =====================================================================================================================
CURRENT = "form5329"
F5 = P["form5329"]
RR = "/form1099Rs/*"
C = lambda c: D(f"../code{c}")
EX = ["f5329.line2"]
asked_if(f"{RR}/earlyExceptionAmount", D("../earlyExceptionClaimed"), EX,
         "How much of this payout's taxable part does the exception cover? (Form 5329 line 2)", typ="Dollar", default=z)
asked_if(f"{RR}/earlyExceptionNumber", D("../earlyExceptionClaimed"), EX,
         "Which exception number from the Form 5329 instructions (1-24, or 99 if more than one applies)? For example 01 separation from service at 55, "
         "02 substantially equal payments, 03 disability, 05 medical costs over 7.5% of AGI, 08 college costs (IRA), 09 first home up to $10,000 (IRA), "
         "12 code 1 shown by mistake (you were 59½ or older), 19 birth or adoption up to $5,000, 23 emergency expense, 24 long-term care", typ="Int", default=I0)
num = D("../earlyExceptionNumber")
fact(f"{RR}/on5329", all_(any_(C("1"), C("S")), not_(D("../use8606")), any_(D("../earlyExceptionClaimed"), C("S"))), ["f5329.line1", "f5329.simple"],
     "Goes on Form 5329 Part I: an early payout (code 1) with an exception, or a SIMPLE IRA payout in the first 2 years (code S)")
asked_if(f"{RR}/isSpouse5329", all_(D("../on5329"), D("/isFilingStatusMFJ")), ["f5329.per_person"], "Is this your spouse's payout? (asked on joint returns; Form 5329 is per person)")
fact(f"{RR}/exceptPart", switch((not_(D("../earlyExceptionClaimed")), z), (D("../on5329"), lesser(D("../earlyExceptionAmount"), D("../taxable"))),
                                (all_(D("../rothPart3"), C("J")), D("../earlyExceptionAmount")), (TRUE, z)), EX, "This payout's part of Form 5329 line 2")
fact(f"{RR}/simplePart", switch((all_(D("../on5329"), C("S")), greater(sub(D("../taxable"), D("../exceptPart")), z)), (TRUE, z)), ["f5329.simple"],
     "SIMPLE IRA payout in the first 2 years with no exception: taxed at 25%")
fact(f"{RR}/numberInvalid", all_(D("../earlyExceptionClaimed"), not_(any_(all_(gte(num, Ii(1)), lte(num, Ii(24))), eq(num, Ii(99))))), EX,
     "Exception number is not 1-24 or 99")
fact(f"{RR}/numberNotForIra", all_(D("../earlyExceptionClaimed"), D("../isIra"), any_(eq(num, Ii(1)), eq(num, Ii(6)), eq(num, Ii(13)))), ["f5329.line2", "f5329.ira_only"],
     "Exception 01, 06 or 13 claimed on an IRA payout: those exceptions are for workplace plans (and governmental 457 plans), not IRAs")
fact(f"{RR}/numberIraOnly", all_(D("../earlyExceptionClaimed"), not_(D("../isIra")), any_(eq(num, Ii(7)), eq(num, Ii(8)), eq(num, Ii(9)))), ["f5329.line2", "f5329.ira_only"],
     "Exception 07, 08 or 09 claimed on a workplace plan payout: those exceptions are only for IRAs")
fact(f"{RR}/firstHomeOver", all_(D("../earlyExceptionClaimed"), eq(num, Ii(9)), gt(D("../earlyExceptionAmount"), dollar(F5["first_home_max"]["value"]))), ["f5329.first_home"],
     "First-home exception over $10,000 (a lifetime limit)")
fact(f"{RR}/birthOver", all_(D("../earlyExceptionClaimed"), eq(num, Ii(19)), gt(D("../earlyExceptionAmount"), dollar(F5["birth_adoption_max"]["value"]))), ["f5329.birth_adoption"],
     "Birth or adoption exception over $5,000 (per child)")
fact(f"{RR}/exceptionOverTaxable", all_(D("../on5329"), gt(D("../earlyExceptionAmount"), D("../taxable"))), EX, "Exception amount larger than the taxable part")
for name, p, rules, desc in [
    ("form5329ExceptionNumber", f"{RR}/numberInvalid", EX, "A Form 5329 exception number that is not 1-24 or 99"),
    ("form5329ExceptionNotForIra", f"{RR}/numberNotForIra", ["f5329.ira_only"], "Exception 01, 06 or 13 claimed on an IRA payout: they don't apply to IRAs"),
    ("form5329ExceptionIraOnly", f"{RR}/numberIraOnly", ["f5329.ira_only"], "Exception 07, 08 or 09 claimed on a workplace plan payout: they apply only to IRAs"),
    ("form5329FirstHomeOverLimit", f"{RR}/firstHomeOver", ["f5329.first_home"], "First-home exception over $10,000 (a lifetime limit): check the amount"),
]:
    fact(f"/stops/{name}", anyp(p), rules, desc)
    STOPS.append(name)
fact("/flags/form5329BirthOver5000", anyp(f"{RR}/birthOver"), ["f5329.birth_adoption"],
     "Birth or adoption exception over $5,000 on one payout: the limit is $5,000 per child; more is right only for more than one child")
fact("/flags/form5329ExceptionOverTaxable", anyp(f"{RR}/exceptionOverTaxable"), EX, "An exception amount is larger than the payout's taxable part: only the taxable part was used")

LIM = F5["ira_limit"]; RS = F5["roth_phaseout_start"]; RE = F5["roth_phaseout_end"]; RG = F5["roth_phaseout_range"]
asked_if("/mfsLivedWithSpouse", all_(mfsS, any_(gt(add(D("/form5329You/rothContributions"), D("/form5329Spouse/rothContributions"), D("/form5329You/priorRothExcess"), D("/form5329Spouse/priorRothExcess")), z), lt(D("/form8582/line3"), z))),
         ["f5329.roth_limit", "pal.line5"], "Married filing separately: did you live with your spouse at any time during the year?")
mfsTogether = all_(mfsS, D("/mfsLivedWithSpouse"))
joint = status_is("mfj", "qss")
FIELDS5 = [
    ("traditionalContributions", ["f5329.line15"], "Traditional IRA contributions for the year (including ones made by the April filing deadline; not rollovers, not employer SEP/SIMPLE money)"),
    ("rothContributions", ["f5329.line23"], "Roth IRA contributions for the year (including ones made by the April filing deadline; not conversions or rollovers)"),
    ("traditionalExcessWithdrawn", ["f5329.withdrawn"], "This year's excess traditional IRA contributions taken out (with their earnings) by the filing deadline"),
    ("rothExcessWithdrawn", ["f5329.withdrawn"], "This year's excess Roth IRA contributions taken out (with their earnings) by the filing deadline"),
    ("priorTraditionalExcess", ["f5329.line9"], "Line 9: excess traditional IRA contributions from last year's Form 5329 line 16 (only if last year's line 17 was more than 0)"),
    ("traditionalDistributions", ["f5329.line11"], "Line 11: traditional IRA payouts included in income this year"),
    ("priorExcessReturned", ["f5329.line12"], "Line 12: earlier years' excess traditional IRA contributions returned to you this year (see the line 12 conditions)"),
    ("priorRothExcess", ["f5329.line18"], "Line 18: excess Roth IRA contributions from last year's Form 5329 line 24 (only if last year's line 25 was more than 0)"),
    ("priorHsaExcess", ["f5329.line42"], "Line 42: excess HSA contributions from last year's Form 5329 line 48 (only if last year's line 49 was more than 0)"),
    ("rmdRequired", ["f5329.part9"], "Required minimum distribution for the year from all IRAs and plans that owed one"),
    ("rmdTaken", ["f5329.part9"], "Amount actually taken toward that minimum by its deadline"),
]
for who, other, own in (("You", "Spouse", lambda: not_(D("../isSpouse"))), ("Spouse", "You", lambda: D("../isSpouse"))):
    B5 = f"/form5329{who}/"
    for name, rules, desc in FIELDS5:
        money_at(B5 + name, rules, desc)
    pv5 = lambda n, b=B5: D(b + n)
    trad, roth = pv5("traditionalContributions"), pv5("rothContributions")
    contrib = add(trad, roth)
    anyContrib = gt(contrib, z)
    needs = lambda b: gt(add(D(b + "traditionalContributions"), D(b + "rothContributions"), D(b + "priorTraditionalExcess"), D(b + "priorRothExcess")), z)
    needLimit = needs(B5)
    needComp = any_(needLimit, all_(D("/isFilingStatusMFJ"), needs(f"/form5329{other}/")))
    asked_if(B5 + "age50", needLimit, ["f5329.limit"], f"Was {'your spouse' if who == 'Spouse' else 'the IRA owner'} 50 or older at the end of the year?")
    asked_if(B5 + "taxableCompensation", needComp, ["f5329.limit", "f5329.compensation"],
             f"{'Your spouse' + chr(39) + 's' if who == 'Spouse' else 'Your'} taxable compensation for the IRA limit: wages, salary, tips, commissions, net self-employment "
             "earnings (less the deductible part of self-employment tax and any retirement plan contributions), taxable alimony. Not interest, dividends, pensions or rents",
             typ="Dollar", default=z)
    # Part I (the parts outside the Roth recapture)
    ownR = (lambda: D("../isSpouse5329")) if who == "Spouse" else (lambda: not_(D("../isSpouse5329")))
    ownAny = (lambda: switch((any_(D("../use8606"), D("../rothPart3")), D("../isSpouse8606")), (TRUE, D("../isSpouse5329")))) if who == "Spouse" else \
             (lambda: not_(switch((any_(D("../use8606"), D("../rothPart3")), D("../isSpouse8606")), (TRUE, D("../isSpouse5329")))))
    fact(f"{RR}/line1Part{who}", switch((all_(D("../on5329"), ownR()), D("../taxable")), (TRUE, z)), ["f5329.line1"], f"This payout's part of line 1 ({who.lower()})")
    fact(f"{RR}/exceptPart{who}", switch((ownAny(), D("../exceptPart")), (TRUE, z)), EX, f"This payout's part of line 2 ({who.lower()})")
    fact(f"{RR}/simplePart{who}", switch((ownR(), D("../simplePart")), (TRUE, z)), ["f5329.simple"], f"This payout's 25% part ({who.lower()})")
    fact(B5 + "line1", add(D(B5 + "line1Roth"), csum(f"{RR}/line1Part{who}")), ["f5329.line1", "f5329.roth_early", "f5329.recapture"],
         "Line 1: early payouts included in income (Roth payouts from Form 8606 line 25c plus recapture, and code 1 or S payouts that need this form)")
    fact(B5 + "line2", lesser(csum(f"{RR}/exceptPart{who}"), D(B5 + "line1")), EX, "Line 2: early payouts not subject to the additional tax (exceptions)")
    fact(B5 + "line3", sub(D(B5 + "line1"), D(B5 + "line2")), ["f5329.line3"], "Line 3: amount subject to the additional tax")
    fact(B5 + "simpleSubject", lesser(csum(f"{RR}/simplePart{who}"), D(B5 + "line3")), ["f5329.simple"], "Part of line 3 from a SIMPLE IRA in its first 2 years")
    fact(B5 + "line4", add(mul(D(B5 + "line3"), rational(F5["early_rate"]["rate"])), mul(D(B5 + "simpleSubject"), rational(F5["simple_rate"]["rate"] - F5["early_rate"]["rate"]))),
         ["f5329.line4", "f5329.simple"], "Line 4: 10% of line 3 (25% on the SIMPLE IRA part)")
    # Limits (Pub. 590-A; Form 5329 lines 10, 15, 19, 23)
    L = switch((D(B5 + "age50"), dollar(LIM["age50"])), (TRUE, dollar(LIM["value"])))
    oB = f"/form5329{other}/"
    compLimit = switch((D("/isFilingStatusMFJ"), greater(sub(add(D(B5 + "taxableCompensation"), D(oB + "taxableCompensation")),
                                                             D(oB + "traditionalContributions"), D(oB + "rothContributions")), z)),
                       (TRUE, D(B5 + "taxableCompensation")))
    fact(B5 + "compensationLimit", compLimit, ["f5329.compensation"],
         "Compensation that counts toward the limit (joint return: both spouses' compensation less the other spouse's IRA contributions)")
    fact(B5 + "traditionalLimit", lesser(L, D(B5 + "compensationLimit")), ["f5329.limit"], "Traditional IRA limit: $7,500 ($8,600 at 50 or older) or compensation, if smaller")
    fact(B5 + "line10", greater(sub(D(B5 + "traditionalLimit"), contrib), z), ["f5329.line10"], "Line 10: traditional limit less traditional and Roth contributions (not below 0)")
    fact(B5 + "line11", pv5("traditionalDistributions"), ["f5329.line11"], "Line 11: traditional IRA payouts included in income")
    fact(B5 + "line12", pv5("priorExcessReturned"), ["f5329.line12"], "Line 12: prior-year excess returned this year")
    fact(B5 + "line13", add(D(B5 + "line10"), D(B5 + "line11"), D(B5 + "line12")), ["f5329.line9"], "Line 13: lines 10, 11 and 12")
    fact(B5 + "line9", pv5("priorTraditionalExcess"), ["f5329.line9"], "Line 9: last year's excess")
    fact(B5 + "line14", greater(sub(D(B5 + "line9"), D(B5 + "line13")), z), ["f5329.line9"], "Line 14: prior-year excess still in the IRA")
    fact(B5 + "line15", greater(sub(greater(sub(trad, D(B5 + "traditionalLimit")), z), pv5("traditionalExcessWithdrawn")), z), ["f5329.line15", "f5329.withdrawn"],
         "Line 15: this year's traditional contributions over the limit, less what was taken out by the deadline")
    fact(B5 + "line16", add(D(B5 + "line14"), D(B5 + "line15")), ["f5329.line15"], "Line 16: total excess traditional IRA contributions")
    asked_if(B5 + "traditionalValue", sure(gt(D(B5 + "line16"), z)), ["f5329.line17"],
             "Value of all traditional IRAs on December 31 (including contributions for the year made after December 31)", typ="Dollar", default=z)
    fact(B5 + "line17", mul(lesser(D(B5 + "line16"), D(B5 + "traditionalValue")), rational(F5["excess_rate"]["rate"])), ["f5329.line17"],
         "Line 17: 6% of the smaller of line 16 or the year-end value")
    # Roth limit (Pub. 590-A Worksheet 2-2)
    W2 = B5 + "rothWs"
    start = switch((joint, dollar(RS["joint"])), (mfsTogether, dollar(RS["mfs_together"])), (TRUE, dollar(RS["other"])))
    end = switch((joint, dollar(RE["joint"])), (mfsTogether, dollar(RE["mfs_together"])), (TRUE, dollar(RE["other"])))
    rng = switch((any_(joint, mfsTogether), dollar(RG["joint"])), (TRUE, dollar(RG["other"])))
    fact(W2 + "Line6", lesser(L, D(B5 + "compensationLimit")), ["f5329.roth_limit"], "Worksheet 2-2 line 6: $7,500 ($8,600 at 50+) or compensation, if smaller")
    fact(W2 + "Line3", greater(sub(D("/rothMagi"), start), z), ["f5329.roth_limit"], "Worksheet 2-2 line 3: modified AGI over the start of the range")
    fact(W2 + "Line5Times1000", ratio1000(D(W2 + "Line3"), rng), ["f5329.roth_limit"], "Worksheet 2-2 line 5 x 1,000: line 3 / range, to 3 places, at most 1.000")
    fact(W2 + "Line7", mul(mul(mul(D(W2 + "Line6"), rational(100)), D(W2 + "Line5Times1000")), rational("1/100000")), ["f5329.roth_limit"], "Worksheet 2-2 line 7: line 6 x line 5")
    fact(W2 + "Line8", greater(mul(ceil_steps(greater(sub(D(W2 + "Line6"), D(W2 + "Line7")), z), 10), dollar(10)), dollar(F5["roth_min_limit"]["value"])),
         ["f5329.roth_limit"], "Worksheet 2-2 line 8: line 6 less line 7, rounded up to $10, at least $200")
    full = any_(lt(D("/rothMagi"), start), all_(mfsTogether, lte(D("/rothMagi"), z)))
    fact(B5 + "rothBase", switch((full, D(W2 + "Line6")), (gte(D("/rothMagi"), end), z), (TRUE, D(W2 + "Line8"))), ["f5329.roth_limit"],
         "Roth limit before traditional contributions: full below the income range, none at or above its end, Worksheet 2-2 line 8 inside it")
    fact(B5 + "rothLimit", greater(lesser(D(B5 + "rothBase"), sub(D(W2 + "Line6"), trad)), z), ["f5329.roth_limit"],
         "Roth IRA limit: the smaller of that or line 6 less traditional contributions (Worksheet 2-2 line 11)")
    fact(B5 + "line19", greater(sub(D(B5 + "rothLimit"), roth), z), ["f5329.line19"], "Line 19: Roth limit less Roth contributions (not below 0)")
    money_at(B5 + "rothDistributionsTyped", ["f5329.line20"], "Line 20: Roth IRA payouts this year (Form 8606 line 19 plus qualified payouts); blank uses Form 8606 line 19")
    fact(B5 + "line20", switch((complete(D(B5 + "writableRothDistributionsTyped")), D(B5 + "rothDistributionsTyped")), (TRUE, D(f"/form8606{who}/line19"))), ["f5329.line20"],
         "Line 20: Roth IRA payouts")
    fact(B5 + "line21", add(D(B5 + "line19"), D(B5 + "line20")), ["f5329.line18"], "Line 21: lines 19 and 20")
    fact(B5 + "line18", pv5("priorRothExcess"), ["f5329.line18"], "Line 18: last year's Roth excess")
    fact(B5 + "line22", greater(sub(D(B5 + "line18"), D(B5 + "line21")), z), ["f5329.line18"], "Line 22: prior-year Roth excess still in the account")
    fact(B5 + "line23", greater(sub(greater(sub(roth, D(B5 + "rothLimit")), z), pv5("rothExcessWithdrawn")), z), ["f5329.line23", "f5329.withdrawn"],
         "Line 23: this year's Roth contributions over the Roth limit, less what was taken out by the deadline")
    fact(B5 + "line24", add(D(B5 + "line22"), D(B5 + "line23")), ["f5329.line23"], "Line 24: total excess Roth contributions")
    asked_if(B5 + "rothValue", sure(gt(D(B5 + "line24"), z)), ["f5329.line25"],
             "Value of all Roth IRAs on December 31 (including contributions for the year made after December 31)", typ="Dollar", default=z)
    fact(B5 + "line25", mul(lesser(D(B5 + "line24"), D(B5 + "rothValue")), rational(F5["excess_rate"]["rate"])), ["f5329.line25"], "Line 25: 6% of the smaller of line 24 or the year-end value")
    # Part VII: HSAs (Form 8889 is per person; the /hsas/* item for this person)
    H = "/hsas/*"
    fact(f"{H}/limitRoom{who}", switch((own(), greater(sub(D("../line12"), D("../contributions")), z)), (TRUE, z)), ["f5329.line43"], f"Form 8889 line 12 less line 2 ({who.lower()})")
    fact(f"{H}/excessKept{who}", switch((all_(own(), not_(D("../excessWithdrawn"))), D("../excess")), (TRUE, z)), ["f5329.line47"], f"Excess left in the HSA ({who.lower()})")
    fact(f"{H}/taxablePayouts{who}", switch((own(), D("../line16")), (TRUE, z)), ["f5329.line44"], f"Form 8889 line 16 ({who.lower()})")
    fact(B5 + "line42", pv5("priorHsaExcess"), ["f5329.line42"], "Line 42: last year's HSA excess")
    fact(B5 + "line43", csum(f"{H}/limitRoom{who}"), ["f5329.line43"], "Line 43: contributions under the limit (Form 8889 line 12 less line 2)")
    fact(B5 + "line44", csum(f"{H}/taxablePayouts{who}"), ["f5329.line44"], "Line 44: taxable HSA payouts (Form 8889 line 16)")
    fact(B5 + "line45", add(D(B5 + "line43"), D(B5 + "line44")), ["f5329.line42"], "Line 45: lines 43 and 44")
    fact(B5 + "line46", greater(sub(D(B5 + "line42"), D(B5 + "line45")), z), ["f5329.line42"], "Line 46: prior-year HSA excess still in the account")
    fact(B5 + "line47", csum(f"{H}/excessKept{who}"), ["f5329.line47"], "Line 47: this year's HSA contributions over the limit, not taken out by the deadline")
    fact(B5 + "line48", add(D(B5 + "line46"), D(B5 + "line47")), ["f5329.line47"], "Line 48: total excess HSA contributions")
    asked_if(B5 + "hsaValue", sure(gt(D(B5 + "line48"), z)), ["f5329.line49"], "Value of all HSAs on December 31 (including contributions for the year made after December 31)",
             typ="Dollar", default=z)
    fact(B5 + "line49", mul(lesser(D(B5 + "line48"), D(B5 + "hsaValue")), rational(F5["excess_rate"]["rate"])), ["f5329.line49"], "Line 49: 6% of the smaller of line 48 or the year-end value")
    # Part IX: missed required minimum distributions
    short = greater(sub(pv5("rmdRequired"), pv5("rmdTaken")), z)
    asked_if(B5 + "rmdCorrected", gt(short, z), ["f5329.rmd_corrected"],
             "The required minimum distribution was short. Was (or will) the whole shortfall be taken out of that same account during the correction window "
             "(generally by the end of the second year after this one), with this return reporting the tax? Then the rate is 10% instead of 25%", default=FALSE)
    asked_if(B5 + "rmdWaiver", gt(short, z), ["f5329.rmd_waiver"],
             "Will you ask the IRS to waive the tax on the missed distribution (a reasonable error that you are fixing)?", default=FALSE)
    cor = D(B5 + "rmdCorrected")
    fact(B5 + "line52a", switch((cor, pv5("rmdRequired")), (TRUE, z)), ["f5329.part9"], "Line 52a: minimum required from plans fixed during the correction window")
    fact(B5 + "line52b", switch((cor, z), (TRUE, pv5("rmdRequired"))), ["f5329.part9"], "Line 52b: minimum required from all other plans")
    fact(B5 + "line53a", switch((cor, pv5("rmdTaken")), (TRUE, z)), ["f5329.part9"], "Line 53a: amount taken from the plans on line 52a")
    fact(B5 + "line53b", switch((cor, z), (TRUE, pv5("rmdTaken"))), ["f5329.part9"], "Line 53b: amount taken from the other plans")
    fact(B5 + "line54a", mul(greater(sub(D(B5 + "line52a"), D(B5 + "line53a")), z), rational(F5["rmd_corrected_rate"]["rate"])), ["f5329.part9", "f5329.rmd_corrected"],
         "Line 54a: 10% of the shortfall corrected in time")
    fact(B5 + "line54b", mul(greater(sub(D(B5 + "line52b"), D(B5 + "line53b")), z), rational(F5["rmd_rate"]["rate"])), ["f5329.part9"], "Line 54b: 25% of the shortfall")
    fact(B5 + "line55", add(D(B5 + "line54a"), D(B5 + "line54b")), ["f5329.part9"], "Line 55: tax on the missed distribution")
    fact(B5 + "excessTaxes", add(D(B5 + "line17"), D(B5 + "line25"), D(B5 + "line49"), D(B5 + "line55")), ["f5329.schedule2"],
         "Lines 17, 25, 49 and 55: the excess-contribution and missed-distribution taxes")
    fact(B5 + "needed", any_(gt(D(B5 + "line1"), z), gt(D(B5 + "excessTaxes"), z), gt(D(B5 + "line16"), z), gt(D(B5 + "line24"), z), gt(D(B5 + "line48"), z)),
         ["f5329.who_files"], "This person files Form 5329")
fact("/rothMagi", add(sub(D("/adjustedGrossIncome"), D("/form8606You/line18"), D("/form8606Spouse/line18"), D("/form8606You/planRothTaxable"), D("/form8606Spouse/planRothTaxable")),
                      D("/schedule1/line21")), ["f5329.roth_magi"],
     "Modified AGI for Roth IRA purposes (Pub. 590-A Worksheet 2-1): AGI less this year's conversion and plan-to-Roth income, plus the student loan interest deduction")
fact("/form5329/needed", any_(D("/form5329You/needed"), D("/form5329Spouse/needed")), ["f5329.who_files"], "Form 5329 is needed for you or your spouse")
asked_if("/form5329OtherParts", sure(D("/form5329/needed")), ["f5329.other_parts"],
         "Form 5329 check: any Coverdell ESA, 529 plan or ABLE account payouts included in income, excess contributions to a Coverdell ESA, Archer MSA, ABLE "
         "or Trump account, or a traditional IRA contribution you will deduct on Schedule 1 line 20?", default=FALSE)
fact("/stops/form5329OtherParts", D("/form5329OtherParts"), ["f5329.other_parts"],
     "Form 5329 Parts II, V, VI, VIII, X or XI (education, ABLE, Archer MSA, Trump accounts) or a deductible IRA contribution: not encoded")
fact("/stops/rmdWaiver", any_(D("/form5329You/rmdWaiver"), D("/form5329Spouse/rmdWaiver")), ["f5329.rmd_waiver"],
     "Waiver requested for a missed required minimum distribution: the 'RC' entry and statement are not encoded")
STOPS += ["form5329OtherParts", "rmdWaiver"]
excess_all = add(D("/form5329You/excessTaxes"), D("/form5329Spouse/excessTaxes"))
fact("/schedule2/line18", z if Y25 else rnd(excess_all), ["f5329.schedule2"],
     "Schedule 2 line 18: additional tax on excess contributions or accumulations (Form 5329 lines 17, 25, 49 and 55)")
fact("/schedule2/line5", rnd(add(mul(csum(f"{RR}/earlyTaxable"), rational(P["retirement"]["early_distribution_rate"]["rate"])),
                                 D("/form5329You/line4"), D("/form5329Spouse/line4"), *([excess_all] if Y25 else []))),
     ["r.early_distribution", "f5329.roth_early", "f5329.line4", "f5329.schedule2"],
     "Schedule 2 line 5: 10% additional tax on early payouts (code 1 with no exception) plus Form 5329 line 4"
     + (" and lines 17, 25, 49 and 55 (one line on the 2025 form)" if Y25 else ""))
fact("/flags/iraDeductionNotFigured", gt(add(D("/form5329You/traditionalContributions"), D("/form5329Spouse/traditionalContributions")), z), ["f5329.line15"],
     "Traditional IRA contributions entered: whether they are deductible (Schedule 1 line 20) is not figured; a deductible one means AGI has to be typed")

# =====================================================================================================================
# Layer 19: Schedule E Part I + Form 8582
# =====================================================================================================================
CURRENT = "scheduleE"
RT = P["rental"]
E_ = "/rentals/*"
fact("/rentals", el("Collection"), ["se1.part1"], "One item per rental property or royalty source (Schedule E line 1a column)", kind="Writable")
fact(f"{E_}/name", el("String"), ["se1.part1"], "Your label for the property (line 1a address is yours to copy; it is not stored)", kind="Writable")
fact(f"{E_}/propertyType", el("Int"), ["se1.type"],
     "Line 1b type of property: 1 single family, 2 multi-family, 3 vacation/short-term, 4 commercial, 5 land, 6 royalties, 7 self-rental, 8 other", kind="Writable")
fact(f"{E_}/writableFairRentalDays", el("Int"), ["se1.days"], "Line 2: days rented at a fair rental price", kind="Writable")
fact(f"{E_}/fairRentalDays", switch((complete(D("../writableFairRentalDays")), D("../writableFairRentalDays")), (TRUE, I0)), ["se1.days"], "Fair rental days (0 if blank)")
fact(f"{E_}/writablePersonalUseDays", el("Int"), ["se1.days"], "Line 2: days of personal use (yours, family's, or anyone paying less than fair rent)", kind="Writable")
fact(f"{E_}/personalUseDays", switch((complete(D("../writablePersonalUseDays")), D("../writablePersonalUseDays")), (TRUE, I0)), ["se1.days"], "Personal use days (0 if blank)")
EXPENSES_E = [("advertising", "5"), ("autoTravel", "6"), ("cleaningMaintenance", "7"), ("commissions", "8"), ("insurance", "9"), ("legalProfessional", "10"),
              ("managementFees", "11"), ("mortgageInterest", "12"), ("vehicleLoanInterest", "13a"), ("otherInterest", "13b"), ("repairs", "14"),
              ("supplies", "15"), ("taxes", "16"), ("utilities", "17"), ("depreciation", "18"), ("otherExpenses", "19")]
for box, line in [("rents", "3"), ("royalties", "4")] + [(k, l) for k, l in EXPENSES_E]:
    writable_box(E_, box, ["se1.lines" if line not in ("18",) else "se1.depreciation"], f"Line {line}: {box}")
writable_box(E_, "priorUnallowedLoss", ["pal.prior_unallowed"], "Prior-year unallowed passive loss for this property (last year's Form 8582 worksheets)")
pt = D("../propertyType")
fact(f"{E_}/isRoyalty", eq(pt, Ii(6)), ["se1.type"], "Royalty property (type 6): not a passive rental")
fact(f"{E_}/typeInvalid", any_(lt(pt, Ii(1)), gt(pt, Ii(8))), ["se1.type"], "Property type is not 1-8")
fd, pd = D("../fairRentalDays"), D("../personalUseDays")
fact(f"{E_}/usedAsHome", all_(not_(D("../isRoyalty")), gt(pd, Ii(RT["personal_use_days"]["value"])), gt(mul(pd, Ii(round(1 / RT["personal_use_days"]["rate"]))), fd)),
     ["se1.home_use"], "Used as a home: personal use more than the greater of 14 days or 10% of fair rental days")
fact(f"{E_}/excluded", all_(D("../usedAsHome"), lt(fd, Ii(RT["minimal_rental_days"]["value"]))), ["se1.minimal_rental"],
     "Rented fewer than 15 days and used as a home: the rent isn't reported and the expenses aren't deducted as rental expenses")
asked_if(f"{E_}/expensesAreRentalShare", all_(gt(pd, I0), not_(D("../usedAsHome")), not_(D("../isRoyalty"))), ["se1.divide_expenses"],
         "This property had personal use days. Are the expenses entered only the rental part (each expense split by rental days / total days used)?", default=TRUE)
asked_if(f"{E_}/averageStayShort", eq(pt, Ii(3)), ["se1.short_term"],
         "Vacation or short-term rental: was the average guest stay 7 days or less (or 30 days or less with significant services)? Then it is not a rental activity "
         "for the passive rules (or belongs on Schedule C)", default=FALSE)
line20 = add(*[D(f"../{k}") for k, _ in EXPENSES_E])
fact(f"{E_}/line20", switch((D("../excluded"), z), (TRUE, line20)), ["se1.lines"], "Line 20: total expenses (lines 5 through 19)")
fact(f"{E_}/line3", switch((D("../excluded"), z), (TRUE, D("../rents"))), ["se1.lines"], "Line 3: rents received")
fact(f"{E_}/line4", switch((D("../excluded"), z), (TRUE, D("../royalties"))), ["se1.lines"], "Line 4: royalties received")
fact(f"{E_}/line21", sub(add(D("../line3"), D("../line4")), D("../line20")), ["se1.line21"], "Line 21: rents and royalties less total expenses")
fact(f"{E_}/isRental", all_(not_(D("../isRoyalty")), not_(D("../excluded"))), ["pal.rental"], "A rental real estate activity (passive)")
fact(f"{E_}/colA", switch((D("../isRental"), greater(D("../line21"), z)), (TRUE, z)), ["pal.part4"], "Form 8582 Part IV column (a): net income")
fact(f"{E_}/colB", switch((D("../isRental"), greater(sub(z, D("../line21")), z)), (TRUE, z)), ["pal.part4"], "Form 8582 Part IV column (b): net loss")
fact(f"{E_}/colC", switch((D("../isRental"), D("../priorUnallowedLoss")), (TRUE, z)), ["pal.part4", "pal.prior_unallowed"], "Form 8582 Part IV column (c): prior-year unallowed loss")
fact(f"{E_}/overall", sub(D("../colA"), D("../colB"), D("../colC")), ["pal.part4"], "Overall gain (column d) or loss (column e)")
fact(f"{E_}/colE", greater(sub(z, D("../overall")), z), ["pal.part4"], "Column (e): overall loss")
asked_if(f"{E_}/activelyParticipated", all_(D("../isRental"), gt(add(D("../colB"), D("../colC")), z)), ["pal.active_participation"],
         "Did you (or your spouse) actively participate in this rental: own at least 10% and make management decisions such as approving tenants, setting rents "
         "or approving repairs (a manager may do the day-to-day work)?", default=TRUE)
asked_if(f"{E_}/allAtRisk", lt(D("../line21"), z), ["se1.at_risk"],
         "This property shows a loss. Is all of your investment in it at risk (paid with your own money or loans you are personally liable for; not nonrecourse "
         "financing from a seller or a related person)?", default=TRUE)
anyRental = gt(el("CollectionSize", D("/rentals")), I0)
asked_if("/rentalSpecialCases", anyRental, ["pal.not_encoded", "se1.qbi"],
         "Rental check: are you a real estate professional (more than half your work and 750+ hours in real property businesses); do you treat a rental as a trade or "
         "business for the QBI deduction; did you sell or give away a rental this year; is a rental held through a partnership or LLC filing its own return; or do "
         "you have passive income or losses other than these rentals (K-1s, businesses you don't work in)?", default=FALSE)
PA = "/form8582/line"
fact(PA + "1a", csum(f"{E_}/colA"), ["pal.part1"], "Line 1a: rental activities with net income")
fact(PA + "1b", csum(f"{E_}/colB"), ["pal.part1"], "Line 1b: rental activities with net loss")
fact(PA + "1c", csum(f"{E_}/colC"), ["pal.part1", "pal.prior_unallowed"], "Line 1c: prior-year unallowed losses")
fact(PA + "1d", sub(D(PA + "1a"), D(PA + "1b"), D(PA + "1c")), ["pal.part1"], "Line 1d: lines 1a, 1b and 1c combined")
fact(PA + "3", D(PA + "1d"), ["pal.line3"], "Line 3: line 1d (no other passive activities here)")
fact("/form8582/hasLoss", lt(D(PA + "3"), z), ["pal.line3"], "Line 3 is a loss: the special allowance limits it")
asked_if("/form8582/magiTyped", all_(D("/form8582/hasLoss"), D("/hasOtherIncomeOrAdjustments")), ["pal.line6"],
         "Form 8582 line 6: your modified AGI for the rental allowance: AGI figured without any rental loss, taxable social security, IRA deduction, student loan "
         "interest deduction or deduction for half of self-employment tax (you have other income, so it can't be added up here)", typ="Dollar", default=z)
magi_parts = sub(add(D("/form1040/line1z"), D("/form1040/line2b"), D("/form1040/line3b"), D("/form1040/line4b"), D("/form1040/line5b"), D("/form1040/line7a"),
                     D("/schedule1/line3"), D("/schedule1/line8b"), D("/schedule1/line8f"), D("/schedule1/line8i"), D("/schedule1/line8z"), D("/scheduleE/royaltyNet")),
                 D("/schedule1/line13"), D("/schedule1/line18"))   # not line 15: MAGI leaves out the self-employment tax deduction
fact(PA + "6", greater(switch((D("/hasOtherIncomeOrAdjustments"), D("/form8582/magiTyped")), (TRUE, magi_parts)), z), ["pal.line6"],
     "Line 6: modified AGI, without the rental losses, taxable social security, or the IRA, student loan interest and self-employment tax deductions (not below 0)")
mfsApart = all_(mfsS, not_(D("/mfsLivedWithSpouse")))
fact(PA + "4", switch((D("/form8582/hasLoss"), sub(z, D(PA + "3"))), (TRUE, z)), ["pal.part2"], "Line 4: the loss on line 1d (= line 3), as a positive number")
fact(PA + "5", switch((mfsApart, dollar(RT["allowance_phaseout_start"]["mfs_apart"])), (TRUE, dollar(RT["allowance_phaseout_start"]["value"]))), ["pal.line5"],
     "Line 5: $150,000 ($75,000 married filing separately and lived apart all year)")
fact(PA + "7", greater(sub(D(PA + "5"), D(PA + "6")), z), ["pal.part2"], "Line 7: line 5 less line 6 (not below 0)")
fact(PA + "8", lesser(mul(D(PA + "7"), rational(RT["allowance_phaseout_rate"]["rate"])),
                      switch((mfsApart, dollar(RT["special_allowance"]["mfs_apart"])), (TRUE, dollar(RT["special_allowance"]["value"])))), ["pal.line8"],
     "Line 8: 50% of line 7, at most $25,000 ($12,500 married filing separately and lived apart)")
fact(PA + "9", switch((not_(D("/form8582/hasLoss")), z), (mfsTogether, z), (TRUE, lesser(D(PA + "4"), D(PA + "8")))), ["pal.part2", "pal.line5"],
     "Line 9: special allowance, the smaller of line 4 or line 8 (0 married filing separately and lived together)")
fact(PA + "10", D(PA + "1a"), ["pal.part3"], "Line 10: income on line 1a")
fact(PA + "11", add(D(PA + "9"), D(PA + "10")), ["pal.part3"], "Line 11: total losses allowed")
# allocation (Parts VI, VII, VIII), per property, in cents (division rounds to the cent)
fact("/form8582/totalColE", csum(f"{E_}/colE"), ["pal.part6"], "Total of the overall losses (Part VI column (a))")
fact(f"{E_}/specialShare", switch((all_(gt(D("../colE"), z), gt(D("/form8582/totalColE"), z)),
                                   el("Divide", el("Dividend", mul(D(PA + "9"), D("../colE"))), el("Divisors", D("/form8582/totalColE")))), (TRUE, z)),
     ["pal.part6"], "Part VI column (c): this property's share of the special allowance (line 9 x its loss / all losses)")
fact(f"{E_}/afterSpecial", sub(D("../colE"), D("../specialShare")), ["pal.part6"], "Part VI column (d): loss left after the special allowance")
fact("/form8582/totalAfterSpecial", csum(f"{E_}/afterSpecial"), ["pal.part7"], "Part VII column (a) total")
fact("/form8582/unallowedTotal", switch((D("/form8582/hasLoss"), greater(sub(D(PA + "4"), D(PA + "9")), z)), (TRUE, z)), ["pal.part7"],
     "Part VII line C: line 3 (as a positive number) less line 9")
fact(f"{E_}/unallowed", switch((all_(gt(D("../afterSpecial"), z), gt(D("/form8582/totalAfterSpecial"), z)),
                                el("Divide", el("Dividend", mul(D("/form8582/unallowedTotal"), D("../afterSpecial"))), el("Divisors", D("/form8582/totalAfterSpecial")))),
                               (TRUE, z)), ["pal.part7", "pal.carryforward"],
     "Part VII column (c): this property's unallowed loss, carried to next year (keep it)")
fact(f"{E_}/allowedLoss", greater(sub(add(D("../colB"), D("../colC")), D("../unallowed")), z), ["pal.part8"],
     "Part VIII column (c): loss allowed this year (this year's loss plus prior-year loss, less the unallowed part)")
fact(f"{E_}/line22", switch((D("../isRental"), sub(z, D("../allowedLoss"))), (TRUE, z)), ["se1.line22", "pal.part8"],
     "Line 22: deductible rental real estate loss after the Form 8582 limit (a negative number)")
fact(f"{E_}/royaltyLoss", switch((D("../isRoyalty"), greater(sub(z, D("../line21")), z)), (TRUE, z)), ["se1.line25"], "Royalty loss on line 21")
fact(f"{E_}/positive21", greater(D("../line21"), z), ["se1.line24"], "Line 21 if positive")
fact(f"{E_}/royaltyLine21", switch((D("../isRoyalty"), D("../line21")), (TRUE, z)), ["se1.line21"], "Line 21 of a royalty property")
fact(f"{E_}/royaltyGross", switch((D("../isRoyalty"), D("../line4")), (TRUE, z)), ["se1.line23"], "Line 4 of a royalty property")
fact(f"{E_}/royaltyExpenses", switch((D("../isRoyalty"), D("../line20")), (TRUE, z)), ["se1.line23"], "Line 20 of a royalty property")
fact(f"{E_}/rentalRents", switch((D("../isRoyalty"), z), (TRUE, D("../line3"))), ["se1.line23"], "Line 3 of a rental property")
SE_ = "/scheduleE/line"
fact(SE_ + "23a", csum(f"{E_}/rentalRents"), ["se1.line23"], "Line 23a: rents (line 3) for all rental properties")
fact(SE_ + "23b", csum(f"{E_}/royaltyGross"), ["se1.line23"], "Line 23b: royalties (line 4) for all royalty properties")
fact(SE_ + "23c", csum(f"{E_}/mortgageInterest"), ["se1.line23"], "Line 23c: mortgage interest (line 12), all properties")
fact(SE_ + "23d", csum(f"{E_}/depreciation"), ["se1.line23"], "Line 23d: depreciation (line 18), all properties")
fact(SE_ + "23e", csum(f"{E_}/line20"), ["se1.line23"], "Line 23e: total expenses (line 20), all properties")
fact(SE_ + "24", csum(f"{E_}/positive21"), ["se1.line24"], "Line 24: income, the positive amounts on line 21")
fact(SE_ + "25", sub(z, csum(f"{E_}/royaltyLoss"), csum(f"{E_}/allowedLoss")), ["se1.line25"], "Line 25: royalty losses and rental losses from line 22 (negative)")
fact(SE_ + "26", add(D(SE_ + "24"), D(SE_ + "25")), ["se1.line26"], "Line 26: total rental real estate and royalty income or (loss)")
fact("/scheduleE/royaltyNet", csum(f"{E_}/royaltyLine21"), ["pal.line6"], "Royalty income less royalty expenses (not passive; counts in the line 6 modified AGI)")
fact("/scheduleE/eicRoyalty", greater(sub(D(SE_ + "23b"), csum(f"{E_}/royaltyExpenses")), z), ["eic.investment_income"], "Pub. 596 Worksheet 1 line 10: royalty income less its expenses")
fact("/scheduleE/eicPassive", greater(sub(D(SE_ + "26"), D("/scheduleE/royaltyNet")), z), ["eic.investment_income"], "Pub. 596 Worksheet 1 line 13: net passive rental income (not below 0)")
fact("/schedule1/line5", rnd(D(SE_ + "26")), ["se1.line26"], "Schedule 1 line 5: rental real estate and royalties (Schedule E line 26)")
fact("/scheduleE/carryforward", csum(f"{E_}/unallowed"), ["pal.carryforward"], "Unallowed rental losses carried to next year (total)")
for name, cond, rules, desc in [
    ("rentalTypeInvalid", anyp(f"{E_}/typeInvalid"), ["se1.type"], "A rental's propertyType is not 1-8"),
    ("rentalUsedAsHome", anyp(f"{E_}/homeStop"), ["se1.home_use"],
     "A property used as a home (personal use over 14 days and 10% of rental days) and rented 15 days or more: Pub. 527 chapter 5 expense split and limit not encoded"),
    ("rentalExpensesNotDivided", anyp(f"{E_}/notDivided"), ["se1.divide_expenses"], "A property with personal use whose expenses aren't divided: not encoded"),
    ("rentalShortStay", anyp(f"{E_}/shortStay"), ["se1.short_term"], "A short-stay rental (average stay 7 days or less): not a rental activity, not encoded"),
    ("rentalSelfRental", anyp(f"{E_}/selfRental"), ["pal.not_encoded"], "A self-rental (type 7), or a land rental (type 5) with income next to rental losses: that income is treated as nonpassive, not encoded"),
    ("rentalNotActive", anyp(f"{E_}/notActive"), ["pal.active_participation"], "A rental loss without active participation: Form 8582 Part V is not encoded"),
    ("rentalAtRisk", anyp(f"{E_}/notAtRisk"), ["se1.at_risk"], "A rental loss with money not at risk: Form 6198 is not encoded"),
    ("rentalRoyaltyPriorLoss", anyp(f"{E_}/royaltyPrior"), ["pal.prior_unallowed"], "A prior-year unallowed passive loss on a royalty: royalties aren't passive here; check it"),
    ("rentalSpecialCases", D("/rentalSpecialCases"), ["pal.not_encoded", "se1.qbi"],
     "Real estate professional, rental QBI as a trade or business, a rental sold this year, a rental partnership, or other passive activities: not encoded"),
]:
    fact(f"/stops/{name}", cond, rules, desc)
    STOPS.append(name)
fact(f"{E_}/homeStop", all_(D("../usedAsHome"), not_(D("../excluded"))), ["se1.home_use"], "Used as a home and rented 15 days or more")
fact(f"{E_}/notDivided", not_(D("../expensesAreRentalShare")), ["se1.divide_expenses"], "Personal use, expenses not divided")
fact(f"{E_}/shortStay", D("../averageStayShort"), ["se1.short_term"], "Average stay 7 days or less")
fact(f"{E_}/selfRental", any_(eq(pt, Ii(7)), all_(eq(pt, Ii(5)), gt(D("../line21"), z), gt(add(D("/form8582/line1b"), D("/form8582/line1c")), z))), ["pal.not_encoded"],
     "Self-rental, or land rented at a profit while other rentals show losses (its income is not passive)")
fact(f"{E_}/notActive", not_(D("../activelyParticipated")), ["pal.active_participation"], "No active participation")
fact(f"{E_}/notAtRisk", not_(D("../allAtRisk")), ["se1.at_risk"], "Not all at risk")
fact(f"{E_}/royaltyPrior", all_(D("../isRoyalty"), gt(D("../priorUnallowedLoss"), z)), ["pal.prior_unallowed"], "Royalty with a prior passive loss")
fact("/flags/rentalExcluded", anyp(f"{E_}/excluded"), ["se1.minimal_rental"],
     "A home rented out fewer than 15 days: that rent is not income and its expenses are not rental expenses (mortgage interest and taxes can still go on Schedule A)")
fact("/flags/rentalLossCarryforward", gt(D("/scheduleE/carryforward"), z), ["pal.carryforward"],
     "Part of the rental loss isn't allowed this year: keep each property's unallowed amount; it carries to next year and is freed when you sell the property")
fact("/flags/rentalDepreciation", gt(D(SE_ + "23d"), z), ["se1.depreciation"],
     "Depreciation on Schedule E: Form 4562 is needed for property placed in service this year; keep the depreciation record (it lowers your basis when you sell)")
fact("/flags/rentalNoDepreciation", all_(anyRental, eq(D(SE_ + "23d"), z), gt(D(SE_ + "23a"), z)), ["se1.depreciation"],
     "Rental income with no depreciation: depreciation you could have taken still reduces your basis when you sell ('allowed or allowable'); check whether it was left out")
fact("/flags/miscRentsNotOnScheduleE", all_(anyRental, gt(add(csum("/form1099Miscs/*/box1"), csum("/form1099Miscs/*/box2")), add(D(SE_ + "23a"), D(SE_ + "23b")))),
     ["misc.rents_royalties", "se1.part1"], "1099-MISC rents (box 1) and royalties (box 2) add up to more than the rents and royalties on Schedule E: check that every one is entered")
