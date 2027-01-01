#!/usr/bin/env python3
"""
Build the fact dictionary (IRS Fact Graph 3.1 XML) for the 1099 layer.

Fact paths follow Direct File's conventions (writableX + derived X with a $0
default for blank boxes; /interestReports/* collection) so these modules can be
merged back into a Direct File-style dictionary. Every fact's <Description>
starts with the rule ids that justify it, e.g. "[int.box1.taxable]"; those ids
resolve to rules/*.yaml, where each rule quotes the IRS source.

Dollar amounts are read from params/ty<year>.yaml (checked by check_params.py),
never typed here.

TY=2026 (default) writes graph/*.xml. TY=2025 writes graph/ty2025/*.xml for checking last
year's return: same fact paths (so the engine API is the same), 2025 amounts, no 2026-only
items, 2025 tip and overtime inputs, and descriptions moved to 2025 years, amounts and line
numbers (tools/year2025.py).
"""
import os, re
from pathlib import Path
from xml.sax.saxutils import escape
import yaml

ROOT = Path(__file__).resolve().parent.parent
TY = os.environ.get("TY", "2026")
Y25 = TY == "2025"
P = yaml.safe_load((ROOT / "params" / f"ty{TY}.yaml").read_text())
if Y25:
    import sys; sys.path.insert(0, str(ROOT / "tools"))
    from year2025 import to2025, relabel

def year_text(path, d):
    """2025 build: years back one, 2026 amounts to 2025 amounts, 2026 line numbers to the 2025 forms'."""
    if not Y25:
        return d
    form = None
    if path.startswith("/schedule1A/line"):
        form = "schedule1A"
    elif re.match(r"/form8959/line1[3-8]$", path):
        form = "form8959"
    elif re.match(r"/form8995/line1[89]$", path):
        form = "form8995"
    elif CURRENT == "deductions" and not re.match(r"/(saltWorksheet|mipWorksheet|itemizedWorksheet|form1040)/", path):
        form = "scheduleA"
    if form:  # every bare "line N" here is this form's line, so relabel them all once
        d = relabel(d, form)
    d = to2025(d, skip=form)
    return d
STATUS = {"single": "single", "mfj": "marriedFilingJointly", "mfs": "marriedFilingSeparately",
          "hoh": "headOfHousehold", "qss": "qualifiedSurvivingSpouse"}

def flat(path):
    """The Fact Graph only nests paths under collections, so '/form1040/line2b' becomes '/form1040Line2b'."""
    if "*" in path or path.startswith("..") or path.count("/") < 2:
        return path
    head, *rest = path.strip("/").split("/")
    return "/" + head + "".join(r[0].upper() + r[1:] for r in rest)

# ---------- tiny XML DSL ----------
def el(tag, *kids, **attrs):
    a = "".join(f' {k}="{escape(str(v))}"' for k, v in attrs.items())
    if not kids:
        return f"<{tag}{a}/>"
    return f"<{tag}{a}>" + "".join(kids) + f"</{tag}>"
def txt(tag, value): return f"<{tag}>{escape(str(value))}</{tag}>"
D = lambda p: el("Dependency", path=flat(p))
def dollar(x): return txt("Dollar", f"{x:.2f}" if isinstance(x, float) else x)
def rational(x):
    from fractions import Fraction
    f = Fraction(str(x)); return txt("Rational", f"{f.numerator}/{f.denominator}")
TRUE, FALSE = el("True"), el("False")
add = lambda *k: el("Add", *k)
sub = lambda a, *b: el("Subtract", el("Minuend", a), el("Subtrahends", *b))
mul = lambda *k: el("Multiply", *k)
gt = lambda a, b: el("GreaterThan", el("Left", a), el("Right", b))
gte = lambda a, b: el("GreaterThanOrEqual", el("Left", a), el("Right", b))
lt = lambda a, b: el("LessThan", el("Left", a), el("Right", b))
lte = lambda a, b: el("LessThanOrEqual", el("Left", a), el("Right", b))
eq = lambda a, b: el("Equal", el("Left", a), el("Right", b))
any_ = lambda *k: el("Any", *k)
all_ = lambda *k: el("All", *k)
not_ = lambda k: el("Not", k)
csum = lambda p: el("CollectionSum", D(p))
rnd = lambda k: el("Round", k)
lesser = lambda *k: el("LesserOf", *k)
greater = lambda *k: el("GreaterOf", *k)
complete = lambda k: el("IsComplete", k)
def floor_steps(excess, step):
    """Whole number of full `step`s in `excess` (>= 0). Dollar division rounds to cents, which can push x.999 up
    to the next whole number, so the result is checked by multiplying back and corrected by one if needed."""
    q = el("Floor", mul(excess, rational(f"1/{step}")))
    return switch((gt(mul(q, rational(step)), excess), sub(q, dollar(1))), (TRUE, q))
def ceil_steps(excess, step):
    """Number of `step`s or parts of a step in `excess`; rounding can pull x.001 down to x.00, so check and correct."""
    q = el("Ceiling", mul(excess, rational(f"1/{step}")))
    return switch((lt(mul(q, rational(step)), excess), add(q, dollar(1))), (TRUE, q))
def switch(*cases):  # cases: (when, then); last when may be TRUE
    return el("Switch", *[el("Case", el("When", w), el("Then", t)) for w, t in cases])
def status_is(*keys): return any_(*[D(f"/isFilingStatus{k.upper()}") for k in keys])

FACTS = {}
def fact(path, body, rules=(), desc="", kind="Derived", placeholder=None):
    d = (" ".join(f"[{r}]" for r in rules) + " " + year_text(path, desc)).strip()
    d = re.sub(r"\{Y([+-]\d)\}", lambda m: str(int(TY) + int(m.group(1))), d)   # {Y-4}: a year relative to the tax year (not moved again by year_text)
    parts = [txt("Description", d)] if d else []
    parts.append(el(kind, body))
    if placeholder is not None:
        parts.append(el("Placeholder", placeholder))
    FACTS.setdefault(CURRENT, []).append(el("Fact", *parts, path=flat(path)))

def writable_box(base, box, rules, desc):
    """Direct File pattern: writable box + derived box that is $0 when left blank."""
    fact(f"{base}/writable{box[0].upper()+box[1:]}", el("Dollar"), rules, desc + " (as typed from the form)", kind="Writable")
    fact(f"{base}/{box}", switch((complete(D(f"../writable{box[0].upper()+box[1:]}")), D(f"../writable{box[0].upper()+box[1:]}")),
                                 (TRUE, dollar(0))), rules, desc + " ($0 if blank)")

def asked_if(path, needed, rules, desc, typ="Boolean", default=FALSE):
    """A question the filer must answer only when `needed` is true. If needed and unanswered,
    the fact is incomplete, and everything downstream of it is incomplete too."""
    w = path.rsplit("/", 1)
    wpath = f"{w[0]}/writable{w[1][0].upper()+w[1][1:]}"
    fact(wpath, el(typ), rules, desc, kind="Writable")
    rel = "../" + wpath.rsplit("/", 1)[1] if "/*/" in path else wpath
    fact(path, switch((not_(needed), default), (TRUE, D(rel))), rules, desc + " (only asked when relevant)")

def money_in(path, rules, desc):
    w = "/writable" + path[1].upper() + path[2:]
    fact(w, el("Dollar"), rules, desc, kind="Writable")
    fact(path, switch((complete(D(w)), D(w)), (TRUE, dollar(0))), rules, desc + " ($0 if blank)")

# ---------- filers ----------
CURRENT = "filers"
fact("/filingStatusOptions", el("EnumOptions", *[txt("String", v) for v in STATUS.values()]), desc="Filing status options")
fact("/filingStatus", el("Enum", optionsPath="/filingStatusOptions"), desc="Filing status", kind="Writable")
for k, v in STATUS.items():
    fact(f"/isFilingStatus{k.upper()}", eq(D("/filingStatus"), txt_enum := f'<Enum optionsPath="/filingStatusOptions">{v}</Enum>'),
         desc=f"Filing status is {v}")

# Head of household and qualifying surviving spouse are checked, not taken on trust (rules/filing_status.yaml).
hohS, qssS = D("/isFilingStatusHOH"), D("/isFilingStatusQSS")
asked_if("/hohConsideredUnmarried", hohS, ["fs.hoh"],
         "Head of household: were you unmarried at the end of 2026, or considered unmarried? Considered unmarried means legally separated "
         "under a final decree; or married but you lived apart from your spouse for the last 6 months of 2026, file separately, paid over half "
         "the cost of your home, and it was the main home of your child, stepchild or foster child for over half the year; or your spouse was "
         "a nonresident alien all year and you didn't choose to treat them as a resident.")
asked_if("/hohHomeAndQualifyingPerson", hohS, ["fs.hoh"],
         "Head of household: did you pay over half the cost of keeping up a home that, for more than half of 2026, was also the home of a "
         "qualifying person (your dependent, or your qualifying child who isn't your dependent, not counting someone who is your dependent only "
         "because they lived with you all year or under a multiple support agreement)? A dependent parent's home counts if you paid over half "
         "of it for all of 2026, even if they didn't live with you.")
fact("/stops/hohNotEligible", all_(hohS, any_(all_(complete(D("/hohConsideredUnmarried")), not_(D("/hohConsideredUnmarried"))),
                                              all_(complete(D("/hohHomeAndQualifyingPerson")), not_(D("/hohHomeAndQualifyingPerson"))))), ["fs.hoh"],
     "Head of household doesn't apply from these answers: file as single, or married filing separately (or jointly) if married. "
     "Change the filing status, or recheck the answers with the filer.")
asked_if("/qssSpouseDiedInTime", qssS, ["fs.qss"],
         "Qualifying surviving spouse: did your spouse die in {Y-2} or {Y-1}, and you haven't remarried before the end of 2026? "
         "(If your spouse died in 2026, this status doesn't apply: you can usually file jointly instead.)")
asked_if("/qssOtherConditions", qssS, ["fs.qss"],
         "Qualifying surviving spouse: do all of these apply? You have a child or stepchild (not a foster child) you can claim as a dependent "
         "(or could, except that the child had gross income over the limit, filed a joint return, or you could be claimed by someone else); "
         "the child lived in your home all of 2026; you paid over half the cost of keeping up that home; and you could have filed jointly "
         "with your spouse the year they died.")
fact("/stops/qssNotEligible", all_(qssS, any_(all_(complete(D("/qssSpouseDiedInTime")), not_(D("/qssSpouseDiedInTime"))),
                                              all_(complete(D("/qssOtherConditions")), not_(D("/qssOtherConditions"))))), ["fs.qss"],
     "Qualifying surviving spouse doesn't apply from these answers: if your spouse died in 2026, file jointly; otherwise single or head "
     "of household. Change the filing status, or recheck the answers with the filer.")

# ---------- 1099-INT ----------
CURRENT = "interest"
INT = "/interestReports/*"
fact("/interestReports", el("Collection"), desc="One item per Form 1099-INT", kind="Writable")
fact(f"{INT}/payer", el("String"), desc="Payer name", kind="Writable")
for box, rules, desc in [
    ("box1", ["int.box1.taxable"], "1099-INT box 1 interest income"),
    ("box2", ["int.box2.penalty"], "1099-INT box 2 early withdrawal penalty"),
    ("box3", ["int.box3.treasury"], "1099-INT box 3 U.S. savings bond and Treasury interest"),
    ("box4", ["withholding.line25b"], "1099-INT box 4 federal income tax withheld"),
    ("box6", ["foreignTax.no1116"], "1099-INT box 6 foreign tax paid"),
    ("box8", ["int.box8.taxexempt"], "1099-INT box 8 tax-exempt interest"),
    ("box9", ["int.box9.pab"], "1099-INT box 9 specified private activity bond interest (part of box 8)"),
    ("box10", ["int.box10.market_discount"], "1099-INT box 10 market discount"),
    ("box11", ["int.box11.abp"], "1099-INT box 11 bond premium"),
    ("box12", ["int.box12.abp_treasury"], "1099-INT box 12 bond premium on Treasury obligations"),
    ("box13", ["int.box13.abp_exempt"], "1099-INT box 13 bond premium on tax-exempt bond"),
]:
    writable_box(INT, box, rules, desc)
fact(f"{INT}/taxableInterestGross", add(D("../box1"), D("../box3"), D("../box10")),
     ["int.box1.taxable", "int.box3.treasury", "int.box10.market_discount"], "Schedule B line 1 amount for this payer")
fact(f"{INT}/abpAdjustment", add(D("../box11"), D("../box12")), ["int.box11.abp", "int.box12.abp_treasury"],
     "Amount subtracted on Schedule B as ABP Adjustment for this payer")
fact(f"{INT}/premiumExceedsInterest", any_(gt(D("../box11"), D("../box1")), gt(D("../box12"), D("../box3"))),
     ["int.abp.excess"], "Bond premium larger than the interest it offsets")
fact(f"{INT}/netTaxExempt", greater(sub(D("../box8"), D("../box13")), dollar(0)), ["int.box8.taxexempt", "int.box13.abp_exempt"],
     "Tax-exempt interest net of tax-exempt bond premium")

# ---------- 1099-DIV ----------
CURRENT = "dividends"
DIV = "/dividendReports/*"
fact("/dividendReports", el("Collection"), desc="One item per Form 1099-DIV", kind="Writable")
fact(f"{DIV}/payer", el("String"), desc="Payer name", kind="Writable")
for box, rules, desc in [
    ("box1a", ["div.box1a.ordinary"], "1099-DIV box 1a total ordinary dividends"),
    ("box1b", ["div.box1b.inside_1a"], "1099-DIV box 1b qualified dividends (part of 1a)"),
    ("box2a", ["div.box2a.capgain_dist"], "1099-DIV box 2a total capital gain distributions"),
    ("box2b", ["div.box2bcd.inside_2a"], "1099-DIV box 2b unrecaptured sec. 1250 gain (part of 2a)"),
    ("box2c", ["div.box2bcd.inside_2a"], "1099-DIV box 2c section 1202 gain (part of 2a)"),
    ("box2d", ["div.box2bcd.inside_2a"], "1099-DIV box 2d collectibles 28% gain (part of 2a)"),
    ("box2e", ["div.box2ef.foreign_persons"], "1099-DIV box 2e section 897 ordinary dividends (foreign persons only)"),
    ("box2f", ["div.box2ef.foreign_persons"], "1099-DIV box 2f section 897 capital gain (foreign persons only)"),
    ("box3", ["div.box3.return_of_capital"], "1099-DIV box 3 nondividend distributions"),
    ("box4", ["withholding.line25b"], "1099-DIV box 4 federal income tax withheld"),
    ("box5", ["div.box5.sec199a"], "1099-DIV box 5 section 199A dividends (part of 1a)"),
    ("box6", ["div.box6.expenses"], "1099-DIV box 6 investment expenses (part of 1a, not deductible)"),
    ("box7", ["foreignTax.no1116"], "1099-DIV box 7 foreign tax paid"),
    ("box12", ["div.box12.exempt_interest_div"], "1099-DIV box 12 exempt-interest dividends"),
    ("box13", ["div.box13.pab"], "1099-DIV box 13 specified private activity bond interest dividends (part of 12)"),
]:
    writable_box(DIV, box, rules, desc)
fact(f"{DIV}/boxesInconsistent", any_(gt(D("../box1b"), D("../box1a")), gt(D("../box5"), D("../box1a")),
                                       gt(add(D("../box2b"), D("../box2c"), D("../box2d")), D("../box2a")),
                                       gt(D("../box13"), D("../box12"))),
     ["div.box1b.inside_1a", "div.box2bcd.inside_2a", "div.box13.pab"],
     "A 'part of' box is larger than the box it is part of; the form was probably mistyped")
asked_if(f"{DIV}/holdingPeriodMet", gt(D("../box1b"), dollar(0)), ["div.box1b.holding_period"],
         "Did you hold every share that paid these dividends for more than 60 days of the 121-day window (more than 90 of 181 days for preferred stock dividends covering over 366 days)?",
         default=TRUE)
asked_if(f"{DIV}/nonQualifyingPortionOf1b", not_(D("../holdingPeriodMet")), ["div.box1b.holding_period"],
         "How much of box 1b came from shares that failed the holding period?", typ="Dollar", default=dollar(0))
fact(f"{DIV}/qualifiedDividends", greater(sub(D("../box1b"), D("../nonQualifyingPortionOf1b")), dollar(0)),
     ["div.box1b.holding_period"], "Qualified dividends after the holding-period test")
asked_if(f"{DIV}/box3ExceedsBasis", gt(D("../box3"), dollar(0)), ["div.box3.return_of_capital"],
         "Have the nondividend distributions (box 3) from this fund, over all years, exceeded what you paid for the shares?")

# ---------- filer-level questions, Schedule B, foreign tax, flags ----------
CURRENT = "investmentIncome"
fact("/hasForeignAccountOrTrust", el("Boolean"), ["scheduleB.partIII"],
     "At any time in 2026 did you have a financial interest in or signature authority over a foreign financial account, or a foreign trust?", kind="Writable")
fact("/hasOutOfScopeInterestItems", el("Boolean"), ["scheduleB.out_of_scope"],
     "Do any of these apply: interest or dividends you received as a nominee for someone else, interest from a seller-financed mortgage, accrued interest on bonds bought between payment dates, or a Form 1099-OID?", kind="Writable")
asked_if("/claimsSavingsBondEducationExclusion", gt(csum(f"{INT}/box3"), dollar(0)), ["int.box3.ee_exclusion"],
         "Are you excluding any savings bond interest because you paid higher education expenses (Form 8815)?")

fact("/scheduleB/line1Total", csum(f"{INT}/taxableInterestGross"), ["int.box1.taxable", "int.box3.treasury", "int.box10.market_discount"], "Schedule B line 1 total before ABP adjustments")
fact("/scheduleB/abpAdjustment", csum(f"{INT}/abpAdjustment"), ["int.box11.abp", "int.box12.abp_treasury"], "Total ABP Adjustment subtracted on Schedule B line 1")
fact("/form1040/line2b", rnd(sub(D("/scheduleB/line1Total"), D("/scheduleB/abpAdjustment"))), ["int.box1.taxable", "int.box11.abp"], "Form 1040 line 2b taxable interest")
fact("/form1040/line2a", rnd(add(csum(f"{INT}/netTaxExempt"), csum(f"{DIV}/box12"))),
     ["int.box8.taxexempt", "int.box13.abp_exempt", "div.box12.exempt_interest_div"], "Form 1040 line 2a tax-exempt interest (box 9 and box 13 of 1099-DIV are already inside)")
fact("/form1040/line3b", rnd(csum(f"{DIV}/box1a")), ["div.box1a.ordinary"], "Form 1040 line 3b ordinary dividends")
fact("/form1040/line3a", rnd(csum(f"{DIV}/qualifiedDividends")), ["div.box1b.inside_1a", "div.box1b.holding_period"], "Form 1040 line 3a qualified dividends (part of line 3b)")
fact("/schedule1/line18", rnd(csum(f"{INT}/box2")), ["int.box2.penalty"], "Schedule 1 line 18 penalty on early withdrawal of savings")
fact("/form1040/line25b", rnd(add(csum(f"{INT}/box4"), csum(f"{DIV}/box4"), csum("/sales/*/withholding"), csum("/form1099Rs/*/box4"), csum("/ssaReports/*/withholding"), csum("/form1099Necs/*/box4"), csum("/form1099Miscs/*/box4"), csum("/form1099Ks/*/box4"))), ["withholding.line25b", "sale.withholding", "r.withholding", "ssa.withholding", "nec.box4", "misc.box4", "k.box4"],
     "Form 1040 line 25b withholding from 1099-INT, 1099-DIV, 1099-B, 1099-DA and 1099-R")
fact("/form6251/line2g", rnd(add(csum(f"{INT}/box9"), csum(f"{DIV}/box13"))), ["int.box9.pab", "div.box13.pab"], "Form 6251 line 2g private activity bond interest (before any allowable deduction)")
fact("/form8995/qualifiedReitDividends", rnd(csum(f"{DIV}/box5")), ["div.box5.sec199a"], "Section 199A dividends that may go on Form 8995 if held more than 45 days")

B = P["thresholds"]["schedule_b"]["value"]
fact("/scheduleB/required", any_(gt(D("/scheduleB/line1Total"), dollar(B)), gt(csum(f"{DIV}/box1a"), dollar(B)),
                                 gt(D("/scheduleB/abpAdjustment"), dollar(0)), D("/hasForeignAccountOrTrust"),
                                 D("/claimsSavingsBondEducationExclusion"), D("/hasOutOfScopeInterestItems")),
     ["scheduleB.required", "int.box11.abp"], "Schedule B must be attached")
fact("/scheduleB/partIIIRequired", any_(gt(D("/scheduleB/line1Total"), dollar(B)), gt(csum(f"{DIV}/box1a"), dollar(B)), D("/hasForeignAccountOrTrust")),
     ["scheduleB.partIII"], "Schedule B Part III questions must be answered")

fact("/scheduleD/required", any_(gt(el("CollectionSize", D("/sales")), el("Int", "0")), D("/hasCapitalLossCarryover"),
                                 gt(csum(f"{DIV}/box2b"), dollar(0)), gt(csum(f"{DIV}/box2c"), dollar(0)), gt(csum(f"{DIV}/box2d"), dollar(0)),
                                 D("/anyReturnOfCapitalOverBasis"), D("/hasOtherScheduleDItems"), not_(eq(D("/form6781/line7"), dollar(0)))),
     ["div.box2a.capgain_dist", "div.box2bcd.inside_2a", "schedD.lines", "schedD.carryover_in", "schedD.other_items"], "Schedule D is required")
fact("/anyReturnOfCapitalOverBasis", gt(el("Count", D(f"{DIV}/box3ExceedsBasis")), el("Int", "0")), ["div.box3.return_of_capital"], "Any fund paid back more than its cost basis")
fact("/form1040/line7bScheduleDNotRequired", all_(not_(D("/scheduleD/required")), gt(csum(f"{DIV}/box2a"), dollar(0))),
     ["div.box2a.capgain_dist"], "Check 'Schedule D not required' on line 7b")

FT = P["thresholds"]["foreign_tax_no1116"]
fact("/foreignTax/total", add(csum(f"{INT}/box6"), csum(f"{DIV}/box7")), ["foreignTax.no1116"], "Foreign tax from 1099-INT box 6 and 1099-DIV box 7")
fact("/foreignTax/limit", switch((D("/isFilingStatusMFJ"), dollar(FT["value_mfj"])), (TRUE, dollar(FT["value"]))), ["foreignTax.no1116"], "Dollar limit for claiming the credit without Form 1116")
fact("/foreignTax/withinLimit", lte(D("/foreignTax/total"), D("/foreignTax/limit")), ["foreignTax.no1116"], "Foreign tax is within the no-Form-1116 limit")
asked_if("/foreignTax/otherConditionsConfirmed", all_(gt(D("/foreignTax/total"), dollar(0)), D("/foreignTax/withinLimit")), ["foreignTax.no1116"],
         "Confirm all of these: all your foreign income was interest/dividends reported on a 1099 or K-1/K-3; you held the shares or bonds at least 16 days; you aren't filing Form 4563 or excluding Puerto Rico income; and the foreign taxes were legally owed, not refundable, and paid to countries the U.S. recognizes.",
         default=TRUE)

NI = P["thresholds"]["niit"]

# Stops: situations the graph does not encode. Each names its rule so the agent can cite why.
fact("/stops/savingsBondExclusion", D("/claimsSavingsBondEducationExclusion"), ["int.box3.ee_exclusion"], "Form 8815 not encoded")
fact("/stops/bondPremiumExceedsInterest", gt(el("Count", D(f"{INT}/premiumExceedsInterest")), el("Int", "0")), ["int.abp.excess"], "Excess bond premium not encoded")
fact("/stops/scheduleBSpecialItems", D("/hasOutOfScopeInterestItems"), ["scheduleB.out_of_scope"], "Nominee, seller-financed, accrued interest or OID not encoded")
fact("/stops/returnOfCapitalOverBasis", D("/anyReturnOfCapitalOverBasis"), ["div.box3.return_of_capital"], "Return of capital above basis needs Form 8949/Schedule D")
fact("/stops/form1116Needed", all_(gt(D("/foreignTax/total"), dollar(0)), not_(all_(D("/foreignTax/withinLimit"), D("/foreignTax/otherConditionsConfirmed")))),
     ["foreignTax.no1116"], "Form 1116 needed (or deduct on Schedule A); not encoded")
fact("/stops/inconsistentForm", gt(el("Count", D(f"{DIV}/boxesInconsistent")), el("Int", "0")), ["div.box1b.inside_1a", "div.box2bcd.inside_2a"], "A 1099-DIV has a sub-box bigger than its total; recheck what was typed")
STOPS = ["savingsBondExclusion", "bondPremiumExceedsInterest", "scheduleBSpecialItems", "returnOfCapitalOverBasis", "form1116Needed", "inconsistentForm"]

# ---------- 1099-B / 1099-DA sales -> Form 8949 ----------
CURRENT = "sales"
S = "/sales/*"
SALE_FORMS = {"1099b": "Form 1099-B", "1099da": "Form 1099-DA", "noneSecurity": "no form (stock, fund, bond)", "noneDigital": "no form (digital asset)"}
fact("/saleFormOptions", el("EnumOptions", *[txt("String", k) for k in SALE_FORMS]), desc="Which form reported the sale")
fact("/saleTermOptions", el("EnumOptions", txt("String", "short"), txt("String", "long")), desc="Holding period")
SF = lambda k: eq(D("../form"), f'<Enum optionsPath="/saleFormOptions">{k}</Enum>')
fact("/sales", el("Collection"), desc="One item per sale (one row of a 1099-B or 1099-DA, or a sale with no form)", kind="Writable")
fact(f"{S}/description", el("String"), desc="What was sold (1099-B box 1a / 1099-DA box 1b)", kind="Writable")
fact(f"{S}/form", el("Enum", optionsPath="/saleFormOptions"), ["sale.form8949_box"],
     "Which form reported this sale: 1099b, 1099da, noneSecurity (no form; stock, fund or bond) or noneDigital (no form; digital asset)", kind="Writable")
fact(f"{S}/term", el("Enum", optionsPath="/saleTermOptions"), ["sale.holding_period"],
     "short (held 1 year or less) or long (more than 1 year). 1099-B box 2 / 1099-DA box 6; if blank, from the purchase and sale dates", kind="Writable")
for box, rules, desc in [
    ("proceeds", ["sale.gain"], "Proceeds (1099-B box 1d / 1099-DA box 1f)"),
    ("washSale", ["sale.wash_sale", "sale.wash_sale_digital"], "Wash sale loss disallowed (1099-B box 1g / 1099-DA box 1i)"),
    ("washSaleFound", ["sale.wash_found"], "Wash sale loss disallowed that is NOT in box 1g/1i: found across accounts, a spouse's account or an IRA (tax_check_sales figures it)"),
    ("washBasisAdded", ["sale.wash_basis"], "Disallowed wash sale loss from an earlier sale that belongs in these shares' basis and is not in the basis the broker or you entered (tax_check_sales figures it)"),
    ("marketDiscount", ["sale.special_boxes"], "Accrued market discount (1099-B box 1f / 1099-DA box 1h)"),
    ("withholding", ["sale.withholding"], "Federal income tax withheld (box 4 on both forms)"),
]:
    writable_box(S, box, rules, desc)
fact(f"{S}/writableReportedBasis", el("Dollar"), ["sale.missing_basis"],
     "Cost or other basis shown by the broker (1099-B box 1e / 1099-DA box 1g). Leave blank if the box is blank; enter 0 only if it shows 0", kind="Writable")
fact(f"{S}/hasReportedBasis", complete(D("../writableReportedBasis")), ["sale.missing_basis"], "The form shows a basis (zero counts)")
def checkbox(name, rules, desc):
    w = "writable" + name[0].upper() + name[1:]
    fact(f"{S}/{w}", el("Boolean"), rules, desc, kind="Writable")
    fact(f"{S}/{name}", switch((complete(D(f"../{w}")), D(f"../{w}")), (TRUE, FALSE)), rules, desc + " (unchecked if blank)")
checkbox("basisReportedToIrs", ["sale.form8949_box", "sale.line1a8a"], "Box checked: basis reported to the IRS (1099-B box 12 / 1099-DA box 2)")
checkbox("ordinaryBox", ["sale.special_boxes"], "The 'Ordinary' box is checked (1099-B box 2 / 1099-DA box 6)")
checkbox("collectiblesOrQofBox", ["sale.special_boxes"], "Collectibles or QOF box is checked (1099-B box 3 / 1099-DA box 3b), or a collectible sold with no form")
checkbox("lossNotAllowedBox", ["sale.special_boxes"], "'Loss not allowed' box is checked (1099-B box 7 / 1099-DA box 5)")

fact(f"{S}/isDigital", any_(SF("1099da"), SF("noneDigital")), ["sale.form8949_box"], "A digital asset sale (Form 8949 boxes G-L)")
fact(f"{S}/isForm1099b", SF("1099b"), ["sale.employer_stock_basis"], "Reported on a 1099-B")
fact(f"{S}/onForm", any_(SF("1099b"), SF("1099da")), ["sale.form8949_box"], "Reported on a 1099-B or 1099-DA")
fact(f"{S}/isShort", eq(D("../term"), '<Enum optionsPath="/saleTermOptions">short</Enum>'), ["sale.holding_period"], "Short-term sale")
asked_if(f"{S}/isEmployerStock", all_(D("/anyEmployerStockSales"), SF("1099b")), ["sale.employer_stock_basis"],
         "Were these shares from an employer stock plan (RSU, stock option, or ESPP)?")
asked_if(f"{S}/correctBasis", D("../isEmployerStock"), ["sale.employer_stock_basis"],
         "Your correct basis: what you paid plus the income already counted on your W-2 for these shares (from the broker's supplemental statement or your plan records)", typ="Dollar", default=dollar(0))
asked_if(f"{S}/ownBasis", all_(not_(D("../hasReportedBasis")), not_(D("../isEmployerStock"))), ["sale.missing_basis"],
         "The form shows no basis. What did you pay, including fees (from your own records)?", typ="Dollar", default=dollar(0))
fact(f"{S}/basisToIrsShown", all_(D("../hasReportedBasis"), D("../basisReportedToIrs")), ["sale.wash_basis"], "Basis shown and reported to the IRS (box A, D, G or J): corrections go in column (g)")
fact(f"{S}/basisForColumnE", switch((D("../basisToIrsShown"), D("../writableReportedBasis")), (D("../hasReportedBasis"), add(D("../writableReportedBasis"), D("../washBasisAdded"))),
                                    (D("../isEmployerStock"), add(D("../correctBasis"), D("../washBasisAdded"))), (TRUE, add(D("../ownBasis"), D("../washBasisAdded")))),
     ["sale.missing_basis", "sale.employer_stock_basis", "sale.wash_basis"],
     "Form 8949 column (e): the broker's basis if shown (even if wrong), otherwise yours; a carried-in wash sale loss is added here when the basis was not reported to the IRS")
fact(f"{S}/washBasisCorrection", switch((D("../basisToIrsShown"), sub(dollar(0), D("../washBasisAdded"))), (TRUE, dollar(0))), ["sale.wash_basis"],
     "Code B adjustment in column (g) for a carried-in wash sale loss the broker left out of a basis it reported to the IRS (negative)")
fact(f"{S}/basisCorrection", switch((all_(D("../isEmployerStock"), D("../hasReportedBasis")), sub(D("../writableReportedBasis"), D("../correctBasis"))), (TRUE, dollar(0))),
     ["sale.employer_stock_basis"], "Code B adjustment in column (g): reported basis minus correct basis (negative when the broker left out W-2 income)")
fact(f"{S}/washSaleDisallowed", add(D("../washSale"), D("../washSaleFound")), ["sale.wash_sale", "sale.wash_sale_digital", "sale.wash_found"], "Code W adjustment in column (g)")
fact(f"{S}/adjustment", add(D("../washSaleDisallowed"), D("../basisCorrection"), D("../washBasisCorrection")), ["sale.wash_sale", "sale.employer_stock_basis", "sale.wash_basis"], "Form 8949 column (g)")
fact(f"{S}/gainOrLoss", add(sub(D("../proceeds"), D("../basisForColumnE")), D("../adjustment")), ["sale.gain"], "Form 8949 column (h)")
fact(f"{S}/needsSpecialHandling", any_(D("../ordinaryBox"), D("../collectiblesOrQofBox"), D("../lossNotAllowedBox"), gt(D("../marketDiscount"), dollar(0))),
     ["sale.special_boxes"], "Ordinary, collectibles, QOF, loss-not-allowed or market discount: not encoded")
fact(f"{S}/directToScheduleD", all_(D("../onForm"), D("../basisReportedToIrs"), D("../hasReportedBasis"), eq(D("../adjustment"), dollar(0)), not_(D("../needsSpecialHandling"))),
     ["sale.line1a8a"], "Can skip Form 8949 and go straight to Schedule D line 1a or 8a")
fact(f"{S}/reportedType", switch((all_(D("../onForm"), D("../basisReportedToIrs")), txt("String", "basisReported")),
                                 (D("../onForm"), txt("String", "basisNotReported")), (TRUE, txt("String", "noForm"))),
     ["sale.form8949_box"], "Which of the three box groups applies")
def box_letter(short, rep, digital):
    sec = {("s", "basisReported"): "A", ("s", "basisNotReported"): "B", ("s", "noForm"): "C",
           ("l", "basisReported"): "D", ("l", "basisNotReported"): "E", ("l", "noForm"): "F"}[(short, rep)]
    return chr(ord(sec) + 6) if digital else sec
cases = []
for digital in (False, True):
    for short in ("s", "l"):
        for rep in ("basisReported", "basisNotReported", "noForm"):
            cond = all_(D("../isDigital") if digital else not_(D("../isDigital")), D("../isShort") if short == "s" else not_(D("../isShort")),
                        eq(D("../reportedType"), txt("String", rep)))
            cases.append((cond, txt("String", box_letter(short, rep, digital))))
fact(f"{S}/form8949Box", switch(*cases), ["sale.form8949_box"], "Form 8949 check box A-L (only used when the sale is not sent straight to line 1a/8a)")

# Schedule D line membership, one fact per line so the line totals are plain sums.
SD_LINES = {"1a": (True, None), "1b": (True, "AG"), "2": (True, "BH"), "3": (True, "CI"),
            "8a": (False, None), "8b": (False, "DJ"), "9": (False, "EK"), "10": (False, "FL")}
for line, (short, boxes) in SD_LINES.items():
    term = D("../isShort") if short else not_(D("../isShort"))
    if boxes is None:
        cond = all_(term, D("../directToScheduleD"))
    else:
        cond = all_(not_(D("../directToScheduleD")), any_(*[eq(D("../form8949Box"), txt("String", b)) for b in boxes]))
    tag = line.replace("a", "A").replace("b", "B")
    fact(f"{S}/onLine{tag}", cond, ["sale.line1a8a", "sale.form8949_box"], f"This sale is totaled on Schedule D line {line}")
    for col, src in (("D", "proceeds"), ("E", "basisForColumnE"), ("G", "adjustment"), ("H", "gainOrLoss")):
        fact(f"{S}/line{tag}Col{col}", switch((D(f"../onLine{tag}"), D(f"../{src}")), (TRUE, dollar(0))), ["schedD.lines"], f"Column ({col.lower()}) amount counted on line {line}")
        fact(f"/scheduleD/line{line}{col.lower()}", rnd(csum(f"{S}/line{tag}Col{col}")), ["schedD.lines"], f"Schedule D line {line}, column ({col.lower()})")

# ---------- Schedule D ----------
CURRENT = "scheduleD"
anyOf = lambda f: gt(el("Count", D(f"{S}/{f}")), el("Int", "0"))
asked_if("/anyEmployerStockSales", anyOf("isForm1099b"), ["sale.employer_stock_basis"],
         "Did you sell any shares you got through an employer stock plan (RSUs, stock options, or ESPP)?")
asked_if("/hasUnreportedWashSale", gt(el("CollectionSize", D("/sales")), el("Int", "0")), ["sale.unreported_wash_sale"],
         "Did you sell any stock or securities at a loss and buy the same or substantially identical ones within 30 days before or after (in another account, your spouse's account or an IRA) where the broker did not report a wash sale, and the amount is not already entered as washSaleFound / washBasisAdded? (tax_check_sales finds these from your trade list. Ordinary crypto doesn't count.)")
fact("/hasOtherScheduleDItems", el("Boolean"), ["schedD.other_items"],
     "Do you have capital gains or losses from a K-1 (partnership, S corp, estate, trust), Form 4797, 2439, 6252, 4684 or 8824, or are you excluding section 1202 small business stock gain? (Form 6781 section 1256 amounts are entered separately, as section1256NetGain.)", kind="Writable")
fact("/hasCapitalLossCarryover", el("Boolean"), ["schedD.carryover_in"],
     "Did your 2025 Schedule D line 21 show a loss smaller than line 16 (or was 2025 taxable income below zero), so a loss carries into 2026?", kind="Writable")
for k, q in [("Line15", "Your 2025 Form 1040 line 15 (taxable income). If it would have been below zero, enter the negative number"),
             ("SchedDLine21", "Your 2025 Schedule D line 21 (a loss, as a negative number)"),
             ("SchedDLine7", "Your 2025 Schedule D line 7 (negative if a loss)"),
             ("SchedDLine15", "Your 2025 Schedule D line 15 (negative if a loss)")]:
    asked_if(f"/prior2025{k}", D("/hasCapitalLossCarryover"), ["schedD.carryover_in"], q, typ="Dollar", default=dollar(0))
C = "/carryover/line"
RC = ["schedD.carryover_in"]
zero = dollar(0)
fact(C+"1", D("/prior2025Line15"), RC, "Capital Loss Carryover Worksheet line 1")
fact(C+"2", sub(zero, D("/prior2025SchedDLine21")), RC, "Line 2: 2025 Schedule D line 21 loss as a positive amount")
fact(C+"3", greater(add(D(C+"1"), D(C+"2")), zero), RC, "Line 3")
fact(C+"4", lesser(D(C+"2"), D(C+"3")), RC, "Line 4")
fact(C+"5", switch((lt(D("/prior2025SchedDLine7"), zero), sub(zero, D("/prior2025SchedDLine7"))), (TRUE, zero)), RC, "Line 5")
fact(C+"6", greater(D("/prior2025SchedDLine15"), zero), RC, "Line 6")
fact(C+"7", add(D(C+"4"), D(C+"6")), RC, "Line 7")
fact(C+"8", greater(sub(D(C+"5"), D(C+"7")), zero), RC, "Line 8: short-term carryover to Schedule D line 6")
fact(C+"9", switch((lt(D("/prior2025SchedDLine15"), zero), sub(zero, D("/prior2025SchedDLine15"))), (TRUE, zero)), RC, "Line 9")
fact(C+"10", greater(D("/prior2025SchedDLine7"), zero), RC, "Line 10")
fact(C+"11", greater(sub(D(C+"4"), D(C+"5")), zero), RC, "Line 11")
fact(C+"12", add(D(C+"10"), D(C+"11")), RC, "Line 12")
fact(C+"13", greater(sub(D(C+"9"), D(C+"12")), zero), RC, "Line 13: long-term carryover to Schedule D line 14")
fact("/scheduleD/line6", rnd(D(C+"8")), RC, "Schedule D line 6 short-term carryover (shown in parentheses; subtracted)")
fact("/scheduleD/line14", rnd(D(C+"13")), RC, "Schedule D line 14 long-term carryover (shown in parentheses; subtracted)")
fact("/scheduleD/line13", rnd(csum(f"{DIV}/box2a")), ["div.box2a.capgain_dist", "schedD.lines"], "Schedule D line 13 capital gain distributions")
RS = ["schedD.lines"]
fact("/scheduleD/line4", rnd(D("/form6781/line8")), ["s1256.sixty_forty"], "Schedule D line 4: short-term part from Form 6781 line 8 (other line 4 sources are a stop)")
fact("/scheduleD/line11", rnd(D("/form6781/line9")), ["s1256.sixty_forty"], "Schedule D line 11: long-term part from Form 6781 line 9 (other line 11 sources are a stop)")
fact("/scheduleD/line7", sub(add(*[D(f"/scheduleD/line{l}h") for l in ("1a", "1b", "2", "3")], D("/scheduleD/line4")), D("/scheduleD/line6")), RS + ["s1256.sixty_forty"], "Schedule D line 7 net short-term gain or (loss)")
fact("/scheduleD/line15", sub(add(*[D(f"/scheduleD/line{l}h") for l in ("8a", "8b", "9", "10")], D("/scheduleD/line11"), D("/scheduleD/line13")), D("/scheduleD/line14")), RS + ["s1256.sixty_forty"], "Schedule D line 15 net long-term gain or (loss)")
fact("/scheduleD/line16", add(D("/scheduleD/line7"), D("/scheduleD/line15")), RS, "Schedule D line 16")
fact("/scheduleD/bothGains", all_(gt(D("/scheduleD/line15"), zero), gt(D("/scheduleD/line16"), zero)), ["schedD.tax_worksheet"], "Schedule D line 17: lines 15 and 16 are both gains")
fact("/scheduleD/line18Nonzero", gt(csum(f"{DIV}/box2d"), zero), ["schedD.tax_worksheet", "div.box2bcd.inside_2a"], "28% rate gain exists (1099-DIV box 2d; collectible sales are stopped separately)")
fact("/scheduleD/line19Nonzero", gt(csum(f"{DIV}/box2b"), zero), ["schedD.tax_worksheet", "div.box2bcd.inside_2a"], "Unrecaptured section 1250 gain exists (1099-DIV box 2b)")
fact("/scheduleD/needsTaxWorksheet", all_(D("/scheduleD/bothGains"), any_(D("/scheduleD/line18Nonzero"), D("/scheduleD/line19Nonzero"))),
     ["schedD.tax_worksheet"], "Schedule D line 20 is No: the Schedule D Tax Worksheet is required")
LL = P["thresholds"]["capital_loss_limit"]
fact("/scheduleD/lossLimit", switch((D("/isFilingStatusMFS"), dollar(LL["value_mfs"])), (TRUE, dollar(LL["value"]))), ["schedD.loss_limit"], "Most capital loss deductible this year")
fact("/scheduleD/line21", switch((lt(D("/scheduleD/line16"), zero), sub(zero, lesser(sub(zero, D("/scheduleD/line16")), D("/scheduleD/lossLimit")))), (TRUE, zero)),
     ["schedD.loss_limit"], "Schedule D line 21 deductible loss (negative)")
fact("/scheduleD/lossCarriedTo2027", switch((lt(D("/scheduleD/line16"), D("/scheduleD/line21")), sub(D("/scheduleD/line21"), D("/scheduleD/line16"))), (TRUE, zero)),
     ["schedD.loss_limit"], "Rough size of the loss left over for 2027 (the exact split comes from next year's worksheet, which also depends on taxable income)")
fact("/form1040/line7a", switch((not_(D("/scheduleD/required")), rnd(csum(f"{DIV}/box2a"))),
                                (gt(D("/scheduleD/line16"), zero), D("/scheduleD/line16")),
                                (TRUE, D("/scheduleD/line21"))),
     ["div.box2a.capgain_dist", "schedD.to_line7a", "schedD.loss_limit"], "Form 1040 line 7a capital gain or (loss)")
fact("/form1040/digitalAssetQuestionYes", gt(el("Count", D(f"{S}/isDigital")), el("Int", "0")), ["sale.digital_asset_question"],
     "Answer Yes to the digital asset question on Form 1040 page 1 (also Yes for other digital asset activity this graph doesn't see)")

fact("/stops/specialSale", gt(el("Count", D(f"{S}/needsSpecialHandling")), el("Int", "0")), ["sale.special_boxes"], "A sale with Ordinary, collectibles, QOF, loss-not-allowed or market discount; not encoded")
fact("/stops/unreportedWashSale", D("/hasUnreportedWashSale"), ["sale.unreported_wash_sale"], "Wash sale the broker didn't report; not encoded")
fact("/stops/otherScheduleDItems", D("/hasOtherScheduleDItems"), ["schedD.other_items"], "K-1, 4797, 2439, 6252, 4684, 8824 or section 1202 exclusion; not encoded")
fact("/stops/section1202Gain", gt(csum(f"{DIV}/box2c"), zero), ["schedD.other_items", "div.box2bcd.inside_2a"], "1099-DIV box 2c section 1202 gain; exclusion rules not encoded")
fact("/stops/scheduleDTaxWorksheet", D("/scheduleD/needsTaxWorksheet"), ["schedD.tax_worksheet"], "Schedule D Tax Worksheet needed; not encoded")
STOPS += ["specialSale", "unreportedWashSale", "otherScheduleDItems", "section1202Gain", "scheduleDTaxWorksheet"]
# ---------- wages: Form W-2, line 1a-1z, payroll-tax credits, AGI ----------
CURRENT = "wages"
WG = P["wages"]
X = "/w2s/*"
fact("/w2s", el("Collection"), desc="One item per Form W-2", kind="Writable")
fact(f"{X}/employer", el("String"), desc="Employer name (box c)", kind="Writable")
asked_if(f"{X}/isSpouse", D("/isFilingStatusMFJ"), ["w2.whose"], "Is this your spouse's W-2? (asked on joint returns)")
for box, rules, desc in [
    ("box1", ["w2.box1.wages"], "W-2 box 1 wages, tips, other compensation"),
    ("box2", ["w2.box2.withholding"], "W-2 box 2 federal income tax withheld"),
    ("box3", ["w2.excess_social_security"], "W-2 box 3 social security wages"),
    ("box4", ["w2.excess_social_security"], "W-2 box 4 social security tax withheld"),
    ("box5", ["w2.additional_medicare"], "W-2 box 5 Medicare wages and tips"),
    ("box6", ["w2.additional_medicare"], "W-2 box 6 Medicare tax withheld"),
    ("box7", ["w2.excess_social_security"], "W-2 box 7 social security tips"),
    ("box8", ["w2.allocated_tips"], "W-2 box 8 allocated tips"),
    ("box10", ["w2.dependent_care"], "W-2 box 10 dependent care benefits"),
    ("box11", ["w2.nonqualified_distribution"], "W-2 box 11 nonqualified plans"),
    ("stateLocalTax", ["w2.state_tax"], "W-2 boxes 17 and 19 state and local income tax withheld, all states added"),
]:
    writable_box(X, box, rules, desc)
BOX12 = {"A": "w2.uncollected_tax", "B": "w2.uncollected_tax", "M": "w2.uncollected_tax", "N": "w2.uncollected_tax",
         "D": "w2.excess_deferrals", "E": "w2.excess_deferrals", "F": "w2.excess_deferrals", "S": "w2.excess_deferrals",
         "AA": "w2.excess_deferrals", "BB": "w2.excess_deferrals", "H": "w2.special_codes", "K": "w2.special_codes",
         "R": "w2.special_codes", "Z": "w2.special_codes", "T": "w2.adoption", "II": "w2.medicaid_waiver", "TA": "w2.trump_account",
         "V": "w2.stock_option_income", "W": "w2.hsa", "TP": "w2.tips_overtime", "TT": "w2.tips_overtime"}
for code, rule in BOX12.items():
    writable_box(X, f"box12{code}", [rule], f"W-2 box 12 code {code}")
for flag, desc in [("statutoryEmployee", "Box 13 Statutory employee is checked")]:
    fact(f"{X}/writable{flag[0].upper()+flag[1:]}", el("Boolean"), ["w2.statutory_employee"], desc, kind="Writable")
    fact(f"{X}/{flag}", switch((complete(D(f"../writable{flag[0].upper()+flag[1:]}")), D(f"../writable{flag[0].upper()+flag[1:]}")), (TRUE, FALSE)),
         ["w2.statutory_employee"], desc + " (unchecked if blank)")
asked_if(f"{X}/nonqualifiedPensionInBox1", gt(D("../box11"), zero), ["w2.nonqualified_distribution"],
         "Box 11 has an amount. Is any of box 1 a pension or other payout to you from a nonqualified plan or a nongovernmental 457 plan (for example, deferred pay received after you left)?")
# per-person pieces (you vs. spouse)
SS = WG["ss_max_tax"]["value"]
fact(f"{X}/ssCreditable", lesser(D("../box4"), dollar(SS)), ["w2.excess_social_security"], "Box 4, counting at most $11,439 from one employer")
fact(f"{X}/ssOverWithheld", any_(gt(D("../box4"), dollar(SS)), gt(D("../box4"), add(mul(add(D("../box3"), D("../box7")), rational("0.062")), dollar(1)))),
     ["w2.excess_social_security"], "This employer withheld more social security tax than allowed")
fact(f"{X}/deferrals", add(*[D(f"../box12{c}") for c in ("D", "E", "F", "S", "AA", "BB")]), ["w2.excess_deferrals"], "Box 12 codes D, E, F, S, AA, BB")
for who, cond in (("You", not_(D("../isSpouse"))), ("Spouse", D("../isSpouse"))):
    fact(f"{X}/ssCreditable{who}", switch((cond, D("../ssCreditable")), (TRUE, dollar(0))), ["w2.excess_social_security"], f"Creditable box 4 if this W-2 is {who.lower()}r{'s' if who=='You' else ''}")
    fact(f"{X}/deferrals{who}", switch((cond, D("../deferrals")), (TRUE, dollar(0))), ["w2.excess_deferrals"], f"Deferrals if this W-2 is {who.lower()}")
    fact(f"/excessSocialSecurity{who}", greater(sub(csum(f"{X}/ssCreditable{who}"), dollar(SS)), dollar(0)), ["w2.excess_social_security"],
         f"Social security tax withheld above $11,439 ({who.lower()})")
EDL = WG["elective_deferral_limit"]["value"]
fact("/deferralsOverLimit", any_(gt(csum(f"{X}/deferralsYou"), dollar(EDL)), gt(csum(f"{X}/deferralsSpouse"), dollar(EDL))), ["w2.excess_deferrals"],
     "Box 12 deferrals over $24,500 for one person")
asked_if("/deferralsOverLimitAreCatchUp", D("/deferralsOverLimit"), ["w2.excess_deferrals"],
         "Box 12 deferrals are over $24,500 for one person. Is every dollar over $24,500 a catch-up contribution (age 50 or older) that the plan allowed?", default=TRUE)

fact("/form1040/line1a", rnd(csum(f"{X}/box1")), ["w2.box1.wages"], "Form 1040 line 1a: total of W-2 box 1")
fact("/form1040/line25a", rnd(csum(f"{X}/box2")), ["w2.box2.withholding"], "Form 1040 line 25a: total of W-2 box 2")
fact("/schedule3/line11", rnd(add(D("/excessSocialSecurityYou"), D("/excessSocialSecuritySpouse"))), ["w2.excess_social_security"],
     "Schedule 3 line 11: excess social security tax withheld")
AM = WG["additional_medicare"]
F8959 = "/form8959/line"
fact(F8959 + "1", csum(f"{X}/box5"), ["w2.additional_medicare"], "Form 8959 line 1 (= line 4; unreported tips and Form 8919 wages are stops)")
fact(F8959 + "5", switch((D("/isFilingStatusMFJ"), dollar(AM["mfj"])), (D("/isFilingStatusMFS"), dollar(AM["mfs"])), (TRUE, dollar(AM["other"]))),
     ["w2.additional_medicare"], "Form 8959 line 5 threshold")
fact(F8959 + "6", greater(sub(D(F8959 + "1"), D(F8959 + "5")), dollar(0)), ["w2.additional_medicare"], "Form 8959 line 6")
fact(F8959 + "7", rnd(mul(D(F8959 + "6"), rational(AM["rate"]))), ["w2.additional_medicare"], "Form 8959 line 7: 0.9% Additional Medicare Tax on wages")
fact(F8959 + "19", csum(f"{X}/box6"), ["w2.additional_medicare"], "Form 8959 line 19: Medicare tax withheld")
fact(F8959 + "21", mul(D(F8959 + "1"), rational(AM["regular_rate"])), ["w2.additional_medicare"], "Form 8959 line 21: regular 1.45% Medicare withholding")
fact(F8959 + "24", rnd(greater(sub(D(F8959 + "19"), D(F8959 + "21")), dollar(0))), ["w2.additional_medicare"], "Form 8959 lines 22 and 24: Additional Medicare Tax withheld")
fact("/schedule2/line17b", dollar(0) if Y25 else D(F8959 + "7"), ["w2.additional_medicare"],
     "No line 17b in 2026: the wage part is in Schedule 2 line 11 (0)" if Y25 else "Schedule 2 line 17b: Additional Medicare Tax")
fact("/form1040/line25c", D(F8959 + "24"), ["w2.additional_medicare"], "Form 1040 line 25c: Additional Medicare Tax withheld (other line 25c items not encoded)")

fact("/w2Count", el("CollectionSize", D("/w2s")), [], "Number of W-2s")
fact("/writableAdjustedGrossIncome", el("Dollar"), ["agi.other_income"],
     "Form 1040 line 11a adjusted gross income, typed by the filer. Needed only if you have income or adjustments this tool doesn't add up", kind="Writable")
asked_if("/hasOtherIncomeOrAdjustments", TRUE, ["agi.other_income"],
         "Besides the W-2s, 1099-R, SSA-1099/RRB-1099, 1099-INT, 1099-DIV, 1099-B/1099-DA, 1099-NEC, 1099-MISC, 1099-K and 1099-SA forms, HSAs and Schedule C businesses entered here, do you have any other income or adjustments? "
         "For example: tips not on a W-2, household wages without a W-2, unemployment, rental income not entered under rentals, "
         "K-1s, alimony, an IRA deduction, self-employed health insurance, or SEP/SIMPLE/solo 401(k) contributions. "
         "Gambling winnings, Form 6781 amounts and student loan interest are entered separately and don't count here")
fact("/form1040/line1z", add(D("/form1040/line1a"), D("/form1040/line1e")), ["agi.lines", "care.benefits"], "Form 1040 line 1z: lines 1a and 1e (lines 1b-1d and 1f-1h are covered by the other-income question)")
fact("/form1040/line9", add(D("/form1040/line1z"), D("/form1040/line2b"), D("/form1040/line3b"), D("/form1040/line4b"), D("/form1040/line5b"),
                            D("/form1040/line6b"), D("/form1040/line7a"), D("/form1040/line8")), ["agi.lines", "ssa.worksheet"],
     "Form 1040 line 9 total income (line 8 is zero when there is no other income)")
fact("/form1040/line10", add(D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18"), D("/schedule1/line21")), ["agi.lines", "int.box2.penalty", "se.half", "hsa.deduction", "sli.line21"], "Form 1040 line 10 adjustments (HSA deduction, half of SE tax, the early withdrawal penalty and student loan interest)")
fact("/form1040/line11a", sub(D("/form1040/line9"), D("/form1040/line10")), ["agi.lines"], "Form 1040 line 11a adjusted gross income, as added up here")
fact("/adjustedGrossIncome", switch((not_(D("/hasOtherIncomeOrAdjustments")), D("/form1040/line11a")), (TRUE, D("/writableAdjustedGrossIncome"))),
     ["agi.lines", "agi.other_income"], "AGI used for deductions: added up here, or typed when there is other income")
fact("/flags/agiTyped", D("/hasOtherIncomeOrAdjustments"), ["agi.other_income"], "AGI was typed, not added up; this tool checked only the parts it knows")
fact("/flags/agiMismatch", all_(not_(D("/hasOtherIncomeOrAdjustments")), complete(D("/writableAdjustedGrossIncome")),
                                not_(eq(D("/writableAdjustedGrossIncome"), D("/form1040/line11a")))), ["agi.lines"],
     "The AGI you typed differs from what your forms add up to")
fact("/flags/employerOverWithheldSocialSecurity", gt(el("Count", D(f"{X}/ssOverWithheld")), el("Int", "0")), ["w2.excess_social_security"],
     "An employer withheld too much social security tax: ask that employer for the refund (or file Form 843); it is not a credit on your return")
fact("/flags/form8889", gt(csum(f"{X}/box12W"), zero), ["w2.hsa"], "Box 12 code W: file Form 8889 for your HSA")
fact("/flags/stockOptionIncome", gt(csum(f"{X}/box12V"), zero), ["w2.stock_option_income", "sale.employer_stock_basis"],
     "Box 12 code V: option income is already in box 1; add it to the basis of those shares when sold")
fact("/flags/additionalMedicareRefund", all_(gt(D(F8959 + "24"), dollar(0)), eq(D(F8959 + "7"), dollar(0))), ["w2.additional_medicare"],
     "Additional Medicare Tax was withheld but isn't owed; line 25c gets it back")

fact("/stops/statutoryEmployee", gt(el("Count", D(f"{X}/statutoryEmployee")), el("Int", "0")), ["w2.statutory_employee"], "Statutory employee W-2: Schedule C not encoded")
fact("/stops/w2OtherEarnedIncome", any_(gt(csum(f"{X}/box8"), zero), gt(csum(f"{X}/box12T"), zero),
                                        gt(csum(f"{X}/box12II"), zero), *([gt(csum(f"{X}/box12TA"), dollar(WG["trump_account_employer_limit"]["value"]))] if "trump_account_employer_limit" in WG else []),
                                        gt(el("Count", D(f"{X}/nonqualifiedPensionInBox1")), el("Int", "0"))),
     ["w2.allocated_tips", "w2.adoption", "w2.medicaid_waiver"] + ([] if Y25 else ["w2.trump_account"]) + ["w2.nonqualified_distribution"],
     "W-2 has allocated tips, adoption benefits, Medicaid waiver payments, " + ("" if Y25 else "Trump account contributions over $2,500, ") + "or a nonqualified pension in box 1 (lines 1c-1h, Schedule 1 line 8t): not encoded")
fact("/stops/w2SpecialCodes", any_(*[gt(csum(f"{X}/box12{c}"), zero) for c in ("A", "B", "M", "N", "H", "K", "R", "Z")]),
     ["w2.uncollected_tax", "w2.special_codes"], "W-2 box 12 code A, B, M, N, H, K, R or Z: not encoded")
fact("/stops/excessDeferrals", not_(D("/deferralsOverLimitAreCatchUp")), ["w2.excess_deferrals"], "Deferrals over the $24,500 limit that aren't catch-up: line 1h not encoded")
STOPS += ["statutoryEmployee", "w2OtherEarnedIncome", "w2SpecialCodes", "excessDeferrals"]

# ---------- retirement: Form 1099-R, lines 4a-5b, Schedule 2 line 5 ----------
CURRENT = "retirement"
RR = "/form1099Rs/*"
fact("/form1099Rs", el("Collection"), desc="One item per Form 1099-R", kind="Writable")
fact(f"{RR}/payer", el("String"), desc="Payer name", kind="Writable")
for box, rules, desc in [
    ("box1", ["r.ira_taxable", "r.pension_taxable"], "1099-R box 1 gross distribution"),
    ("box2a", ["r.pension_taxable"], "1099-R box 2a taxable amount"),
    ("box3", ["r.special_codes"], "1099-R box 3 capital gain (included in box 2a)"),
    ("box4", ["r.withholding"], "1099-R box 4 federal income tax withheld"),
    ("box5", ["r.pension_taxable"], "1099-R box 5 employee contributions or insurance premiums"),
    ("stateLocalTax", ["w2.state_tax"], "1099-R boxes 14 and 17 state and local tax withheld"),
]:
    writable_box(RR, box, rules, desc)
def flag_in(base, name, rules, desc):
    w = f"writable{name[0].upper()+name[1:]}"
    fact(f"{base}/{w}", el("Boolean"), rules, desc, kind="Writable")
    fact(f"{base}/{name}", switch((complete(D(f"../{w}")), D(f"../{w}")), (TRUE, FALSE)), rules, desc + " (no if blank)")
flag_in(RR, "box2bNotDetermined", ["r.pension_taxable"], "Box 2b first box checked: taxable amount not determined")
flag_in(RR, "box7bIra", ["r.ira_or_pension"], "IRA/SEP/SIMPLE box (next to box 7) checked" if Y25 else "Box 7b IRA/SEP/SIMPLE checked")
flag_in(RR, "box7cTrump", ["r.special_codes"], "Trump account box: not on the 2026 Form 1099-R (Trump accounts start in 2027)" if Y25 else "Box 7c Trump account checked")
R_CODES = {"1": "r.early_distribution", "2": "r.early_distribution", "3": "r.ira_or_pension", "4": "r.ira_or_pension", "7": "r.ira_or_pension",
           "B": "r.pension_taxable", "G": "r.rollover", "H": "r.rollover", "J": "r.roth_ira", "Q": "r.roth_ira", "T": "r.roth_ira",
           "S": "r.early_distribution", "Y": "r.qcd", "Other": "r.special_codes"}
for c, rule in R_CODES.items():
    flag_in(RR, f"code{c}", [rule], f"Box 7a shows code {c}" if c != "Other" else "Box 7a shows a code other than 1, 2, 3, 4, 7, B, G, H, J, Q, S, T or Y")
C = lambda c: D(f"../code{c}")
fact(f"{RR}/isRoth", any_(C("J"), C("Q"), C("T")), ["r.ira_or_pension", "r.roth_ira"], "Roth IRA payout (code J, Q or T)")
fact(f"{RR}/isIra", any_(D("../box7bIra"), D("../isRoth")), ["r.ira_or_pension"], "Goes on lines 4a/4b (IRA)")
fact(f"{RR}/isTraditionalIra", all_(D("../box7bIra"), not_(D("../isRoth"))), ["r.ira_taxable"], "Traditional, SEP or SIMPLE IRA")
asked_if(f"{RR}/rolledOver", not_(any_(C("G"), C("H"), C("Q"), C("Other"))), ["r.rollover"],
         "How much of this payout did you deposit into another IRA or retirement plan within 60 days (a rollover)? Enter 0 if none. A deposit into a Roth IRA from a non-Roth account is a conversion, not a rollover",
         typ="Dollar", default=dollar(0))
asked_if(f"{RR}/qcd", all_(D("../isTraditionalIra"), any_(C("7"), C("Y"))), ["r.qcd"],
         "How much of this IRA payout went directly from the IRA to a charity while you were 70½ or older (a qualified charitable distribution)? Enter 0 if none",
         typ="Dollar", default=dollar(0))
asked_if(f"{RR}/rothFiveYearsMet", C("T"), ["r.roth_ira"], "Did you first contribute to (or convert to) any Roth IRA for 2021 or earlier?")
asked_if(f"{RR}/earlyExceptionClaimed", any_(C("1"), C("J"), C("S")), ["r.early_distribution", "f5329.exceptions"],
         "Code 1, J or S means an early payout (before age 59½). Do you qualify for an exception to the 10% additional tax (for example: unreimbursed medical costs over 7.5% of AGI, college costs, first home up to $10,000, birth or adoption, disability, leaving the employer in or after the year you turned 55, or IRS levy)?")
fact(f"{RR}/taxableBase", switch((D("../isTraditionalIra"), D("../box1")), (TRUE, D("../box2a"))), ["r.ira_taxable", "r.pension_taxable"],
     "Taxable before exceptions: box 1 for a traditional IRA, box 2a otherwise")
fact(f"{RR}/taxable", switch((D("../use8606"), dollar(0)), (D("../rothPart3"), dollar(0)), (C("Q"), dollar(0)), (C("H"), dollar(0)), (all_(C("T"), D("../rothFiveYearsMet")), dollar(0)),
                             (TRUE, greater(sub(D("../taxableBase"), D("../rolledOver"), D("../qcd")), dollar(0)))),
     ["r.ira_taxable", "r.pension_taxable", "r.rollover", "r.qcd", "r.roth_ira"], "Taxable part of this payout (line 4b or 5b share)")
fact(f"{RR}/hasException", any_(D("../use8606"), lt(D("../taxable"), D("../box1"))), ["r.ira_taxable"], "Partly or wholly not taxable, so box 1 also goes on line 4a or 5a")
for who, cond in (("Ira", D("../isIra")), ("Pension", not_(D("../isIra")))):
    fact(f"{RR}/taxable{who}", switch((cond, D("../taxable")), (TRUE, dollar(0))), ["r.ira_or_pension"], f"Taxable part if {who.lower()}")
    fact(f"{RR}/gross{who}IfException", switch((all_(cond, D("../hasException")), D("../box1")), (TRUE, dollar(0))), ["r.ira_taxable"], f"Box 1 for line {'4a' if who=='Ira' else '5a'}")
fact(f"{RR}/earlyTaxable", switch((all_(C("1"), not_(D("../earlyExceptionClaimed"))), D("../taxable")), (TRUE, dollar(0))), ["r.early_distribution"],
     "Taxable part subject to the 10% additional tax")
fact("/form1040/line4a", rnd(csum(f"{RR}/grossIraIfException")), ["r.ira_taxable"], "Form 1040 line 4a IRA distributions (only when part isn't taxable)")
fact("/form1040/line4b", rnd(add(csum(f"{RR}/taxableIra"), D("/form8606You/line15c"), D("/form8606You/line18"), D("/form8606Spouse/line15c"), D("/form8606Spouse/line18"),
                                    D("/form8606You/line25c"), D("/form8606Spouse/line25c"))),
     ["r.ira_taxable", "r.ira_or_pension", "f8606.line4", "f8606.taxable", "f8606.roth_part3"], "Form 1040 line 4b taxable IRA distributions (traditional IRAs with basis or a conversion, and nonqualified Roth payouts: from Form 8606)")
fact("/form1040/line5a", rnd(csum(f"{RR}/grossPensionIfException")), ["r.pension_taxable"], "Form 1040 line 5a pensions and annuities (only when part isn't taxable)")
fact("/form1040/line5b", rnd(csum(f"{RR}/taxablePension")), ["r.pension_taxable", "r.ira_or_pension"], "Form 1040 line 5b taxable pensions and annuities")
fact("/retirementWithholding", csum(f"{RR}/box4"), ["r.withholding"], "1099-R box 4 total")
asked_if("/iraBasisOrConversion", gt(csum(f"{RR}/taxableBaseIfTraditional"), dollar(0)), ["r.ira_basis"],
         "Have you ever made nondeductible (after-tax) contributions to a traditional, SEP or SIMPLE IRA, or did you convert any IRA to a Roth IRA in 2026?")
fact(f"{RR}/taxableBaseIfTraditional", switch((D("../isTraditionalIra"), D("../box1")), (TRUE, dollar(0))), ["r.ira_basis"], "Traditional IRA box 1")
fact("/flags/qcdNotACharityDeduction", gt(csum(f"{RR}/qcd"), zero), ["r.qcd"], "A QCD is already left out of income; don't also deduct it as a gift on Schedule A")
fact("/stops/qcdOverLimit", gt(csum(f"{RR}/qcd"), dollar(P["retirement"]["qcd_limit"]["value"])), ["r.qcd"],
     "QCDs over $111,000 (per person; joint returns: check each spouse): not encoded")
fact(f"{RR}/pensionUnknown", all_(not_(D("../isTraditionalIra")), not_(D("../isRoth")), not_(C("G")), not_(C("H")),
                                  any_(D("../box2bNotDetermined"), not_(complete(D("../writableBox2a"))))), ["r.pension_taxable"],
     "Pension with no taxable amount in box 2a")
fact("/stops/pensionTaxableUnknown", gt(el("Count", D(f"{RR}/pensionUnknown")), el("Int", "0")), ["r.pension_taxable"],
     "Pension or annuity with no taxable amount shown: Simplified Method or General Rule not encoded")
fact("/stops/retirementSpecialCase", any_(gt(el("Count", D(f"{RR}/codeOther")), el("Int", "0")), gt(csum(f"{RR}/box3"), zero),
                                          gt(el("Count", D(f"{RR}/box7cTrump")), el("Int", "0"))), ["r.special_codes"],
     "1099-R with a special code, a box 3 capital gain, or a Trump account: not encoded")
STOPS += ["qcdOverLimit", "pensionTaxableUnknown", "retirementSpecialCase"]

# ---------- Form 8606 Parts I and II: IRA basis, payouts with basis, Roth conversions ----------
fact(f"{RR}/use8606", all_(D("../isTraditionalIra"), D("/iraBasisOrConversion")), ["f8606.line4"], "Traditional IRA payout figured on Form 8606")
asked_if(f"{RR}/convertedToRoth", D("../use8606"), ["f8606.distributions"],
         "How much of this payout was converted to a Roth IRA (moved into a Roth IRA, including a same-trustee conversion)? Enter 0 if none",
         typ="Dollar", default=dollar(0))
fact(f"{RR}/rothPart3", all_(D("../isRoth"), any_(C("J"), all_(C("T"), not_(D("../rothFiveYearsMet"))))), ["f8606.roth_part3", "f8606.roth_line19_excluded"],
     "Roth IRA payout figured on Form 8606 Part III: code J, or code T without a Roth contribution or conversion for 2021 or earlier")
asked_if(f"{RR}/isSpouse8606", all_(any_(D("../use8606"), D("../rothPart3")), D("/isFilingStatusMFJ")), ["f8606.per_person"], "Is this your spouse's IRA? (asked on joint returns; Form 8606 is per person)")
fact(f"{RR}/dist8606Roth", switch((D("../rothPart3"), greater(sub(D("../box1"), D("../rolledOver")), dollar(0))), (TRUE, dollar(0))), ["f8606.roth_part3"],
     "Form 8606 line 19 share: Roth payout less any rollover")
fact(f"{RR}/dist8606", switch((D("../use8606"), greater(sub(D("../box1"), D("../rolledOver"), D("../qcd"), D("../convertedToRoth")), dollar(0))), (TRUE, dollar(0))),
     ["f8606.distributions"], "Form 8606 line 7 share: payout less rollover, QCD and conversion")
fact(f"{RR}/conv8606", switch((D("../use8606"), D("../convertedToRoth")), (TRUE, dollar(0))), ["f8606.distributions"], "Form 8606 line 8 share: conversion")
fact(f"{RR}/overAllocated", all_(D("../use8606"), gt(add(D("../rolledOver"), D("../qcd"), D("../convertedToRoth")), D("../box1"))), ["f8606.distributions"],
     "Rollover + QCD + conversion is more than box 1")
fact(f"{RR}/earlyWith8606", all_(D("../use8606"), C("1"), gt(D("../dist8606"), dollar(0))), ["f8606.early_tax"], "Code 1 payout (not converted) with Form 8606")
asked_if("/iraSpecialCases", any_(D("/iraBasisOrConversion"), gt(el("Count", D(f"{RR}/rothPart3")), el("Int", "0"))), ["f8606.special_cases"],
         "In 2026 or for 2026, did you recharacterize an IRA contribution, have an IRA contribution or excess contribution returned to you, "
         "repay a disaster or birth/adoption payout to an IRA, or take a Roth IRA payout that was a qualified disaster distribution or paid for a first home?")
F6 = P["ira"]["contribution_limit"]
for who, is_sp in (("You", False), ("Spouse", True)):
    B = f"/form8606{who}/line"
    own = (lambda: D("../isSpouse8606")) if is_sp else (lambda: not_(D("../isSpouse8606")))
    fact(f"{RR}/dist8606{who}", switch((own(), D("../dist8606")), (TRUE, dollar(0))), ["f8606.per_person"], f"Line 7 share if {who.lower()}")
    fact(f"{RR}/conv8606{who}", switch((own(), D("../conv8606")), (TRUE, dollar(0))), ["f8606.per_person"], f"Line 8 share if {who.lower()}")
    fact(f"{RR}/box1For8606{who}", switch((all_(D("../use8606"), own()), D("../box1")), (TRUE, dollar(0))), ["f8606.per_person"], "Box 1 of this person's traditional IRA payouts")
    active = all_(D("/iraBasisOrConversion"), gt(csum(f"{RR}/box1For8606{who}"), dollar(0)))
    nm = "your spouse's" if is_sp else "your"
    asked_if(B + "1", active, ["f8606.basis"], f"Form 8606 line 1: {nm} nondeductible (after-tax) traditional IRA contributions for 2026, including ones made Jan 1 to Apr 15, 2027 for 2026. Enter 0 if none",
             typ="Dollar", default=dollar(0))
    asked_if(B + "2", active, ["f8606.basis"], f"Form 8606 line 2: {nm} total basis in traditional IRAs from earlier years (usually line 14 of the last Form 8606 filed). Enter 0 if none",
             typ="Dollar", default=dollar(0))
    asked_if(B + "4", all_(active, gt(D(B + "1"), dollar(0))), ["f8606.basis"], f"Of line 1, how much did {'your spouse' if is_sp else 'you'} contribute between January 1 and April 15, 2027? Enter 0 if none",
             typ="Dollar", default=dollar(0))
    asked_if(B + "6", active, ["f8606.year_end_value"],
             f"Form 8606 line 6: the value on December 31, 2026 of ALL {nm} traditional, SEP and SIMPLE IRAs (every account, after the conversion), plus any outstanding rollovers",
             typ="Dollar", default=dollar(0))
    R8 = ["f8606.pro_rata"]
    fact(B + "3", add(D(B + "1"), D(B + "2")), ["f8606.basis"], "Line 3")
    fact(B + "5", sub(D(B + "3"), D(B + "4")), ["f8606.basis"], "Line 5")
    fact(B + "7", csum(f"{RR}/dist8606{who}"), ["f8606.distributions"], "Line 7: payouts not rolled over, given to charity or converted")
    fact(B + "8", csum(f"{RR}/conv8606{who}"), ["f8606.distributions"], "Line 8: net amount converted to Roth IRAs")
    fact(B + "9", add(D(B + "6"), D(B + "7"), D(B + "8")), R8, "Line 9")
    fact(B + "10Times1000", lesser(dollar(1000), el("Divide", el("Dividend", mul(D(B + "5"), rational(1000))), el("Divisors", greater(D(B + "9"), dollar(0.01))))), R8,
         "Line 10 x 1,000: the nontaxable share, kept to 5 decimal places, at most 1.000")
    # x100 first: a whole number of cents times line 10 x 1,000 (two decimals) is exact, so the only rounding is the final one to cents
    # (multiplying the dollar amount directly rounded the product to cents and then again after the /1,000; found by the layer 16 random test)
    fact(B + "11", mul(mul(mul(D(B + "8"), rational(100)), D(B + "10Times1000")), rational("1/100000")), R8, "Line 11: nontaxable part of the conversion")
    fact(B + "12", mul(mul(mul(D(B + "7"), rational(100)), D(B + "10Times1000")), rational("1/100000")), R8, "Line 12: nontaxable part of other payouts")
    fact(B + "13", add(D(B + "11"), D(B + "12")), R8, "Line 13")
    # never below 0: line 10 kept to 5 places can make line 13 a few cents more than the basis (found on a real 2025 return)
    fact(B + "14", greater(sub(D(B + "3"), D(B + "13")), dollar(0)), ["f8606.taxable"], "Line 14: basis carried to 2027")
    fact(B + "15c", sub(D(B + "7"), D(B + "12")), ["f8606.taxable"], "Line 15c: taxable payouts (no disaster payouts or repayments)")
    fact(B + "18", sub(D(B + "8"), D(B + "11")), ["f8606.taxable"], "Line 18: taxable part of the conversion")
    fact(f"/flags/iraContributionOverLimit{who}", gt(D(B + "1"), dollar(F6["age50"])), ["f8606.contribution_limit"], "Over the $8,600 IRA limit")
    fact(f"/form8606{who}/contributionAndPayout", all_(gt(D(B + "1"), dollar(0)), gt(D(B + "7"), dollar(0))), ["f8606.contribution_and_payout"], "Contribution and a non-conversion payout")
    # --- Part III: Roth IRA payouts (lines 19-25c) and the 10% tax on early ones (Form 5329 Part I) ---
    R3 = ["f8606.roth_part3"]
    fact(f"{RR}/distRoth{who}", switch((own(), D("../dist8606Roth")), (TRUE, dollar(0))), ["f8606.per_person"], f"Line 19 share if {who.lower()}")
    fact(f"{RR}/rothJ{who}", all_(own(), D("../rothPart3"), C("J")), ["f5329.roth_early"], f"Early Roth payout (code J) of {who.lower()}")
    fact(f"{RR}/rothT{who}", all_(own(), D("../rothPart3"), C("T")), ["f8606.roth_part3"], f"Code T Roth payout on Part III of {who.lower()}")
    fact(f"{RR}/rothJException{who}", all_(D(f"../rothJ{who}"), D("../earlyExceptionClaimed")), ["f5329.exceptions"], "Exception claimed on an early Roth payout")
    fact(B + "19", csum(f"{RR}/distRoth{who}"), R3, "Line 19: nonqualified Roth IRA payouts not rolled over")
    part3 = gt(D(B + "19"), dollar(0))
    asked_if(B + "22", part3, ["f8606.roth_basis_contributions"],
             f"Form 8606 line 22: {nm} basis in regular Roth IRA contributions: every regular Roth contribution for 1998 through 2026 (not conversions, not rollovers between Roth IRAs, "
             "not contributions returned to you), less what earlier Roth payouts already took out. The IRA basis record (tax_ira_basis) gives this number. Enter 0 if none",
             typ="Dollar", default=dollar(0))
    asked_if(B + "24Prior", part3, ["f8606.roth_basis_conversions"],
             f"Form 8606 line 24, earlier years: {nm} basis in conversions to Roth IRAs and rollovers from workplace plans to a Roth IRA made before 2026 "
             "(line 16 of each earlier Form 8606, plus plan rollovers), less what earlier Roth payouts already took out. The IRA basis record (tax_ira_basis) gives this number. Enter 0 if none",
             typ="Dollar", default=dollar(0))
    money_in(f"/form8606{who}/planRothTaxable", ["f8606.roth_basis_conversions", "f5329.recapture"],
             f"Taxable part of any 2026 rollover from a workplace plan (401(k), 403(b), 457(b)) straight into {nm} Roth IRA (1099-R code G, box 2a)")
    money_in(f"/form8606{who}/planRothNontaxable", ["f8606.roth_basis_conversions", "f5329.recapture"],
             f"After-tax (not taxable) part of any 2026 rollover from a workplace plan into {nm} Roth IRA")
    fact(B + "21", D(B + "19"), R3, "Line 21: line 19 (line 20, first-home payouts, is a stop)")
    fact(B + "23", greater(sub(D(B + "21"), D(B + "22")), dollar(0)), R3, "Line 23: line 21 less the contribution basis")
    fact(B + "24", add(D(B + "24Prior"), D(B + "8"), D(f"/form8606{who}/planRothTaxable"), D(f"/form8606{who}/planRothNontaxable")), ["f8606.roth_basis_conversions"],
         "Line 24: conversion and plan-rollover basis, including this year's conversion (line 16 = line 8) and plan rollovers")
    fact(B + "25a", greater(sub(D(B + "23"), D(B + "24")), dollar(0)), R3, "Line 25a")
    fact(B + "25c", D(B + "25a"), R3, "Line 25c: taxable Roth payouts (no disaster payouts; those stop)")
    hasJ = gt(el("Count", D(f"{RR}/rothJ{who}")), el("Int", "0"))
    hasT = gt(el("Count", D(f"{RR}/rothT{who}")), el("Int", "0"))
    fact(f"/form8606{who}/hasEarlyRoth", hasJ, ["f5329.roth_early"], "Has an early (code J) Roth payout")
    fact(f"/form8606{who}/earlyAndLateRoth", all_(hasJ, hasT), ["f5329.roth_early"], "Both code J and code T Roth payouts")
    # recapture: early payout falling on the taxed part of a conversion or plan rollover from the last five years
    RC = ["f5329.recapture"]
    fromConv = lesser(D(B + "23"), D(B + "24"))
    needRecent = all_(hasJ, gt(D(B + "23"), dollar(0)), gt(D(B + "24Prior"), dollar(0)))
    asked_if(f"/form8606{who}/hadRecentConversions", needRecent, RC,
             f"Did {'your spouse' if is_sp else 'you'} convert any IRA to a Roth IRA, or roll a workplace plan into a Roth IRA, in {{Y-4}}, {{Y-3}}, {{Y-2}} or {{Y-1}}?")
    recent = all_(needRecent, D(f"/form8606{who}/hadRecentConversions"))
    slots = []
    for k, yr in enumerate(("{Y-4}", "{Y-3}", "{Y-2}", "{Y-1}"), 1):
        for part, what in (("Taxable", "the taxable part (Form 8606 line 18, or the taxable plan rollover)"), ("Nontaxable", "the part that wasn't taxed (Form 8606 line 17, or after-tax plan money)")):
            asked_if(f"/form8606{who}/conv{k}{part}", recent, RC,
                     f"Of {nm} {yr} Roth conversions and plan rollovers to a Roth IRA, {what} still in the Roth IRA (not already used by an earlier Roth payout). Enter 0 if none",
                     typ="Dollar", default=dollar(0))
        slots.append((D(f"/form8606{who}/conv{k}Taxable"), D(f"/form8606{who}/conv{k}Nontaxable")))
    slots.append((add(D(B + "18"), D(f"/form8606{who}/planRothTaxable")), add(D(B + "11"), D(f"/form8606{who}/planRothNontaxable"))))   # this year (2026)
    fact(f"/form8606{who}/recentConversions", add(*[add(t, n) for t, n in slots]), RC, "Conversions and plan rollovers to Roth IRAs from {Y-4} through {Y+0} still in the account")
    fact(f"/form8606{who}/olderConversions", sub(D(B + "24"), D(f"/form8606{who}/recentConversions")), RC, "Line 24 basis from before {Y-4} (paid out first)")
    fact(f"/form8606{who}/recentOverLine24", lt(D(f"/form8606{who}/olderConversions"), dollar(0)), RC, "Recent conversions add up to more than line 24")
    fact(f"/form8606{who}/recaptureLeft1", greater(sub(fromConv, D(f"/form8606{who}/olderConversions")), dollar(0)), RC, "Early payout left after contributions and pre-{Y-4} conversions")
    for k, (t, n) in enumerate(slots, 1):
        fact(f"/form8606{who}/recapture{k}", lesser(D(f"/form8606{who}/recaptureLeft{k}"), t), RC, f"Recapture from the {{Y{k - 5:+d}}} conversions (taxed part first)")
        fact(f"/form8606{who}/recaptureLeft{k + 1}", greater(sub(D(f"/form8606{who}/recaptureLeft{k}"), t, n), dollar(0)), RC, f"Early payout left after the {{Y{k - 5:+d}}} conversions")
    fact(f"/form8606{who}/recapture", switch((hasJ, add(*[D(f"/form8606{who}/recapture{k}") for k in range(1, 6)])), (TRUE, dollar(0))), RC,
         "Recapture amount: early Roth payout that falls on the taxed part of a {Y-4}-{Y+0} conversion or plan rollover")
    fact(f"/form5329{who}/line1Roth", switch((all_(hasJ, not_(hasT)), add(D(B + "25c"), D(f"/form8606{who}/recapture"))), (TRUE, dollar(0))), ["f5329.roth_early", "f5329.recapture"],
         "Form 5329 line 1 (Roth part): early Roth payouts included in income (Form 8606 line 25c) plus the recapture amount")
fact("/flags/iraContributionOverLimit", any_(D("/flags/iraContributionOverLimitYou"), D("/flags/iraContributionOverLimitSpouse")), ["f8606.contribution_limit"],
     "Nondeductible IRA contributions over $8,600 for one person: the 2026 limit is $7,500 ($8,600 at 50+), counting Roth contributions too; an excess owes a 6% tax (Form 5329)")
fact("/stops/form8606ContributionAndPayout", any_(D("/form8606You/contributionAndPayout"), D("/form8606Spouse/contributionAndPayout")), ["f8606.contribution_and_payout"],
     "A 2026 IRA contribution plus a traditional IRA payout that wasn't converted: the Pub. 590-B special computation is not encoded")
fact("/stops/form8606SpecialCase", any_(D("/iraSpecialCases"), gt(el("Count", D(f"{RR}/overAllocated")), el("Int", "0"))), ["f8606.special_cases"],
     "Recharacterization, returned contributions, Roth payout, disaster or birth/adoption repayment, or rollover + QCD + conversion over box 1: not encoded")
fact("/stops/form8606EarlyPayout", gt(el("Count", D(f"{RR}/earlyWith8606")), el("Int", "0")), ["f8606.early_tax"], "Early (code 1) payout with Form 8606: the 10% tax split is not encoded")
fact("/stops/rothEarlyAndLate", any_(D("/form8606You/earlyAndLateRoth"), D("/form8606Spouse/earlyAndLateRoth")), ["f5329.roth_early"],
     "One person has both an early (code J) and a code T Roth payout (turned 59½ during the year?): splitting the 10% tax is not encoded")
fact("/stops/rothRecentConversionsOverBasis", any_(D("/form8606You/recentOverLine24"), D("/form8606Spouse/recentOverLine24")), ["f5329.recapture"],
     "The {Y-4}-{Y+0} conversions typed add up to more than the line 24 conversion basis: one of the numbers is wrong")
STOPS += ["form8606ContributionAndPayout", "form8606SpecialCase", "form8606EarlyPayout", "rothEarlyAndLate", "rothRecentConversionsOverBasis"]

# ---------- Social Security: SSA-1099 / RRB-1099, lines 6a-6d ----------
CURRENT = "socialSecurity"
SP = P["social_security"]
SA = "/ssaReports/*"
fact("/ssaReports", el("Collection"), ["ssa.who_is_taxed"], "One item per Form SSA-1099 or RRB-1099 (both spouses on a joint return)", kind="Writable")
for box, rules, desc in [
    ("box3", ["ssa.net_benefits"], "Box 3 benefits paid"),
    ("box4", ["ssa.net_benefits"], "Box 4 benefits repaid"),
    ("box5", ["ssa.net_benefits"], "Box 5 net benefits (can be negative)"),
    ("withholding", ["ssa.withholding"], "Federal tax withheld: SSA-1099 box 6 or RRB-1099 box 10"),
]:
    writable_box(SA, box, rules, desc)
fact(f"{SA}/netBenefits", switch((complete(D("../writableBox5")), D("../writableBox5")), (TRUE, sub(D("../box3"), D("../box4")))),
     ["ssa.net_benefits"], "Net benefits: box 5, or box 3 minus box 4 if box 5 was left blank")
fact(f"{SA}/box5Mismatch", all_(complete(D("../writableBox5")), any_(complete(D("../writableBox3")), complete(D("../writableBox4"))),
                                not_(eq(D("../box5"), sub(D("../box3"), D("../box4"))))), ["ssa.net_benefits"], "Box 5 isn't box 3 minus box 4")
fact("/ssBenefitsTotal", csum(f"{SA}/netBenefits"), ["ssa.net_benefits"], "Total of box 5 on all forms (negative if repayments are larger)")
has_ss = gt(D("/ssBenefitsTotal"), dollar(0))
other_ss = all_(D("/hasOtherIncomeOrAdjustments"), has_ss)
asked_if("/ssLivedApartAllYear", all_(D("/isFilingStatusMFS"), has_ss), ["ssa.mfs_lived_together"],
         "You file married filing separately. Did you live apart from your spouse for all of 2026?")
asked_if("/ssWorksheetExceptions", has_ss, ["ssa.worksheet_exceptions"],
         "Do any of these apply: you contributed to a traditional IRA for 2026 and you or your spouse had a retirement plan at work; "
         "you file Form 2555 (foreign earned income), 4563 or 8815 (savings bond interest exclusion); you exclude employer adoption benefits "
         "or Puerto Rico income; or part of your benefits is disability pay for injuries from a terrorist attack or military action?")
asked_if("/ssLumpSumForEarlierYear", has_ss, ["ssa.lump_sum"],
         "Does your SSA-1099 or RRB-1099 show a lump-sum (back) payment for an earlier year? (box 3 description lists it by year)")
fact("/form1040/writableLine8", el("Dollar"), ["ssa.other_income_parts"],
     "Your other additional income on Schedule 1 (rental, unemployment and so on), not counting the Schedule C businesses, gambling winnings, 1099-MISC income or HSA distributions entered here. Enter 0 if none", kind="Writable")
fact("/form1040/line8", add(D("/schedule1/line3"), D("/schedule1/line5"), D("/schedule1/line8b"), D("/schedule1/line8f"), D("/schedule1/line8i"), D("/schedule1/line8z"), switch((not_(D("/hasOtherIncomeOrAdjustments")), dollar(0)), (has_ss, D("/form1040/writableLine8")))), ["ssa.other_income_parts", "agi.lines", "sc.to_schedules", "hsa.distributions", "misc.prizes", "s1.line8z"],
     "Form 1040 line 8: Schedule 1 line 3 (businesses here), 8b (gambling), 8f (HSA), 8i and 8z (1099-MISC, HSA excess earnings) plus other Schedule 1 income (0 with no other income; asked when there are benefits too; otherwise unknown here and AGI is typed)")
asked_if("/ssOtherAdjustments", other_ss, ["ssa.other_income_parts"],
         "The total of Schedule 1 lines 11 through 20, 23 and 25 (educator expenses, self-employed health insurance and retirement plans, alimony paid, "
         "IRA deduction and others), not counting the early-withdrawal penalty from 1099-INT box 2, the half of SE tax or the HSA deduction figured here. Leave out student loan interest (line 21). Enter 0 if none",
         typ="Dollar", default=dollar(0))
W = "/ssBenefitsWorksheet/line"
R = ["ssa.worksheet"]
mfs_together = all_(D("/isFilingStatusMFS"), not_(D("/ssLivedApartAllYear")))
fact(W + "1", greater(D("/ssBenefitsTotal"), dollar(0)), ["ssa.net_benefits"], "Line 1: total box 5 (zero if negative)")
fact(W + "2", mul(D(W + "1"), rational(SP["first_rate"]["rate"])), R, "Line 2: half of line 1")
fact(W + "3", add(*[D(f"/form1040/line{x}") for x in ("1z", "2b", "3b", "4b", "5b", "7a", "8")]), R, "Line 3: lines 1z, 2b, 3b, 4b, 5b, 7a and 8")
fact(W + "4", D("/form1040/line2a"), R, "Line 4: tax-exempt interest, line 2a")
fact(W + "5", add(D(W + "2"), D(W + "3"), D(W + "4")), R, "Line 5")
fact(W + "6", add(D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18"), D("/ssOtherAdjustments")), R + ["ssa.other_income_parts", "se.half", "hsa.deduction"], "Line 6: Schedule 1 lines 11-20, 23 and 25")
fact(W + "7", greater(sub(D(W + "5"), D(W + "6")), dollar(0)), R, "Line 7")
fact(W + "8", switch((D("/isFilingStatusMFJ"), dollar(SP["base_amount"]["mfj"])), (mfs_together, dollar(0)), (TRUE, dollar(SP["base_amount"]["other"]))),
     ["ssa.base_amounts", "ssa.mfs_lived_together"], "Line 8: base amount")
fact(W + "9", greater(sub(D(W + "7"), D(W + "8")), dollar(0)), R, "Line 9")
fact(W + "10", switch((D("/isFilingStatusMFJ"), dollar(SP["second_amount"]["mfj"])), (TRUE, dollar(SP["second_amount"]["other"]))),
     ["ssa.base_amounts"], "Line 10: second amount")
fact(W + "11", greater(sub(D(W + "9"), D(W + "10")), dollar(0)), R, "Line 11")
fact(W + "12", lesser(D(W + "9"), D(W + "10")), R, "Line 12")
fact(W + "13", mul(D(W + "12"), rational(SP["first_rate"]["rate"])), R, "Line 13: half of line 12")
fact(W + "14", lesser(D(W + "2"), D(W + "13")), R, "Line 14")
fact(W + "15", mul(D(W + "11"), rational(SP["second_rate"]["rate"])), R, "Line 15: 85% of line 11")
fact(W + "16", switch((mfs_together, mul(D(W + "7"), rational(SP["second_rate"]["rate"]))), (TRUE, add(D(W + "14"), D(W + "15")))),
     R + ["ssa.mfs_lived_together"], "Line 16 (married filing separately, lived together: 85% of line 7)")
fact(W + "17", mul(D(W + "1"), rational(SP["second_rate"]["rate"])), R, "Line 17: 85% of line 1")
fact(W + "18", lesser(D(W + "16"), D(W + "17")), R, "Line 18: taxable benefits")
fact("/form1040/line6a", rnd(D(W + "1")), ["ssa.net_benefits"], "Form 1040 line 6a social security benefits")
fact("/form1040/line6b", switch((not_(has_ss), dollar(0)), (not_(D("/ssWorksheetExceptions")), rnd(D(W + "18")))), ["ssa.worksheet", "ssa.worksheet_exceptions"],
     "Form 1040 line 6b taxable amount (incomplete when a worksheet exception applies)")
fact("/form1040/line6d", all_(D("/isFilingStatusMFS"), D("/ssLivedApartAllYear")), ["ssa.mfs_lived_together"], "Form 1040 line 6d box: MFS and lived apart all year")
fact("/ssWithholding", csum(f"{SA}/withholding"), ["ssa.withholding"], "SSA-1099 box 6 / RRB-1099 box 10 total")
fact("/flags/ssLumpSumElection", all_(D("/ssLumpSumForEarlierYear"), gt(D("/form1040/line6b"), dollar(0))), ["ssa.lump_sum"],
     "A back payment for an earlier year is in your benefits: the lump-sum election (line 6c, Pub. 915) may lower line 6b. This tool figured 6b without it")
fact("/flags/ssRepaymentNotDeductible", all_(lt(D("/ssBenefitsTotal"), dollar(0)), gte(D("/ssBenefitsTotal"), dollar(-SP["repayment_deduction_floor"]["value"]))),
     ["ssa.repayments_exceed"], "You repaid more than you received: none of your benefits are taxable, and an excess of $3,000 or less gives no deduction")
fact("/flags/ssBox5Mismatch", gt(el("Count", D(f"{SA}/box5Mismatch")), el("Int", "0")), ["ssa.net_benefits"],
     "An SSA-1099 box 5 isn't box 3 minus box 4: check the form; box 5 was used")
fact("/stops/ssRepaymentOver3000", lt(D("/ssBenefitsTotal"), dollar(-SP["repayment_deduction_floor"]["value"])), ["ssa.repayments_exceed"],
     "Repayments exceed benefits by more than $3,000: the itemized deduction vs. section 1341 credit comparison is not encoded")
fact("/stops/ssWorksheetException", D("/ssWorksheetExceptions"), ["ssa.worksheet_exceptions"],
     "IRA contribution with a workplace plan, Form 2555/4563/8815, adoption or Puerto Rico exclusion, or terrorist-attack disability pay: the Pub. 590-A or Pub. 915 worksheets are not encoded")
STOPS += ["ssRepaymentOver3000", "ssWorksheetException"]

# ---------- Self-employment: 1099-NEC, Schedule C (per business), Schedule SE (per person), Form 8959 Part IV ----------
CURRENT = "selfEmployment"
SEP, SCP = P["self_employment"], P["schedule_c"]
N = "/form1099Necs/*"
fact("/form1099Necs", el("Collection"), desc="One item per Form 1099-NEC", kind="Writable")
fact(f"{N}/payer", el("String"), desc="Payer name", kind="Writable")
asked_if(f"{N}/isSpouse", D("/isFilingStatusMFJ"), ["se.per_person"], "Is this your spouse's 1099-NEC? (asked on joint returns)")
for box, rules, desc in [("box1a", ["nec.box1a"], "1099-NEC box 1 nonemployee compensation" if Y25 else "1099-NEC box 1a nonemployee compensation"),
                         ("box1b", ["nec.tips_overtime"], "Qualified tips paid on this 1099-NEC (no box for them on the 2026 form; from your records)" if Y25 else "1099-NEC box 1b cash tips (part of box 1a)"),
                         ("box1d", ["nec.tips_overtime"], "Qualified overtime paid on this 1099-NEC (no box for it on the 2026 form; from your records)" if Y25 else "1099-NEC box 1d overtime (part of box 1a)"),
                         ("box3", ["nec.box3"], "1099-NEC box 3 excess golden parachute payments"),
                         ("box4", ["nec.box4"], "1099-NEC box 4 federal income tax withheld")]:
    writable_box(N, box, rules, desc)
asked_if(f"{N}/selfEmploymentIncome", gt(D("../box1a"), dollar(0)), ["nec.not_business"],
         "Is this pay from your own business or side work, done regularly to make money (so it goes on Schedule C)? "
         "Answer no for a hobby or one-off job, or if you were really an employee", default=TRUE)
fact(f"{N}/notSelfEmployment", not_(D("../selfEmploymentIncome")), ["nec.not_business"], "Not self-employment income")

B = "/businesses/*"
fact("/businesses", el("Collection"), desc="One item per Schedule C business", kind="Writable")
fact(f"{B}/name", el("String"), desc="Business name or activity", kind="Writable")
asked_if(f"{B}/isSpouse", D("/isFilingStatusMFJ"), ["se.per_person"], "Is this your spouse's business? (asked on joint returns; Schedule SE is per person)")
asked_if(f"{B}/forProfit", TRUE, ["sc.business"],
         "Do you run this activity to make a profit, regularly and continuously (not a hobby or a one-time job)?")
asked_if(f"{B}/specialCases", TRUE, ["sc.special_cases"],
         "Do any of these apply to this business: statutory employee (W-2 box 13), run with your spouse or a partner, "
         "community property state, home office figured on Form 8829 (actual costs) or not all income earned at that home office, "
         "DOT hours-of-service meals (80%), prior-year passive losses, or income from Form 1099-K for personal items sold at a loss?")
SC_BOXES = [("line1", "sc.line1", "Line 1 gross receipts or sales, including every 1099-NEC and 1099-K for this business"),
            ("line2", "sc.lines", "Line 2 returns and allowances"),
            ("line4", "sc.lines", "Line 4 cost of goods sold (Part III line 42)"),
            ("line6", "sc.lines", "Line 6 other business income")]
EXP = [("8", "advertising"), ("10", "commissions"), ("11", "contractLabor"), ("12", "depletion"), ("13", "depreciation"),
       ("14", "employeeBenefits"), ("15", "insurance"), ("16a", "mortgageInterest"), ("16b", "vehicleLoanInterest"), ("16c", "otherInterest"),
       ("17", "legal"), ("18", "office"), ("19", "pensionPlans"), ("20a", "rentVehicles"), ("20b", "rentOther"), ("21", "repairs"),
       ("22", "supplies"), ("23", "taxesLicenses"), ("24a", "travel"), ("25", "utilities"), ("26", "wages"), ("27a", "energyEfficientBuildings"),
       ("27b", "otherExpenses")]
for box, rule, desc in SC_BOXES:
    writable_box(B, box, [rule], desc)
for line, name in EXP:
    writable_box(B, f"line{line}", ["sc.lines"] + (["sc.depreciation"] if line == "13" else []), f"Line {line} {name}")
MR = SCP["mileage_rate"]
ONE_RATE = MR["jan_jun"] == MR["jul_dec"]
for box, rule, desc in [("carActual", "sc.mileage", "Line 9 actual car and truck costs (business share), if not using the standard mileage rate"),
                        ("milesJanJun", "sc.mileage", "Business miles driven in 2026 (standard mileage rate)" if ONE_RATE else "Business miles driven January 1 to June 30, 2026 (standard mileage rate)"),
                        ("milesJulDec", "sc.mileage", "Not used in 2026: one mileage rate all year, so put all business miles in milesJanJun" if ONE_RATE else "Business miles driven July 1 to December 31, 2026 (standard mileage rate)"),
                        ("parkingTolls", "sc.mileage", "Business parking fees and tolls"),
                        ("mealsPaid", "sc.meals", "Full cost of business meals (line 24b takes half)"),
                        ("homeOfficeSqFt", "sc.home_office", "Square feet of home used regularly and only for this business (simplified method)")]:
    writable_box(B, box, [rule], desc)
fact(f"{B}/line9", add(D("../carActual"), mul(D("../milesJanJun"), rational(MR["jan_jun"])), mul(D("../milesJulDec"), rational(MR["jul_dec"])), D("../parkingTolls")),
     ["sc.mileage"], f"Line 9 car and truck: actual costs, or miles x {MR['jan_jun']*100:g} cents, plus parking and tolls" if ONE_RATE else
     "Line 9 car and truck: actual costs, or miles x 72.5 cents (Jan-Jun) + miles x 76 cents (Jul-Dec), plus parking and tolls")
fact(f"{B}/mileageAndActual", all_(gt(D("../carActual"), dollar(0)), gt(add(D("../milesJanJun"), D("../milesJulDec")), dollar(0))), ["sc.mileage"],
     "Both actual car costs and standard-rate miles entered")
fact(f"{B}/line24b", mul(D("../mealsPaid"), rational(SCP["meals_rate"]["rate"])), ["sc.meals"], "Line 24b deductible meals: 50% of the cost")
fact(f"{B}/line3", sub(D("../line1"), D("../line2")), ["sc.lines"], "Line 3")
fact(f"{B}/line5", sub(D("../line3"), D("../line4")), ["sc.lines"], "Line 5 gross profit")
fact(f"{B}/line7", add(D("../line5"), D("../line6")), ["sc.lines"], "Line 7 gross income")
fact(f"{B}/line28", add(*[D(f"../line{l}") for l in ("8", "9", "10", "11", "12", "13", "14", "15", "16a", "16b", "16c", "17", "18", "19", "20a", "20b",
                                                        "21", "22", "23", "24a", "24b", "25", "26", "27a", "27b")]), ["sc.lines"], "Line 28 total expenses")
fact(f"{B}/line29", sub(D("../line7"), D("../line28")), ["sc.lines"], "Line 29 tentative profit or (loss)")
HO = SCP["home_office"]
fact(f"{B}/line30", lesser(greater(D("../line29"), dollar(0)), mul(lesser(D("../homeOfficeSqFt"), dollar(HO["max_sqft"])), rational(HO["rate"]))),
     ["sc.home_office"], "Line 30 home office, simplified method: $5 x up to 300 sq ft, no more than line 29")
fact(f"{B}/line31", switch((all_(D("../forProfit"), not_(D("../specialCases"))), sub(D("../line29"), D("../line30")))), ["sc.lines", "sc.to_schedules", "sc.business", "sc.special_cases"],
     "Line 31 net profit or (loss) (incomplete until the business and special-case questions are answered)")
is_loss = lt(D("../line31"), dollar(0))
asked_if(f"{B}/materiallyParticipated", is_loss if Y25 else any_(is_loss, all_(gt(D("../line31"), dollar(0)), D("/form8995/minimumCouldMatter"))), ["sc.loss"] + ([] if Y25 else ["qbi.line16_minimum"]),
         "Line G: did you materially participate in this business in 2026 (for example, more than 500 hours, or you did nearly all the work)?", default=TRUE)
asked_if(f"{B}/allAtRisk", is_loss, ["sc.loss"],
         "Line 32: is all of your investment in this business at risk (your own money or loans you are personally liable for)?", default=TRUE)
fact(f"{B}/lossLimited", all_(is_loss, any_(not_(D("../materiallyParticipated")), not_(D("../allAtRisk")))), ["sc.loss"], "Loss may be limited")
fact(f"{B}/notForProfit", not_(D("../forProfit")), ["sc.business"], "Not a business")
fact(f"{B}/hasDepreciation", gt(D("../line13"), dollar(0)), ["sc.depreciation"], "Line 13 depreciation entered")

for who, is_sp in (("You", False), ("Spouse", True)):
    own = D("../isSpouse") if is_sp else not_(D("../isSpouse"))
    fact(f"{B}/line31{who}", switch((own, D("../line31")), (TRUE, dollar(0))), ["se.per_person"], f"Line 31 if {who.lower()}r business")
    fact(f"{B}/line1{who}", switch((own, D("../line1")), (TRUE, dollar(0))), ["sc.line1"], f"Line 1 if {who.lower()}r business")
    fact(f"{B}/owned{who}", own, ["se.per_person"], f"Business of {who.lower()}")
    fact(f"{N}/box1a{who}", switch((all_(own, D("../selfEmploymentIncome")), D("../box1a")), (TRUE, dollar(0))), ["sc.line1"], f"Box 1a if {who.lower()}rs")
    fact(f"/form1099Business{who}", add(csum(f"{N}/box1a{who}"), csum(f"/form1099Miscs/*/business{who}"), csum(f"/form1099Ks/*/business{who}")), ["sc.line1", "misc.business", "k.business"],
         f"Business receipts on 1099-NEC, 1099-MISC and 1099-K ({who.lower()})")
    fact(f"/flags/necMoreThanReceipts{who}", gt(D(f"/form1099Business{who}"), csum(f"{B}/line1{who}")), ["sc.line1", "misc.business", "k.business"], "1099 business amounts exceed line 1")
    fact(f"/necWithoutBusiness{who}", all_(gt(D(f"/form1099Business{who}"), dollar(0)), eq(el("Count", D(f"{B}/owned{who}")), el("Int", "0"))), ["sc.no_schedule_c"],
         "1099 business income with no Schedule C for this person")
    S = f"/scheduleSE{who}/line"
    fact(S + "2", csum(f"{B}/line31{who}"), ["se.per_person", "sc.to_schedules"], "Line 2: net profit or (loss) from all of this person's Schedules C")
    fact(S + "3", D(S + "2"), ["se.lines"], "Line 3 (no farm income: line 1a/1b not encoded)")
    fact(S + "4a", switch((gt(D(S + "3"), dollar(0)), mul(D(S + "3"), rational(SEP["net_earnings_rate"]["rate"]))), (TRUE, D(S + "3"))), ["se.lines"], "Line 4a: 92.35% of line 3")
    fact(S + "4c", D(S + "4a"), ["se.lines"], "Line 4c (optional methods not encoded)")
    owes = gte(D(S + "4c"), dollar(SEP["minimum_net_earnings"]["value"]))
    fact(S + "6", switch((owes, D(S + "4c")), (TRUE, dollar(0))), ["se.who", "se.lines"], "Line 6: net earnings (0 under $400: no SE tax)")
    fact(S + "8a", add(csum(f"/w2s/*/ssWages{who}")), ["se.lines"], "Line 8a: W-2 boxes 3 and 7 for this person")
    fact(S + "9", greater(sub(dollar(SEP["ss_wage_base"]["value"]), D(S + "8a")), dollar(0)), ["se.lines"], "Line 9: $184,500 minus line 8a")
    fact(S + "10", mul(lesser(D(S + "6"), D(S + "9")), rational(SEP["ss_rate"]["rate"])), ["se.lines"], "Line 10: 12.4% social security part")
    fact(S + "11", mul(D(S + "6"), rational(SEP["medicare_rate"]["rate"])), ["se.lines"], "Line 11: 2.9% Medicare part")
    fact(S + "12", rnd(add(D(S + "10"), D(S + "11"))), ["se.lines"], "Line 12: self-employment tax")
    fact(S + "13", rnd(mul(D(S + "12"), rational(SEP["deduction_rate"]["rate"]))), ["se.half"], "Line 13: deduction for half of SE tax")
fact("/w2s/*/ssWagesYou", switch((not_(D("../isSpouse")), add(D("../box3"), D("../box7"))), (TRUE, dollar(0))), ["se.lines"], "Boxes 3 + 7 if yours")
fact("/w2s/*/ssWagesSpouse", switch((D("../isSpouse"), add(D("../box3"), D("../box7"))), (TRUE, dollar(0))), ["se.lines"], "Boxes 3 + 7 if your spouse's")
fact("/schedule1/line3", rnd(csum(f"{B}/line31")), ["sc.to_schedules"], "Schedule 1 line 3: business income or (loss)")
fact("/schedule1/line15", add(D("/scheduleSEYou/line13"), D("/scheduleSESpouse/line13")), ["se.half"], "Schedule 1 line 15: deductible part of SE tax")
fact("/schedule2/line4", add(D("/scheduleSEYou/line12"), D("/scheduleSESpouse/line12")), ["se.lines"], "Schedule 2 line 4: self-employment tax")
F9 = "/form8959/line"
fact(F9 + "13", add(D("/scheduleSEYou/line6"), D("/scheduleSESpouse/line6")), ["se.additional_medicare"], "Form 8959 line 13: SE income (losses count as 0)")
fact(F9 + "16", greater(sub(D(F9 + "5"), D(F9 + "1")), dollar(0)), ["se.additional_medicare"], "Lines 14-16: threshold left after Medicare wages (line 4)")
fact(F9 + "17", greater(sub(D(F9 + "13"), D(F9 + "16")), dollar(0)), ["se.additional_medicare"], "Line 17")
fact(F9 + "18", rnd(mul(D(F9 + "17"), rational(P["wages"]["additional_medicare"]["rate"]))), ["se.additional_medicare"], "Line 18: 0.9% on SE income")
if Y25:   # 2025: one Additional Medicare Tax total (Form 8959 line 18 = wages + SE) on Schedule 2 line 11; no line 17b
    fact("/schedule2/line11", add(D(F8959 + "7"), D(F9 + "18")), ["w2.additional_medicare", "se.additional_medicare"],
         "Schedule 2 line 11: Additional Medicare Tax on wages and on SE income (the Form 8959 total)")
else:
    fact("/schedule2/line11", D(F9 + "18"), ["se.additional_medicare"], "Schedule 2 line 11: Additional Medicare Tax on SE income")
EBL = SCP["excess_business_loss"]
fact("/stops/excessBusinessLoss", lt(csum(f"{B}/line31"), switch((D("/isFilingStatusMFJ"), dollar(-EBL["mfj"])), (TRUE, dollar(-EBL["other"])))),
     ["sc.excess_business_loss"], "Business losses over $256,000 ($512,000 joint): Form 461 not encoded")
fact("/stops/necNotSelfEmployment", gt(el("Count", D(f"{N}/notSelfEmployment")), el("Int", "0")), ["nec.not_business"],
     "A 1099-NEC that is hobby, one-off or misclassified-employee pay: Schedule 1 line 8 or Form 8919 not encoded")
fact("/stops/necWithoutBusiness", any_(D("/necWithoutBusinessYou"), D("/necWithoutBusinessSpouse")), ["sc.no_schedule_c"],
     "Business income on a 1099-NEC, 1099-MISC or 1099-K with no Schedule C entered for that person: add the business (input businesses)")
fact("/stops/necTipsOvertime", gt(add(csum(f"{N}/box1b"), csum(f"{N}/box1d")), dollar(0)), ["nec.tips_overtime"],
     "Tips or overtime on a 1099-NEC (boxes 1b, 1d): the Schedule 1-A deduction for self-employed tips and overtime is not encoded")
fact("/stops/necGoldenParachute", gt(csum(f"{N}/box3"), dollar(0)), ["nec.box3"], "1099-NEC box 3: the 20% excise tax is not encoded")
fact("/stops/notForProfit", gt(el("Count", D(f"{B}/notForProfit")), el("Int", "0")), ["sc.business"], "A hobby or not-for-profit activity: Schedule 1 line 8j not encoded")
fact("/stops/scheduleCSpecialCase", gt(el("Count", D(f"{B}/specialCases")), el("Int", "0")), ["sc.special_cases"], "Statutory employee, partnership, community property, Form 8829 or other special Schedule C item: not encoded")
fact("/stops/businessLossLimited", gt(el("Count", D(f"{B}/lossLimited")), el("Int", "0")), ["sc.loss"], "Loss with no material participation or some investment not at risk: Form 8582 / 6198 not encoded")
fact("/stops/carMileageAndActual", gt(el("Count", D(f"{B}/mileageAndActual")), el("Int", "0")), ["sc.mileage"], "Both actual car costs and standard-rate miles for one business")
STOPS += ["excessBusinessLoss", "necNotSelfEmployment", "necWithoutBusiness", "necTipsOvertime", "necGoldenParachute", "notForProfit",
          "scheduleCSpecialCase", "businessLossLimited", "carMileageAndActual"]
fact("/flags/necMoreThanReceipts", any_(D("/flags/necMoreThanReceiptsYou"), D("/flags/necMoreThanReceiptsSpouse")), ["sc.line1"],
     "Your 1099-NEC, 1099-MISC and 1099-K business amounts add up to more than Schedule C line 1: line 1 must include them (attach a statement if a 1099 is wrong)")
fact("/flags/form4562", gt(el("Count", D(f"{B}/hasDepreciation")), el("Int", "0")), ["sc.depreciation"], "Depreciation on line 13: attach Form 4562 (not checked here)")
fact("/flags/estimatedTax", gt(D("/schedule2/line4"), dollar(0)), ["se.estimated_tax"], "You owe self-employment tax and nothing was withheld for it: plan quarterly estimated payments (Form 1040-ES) for 2027")

# ---------- Schedule 1-A: tips, overtime, car loan interest, seniors -> line 13a ----------
CURRENT = "schedule1A"
S1 = P["schedule_1a"]
L1 = "/schedule1A/line"
mfj, mfs1 = D("/isFilingStatusMFJ"), D("/isFilingStatusMFS")
by_mfj = lambda m: switch((mfj, dollar(m["mfj"])), (TRUE, dollar(m["other"])))
inScope1 = D("/deductionsInScope")
fact(L1 + "3", D("/adjustedGrossIncome"), ["s1a.magi"], "Line 3: MAGI (= line 11b; excluded foreign or Puerto Rico income is a stop)")
if Y25:   # 2025 W-2s had no codes TP and TT: tips come from box 7, overtime from box 14, a pay stub or an employer statement
    writable_box("/w2s/*", "qualifiedTips", ["s1a.tips"],
                 "Qualified tips for this job from your Forms 4070, box 14 or an employer statement, if you use that instead of box 7")
    fact("/w2s/*/tipsUsed", switch((complete(D("../writableQualifiedTips")), D("../writableQualifiedTips")), (TRUE, D("../box7"))), ["s1a.tips"],
         "This job's qualified tips: as typed, or W-2 box 7 if blank")
    fact("/tipsW2Total", csum("/w2s/*/tipsUsed"), ["s1a.tips"], "Employee qualified tips, all W-2s (Schedule 1-A line 4c)")
    writable_box("/w2s/*", "qualifiedOvertime", ["s1a.overtime"],
                 "Qualified overtime compensation included in this W-2's box 1: only the premium part (the 'half' of time-and-a-half), from box 14, a pay stub or an employer statement")
    fact("/overtimeW2Total", csum("/w2s/*/qualifiedOvertime"), ["s1a.overtime"], "Qualified overtime, all W-2s (Schedule 1-A line 14a)")
    fact("/w2s/*/tipsOverWageBase", all_(gt(D("../box7"), dollar(0)), gt(D("../box5"), dollar(P["wages"]["ss_wage_base"]["value"]))), ["s1a.tips"],
         "This W-2 has box 7 tips and box 5 over $184,500")
    fact("/flags/tipsOverWageBase", gt(el("Count", D("/w2s/*/tipsOverWageBase")), el("Int", "0")), ["s1a.tips"],
         "A W-2 with tips has box 5 over $184,500: box 7 may understate tips; the total on your Forms 4070 may be more accurate (w2s[].qualifiedTips)")
else:
    fact("/tipsW2Total", csum("/w2s/*/box12TP"), ["s1a.tips"], "W-2 box 12 code TP, all W-2s")
    fact("/overtimeW2Total", csum("/w2s/*/box12TT"), ["s1a.overtime"], "W-2 box 12 code TT, all W-2s")
has_tips, has_ot = gt(D("/tipsW2Total"), dollar(0)), gt(D("/overtimeW2Total"), dollar(0))
asked_if("/tipsQualify", all_(has_tips, not_(mfs1)), ["s1a.tips_qualify"],
         ("Your W-2 box 7 shows tips. Were all of them earned" if Y25 else "Your W-2 box 12 code TP shows tips. Were all of them earned") + " in a job on the IRS list of tipped occupations (for example wait staff, bartender, "
         "hairstylist, rideshare driver" + ("" if Y25 else "; W-2 box 14b may show the code") + "), paid voluntarily by customers rather than as automatic service charges?", default=TRUE)
asked_if("/youBornBefore1962", inScope1, ["s1a.seniors"], "Were you born before January 2, 1962 (age 65 or older by the end of 2026)?")
asked_if("/spouseBornBefore1962", all_(inScope1, mfj), ["s1a.seniors"], "Was your spouse born before January 2, 1962?")
any_s1a = any_(has_tips, has_ot, D("/youBornBefore1962"), D("/spouseBornBefore1962"))
asked_if("/schedule1AValidSsn", all_(any_s1a, not_(mfs1)), ["s1a.valid_ssn"],
         "Does each person claiming the tips, overtime or senior deduction have a Social Security number valid for work, issued before the return's due date? "
         "(An ITIN, or a card saying 'Not Valid for Employment', doesn't count.)", default=TRUE)
asked_if("/schedule1AOtherItems", all_(D("/hasOtherIncomeOrAdjustments"), inScope1), ["s1a.other_sources"],
         "You said you have other income. Do any of these apply: tips or overtime on Form 1099-NEC, 1099-MISC or 1099-K; unreported tips on Form 4137; "
         "or excluded Puerto Rico income, or Form 2555 or 4563?")
fact("/schedule1AEligible", all_(not_(mfs1), D("/schedule1AValidSsn")), ["s1a.married_joint", "s1a.valid_ssn"], "Can take the tips, overtime and senior deductions")
R1 = ["s1a.tips"]
fact(L1 + "5", switch((D("/tipsQualify"), D("/tipsW2Total"))), R1 + ["s1a.tips_qualify"], "Line 5: employee qualified tips" + (" (W-2 box 7 or your tip records)" if Y25 else " (box 12 TP)") + "; incomplete when only part qualifies")
fact(L1 + "8", D(L1 + "5"), R1, "Line 8 (line 7, business tips, is a stop)")
fact(L1 + "9", lesser(D(L1 + "8"), dollar(S1["tips_max"]["value"])), R1, "Line 9: at most $25,000")
TOT = S1["tips_overtime_threshold"]
fact(L1 + "12", greater(sub(D(L1 + "3"), by_mfj(TOT)), dollar(0)), R1, "Line 12: MAGI over $150,000 ($300,000 joint), 0 if not over")
fact(L1 + "13", floor_steps(D(L1 + "12"), S1["step"]["value"]), R1, "Line 13: full $1,000s")
fact(L1 + "15", switch((D("/schedule1AEligible"), greater(sub(D(L1 + "9"), mul(D(L1 + "13"), rational(S1["tips_overtime_reduction"]["value"]))), dollar(0))), (TRUE, dollar(0))),
     R1 + ["s1a.married_joint"], "Line 15: qualified tips deduction")
R2 = ["s1a.overtime"]
fact(L1 + "20", D("/overtimeW2Total"), R2, "Line 20: qualified overtime (" + ("from box 14, pay stubs or an employer statement" if Y25 else "box 12 TT") + "; 1099 overtime is a stop)")
fact(L1 + "21", lesser(D(L1 + "20"), by_mfj(S1["overtime_max"])), R2, "Line 21: at most $12,500 ($25,000 joint)")
fact(L1 + "25", D(L1 + "13"), R2, "Line 25: full $1,000s over the same threshold as line 13")
fact(L1 + "27", switch((D("/schedule1AEligible"), greater(sub(D(L1 + "21"), mul(D(L1 + "25"), rational(S1["tips_overtime_reduction"]["value"]))), dollar(0))), (TRUE, dollar(0))),
     R2 + ["s1a.married_joint"], "Line 27: qualified overtime deduction")
VL = "/vehicleLoans/*"
fact("/vehicleLoans", el("Collection"), ["s1a.car_interest"], "One item per new-vehicle loan (Form 1098-VLI or the lender's statement)", kind="Writable")
writable_box(VL, "interest", ["s1a.car_interest"], "Interest paid in 2026 on this loan (Form 1098-VLI box 1)")
writable_box(VL, "deductedElsewhere", ["s1a.car_interest"], "Part of that interest deducted on Schedule C, E or F")
asked_if(f"{VL}/newVehicle", TRUE, ["s1a.car_interest"], "Did the original use of this vehicle start with you or your spouse (bought new, not used, not a lease buyout)?")
asked_if(f"{VL}/assembledInUs", TRUE, ["s1a.car_interest"], "Was this vehicle's final assembly in the United States (vehicle label, or plant code in the VIN)?")
asked_if(f"{VL}/loanQualifies", TRUE, ["s1a.car_interest"],
         "Was this loan taken out by you after December 31, 2024 to buy the vehicle for personal use (not a lease), secured by a first lien on it, and is the vehicle a car, van, SUV, pickup or motorcycle under 14,000 pounds?")
fact(f"{VL}/qualifies", all_(D("../newVehicle"), D("../assembledInUs"), D("../loanQualifies")), ["s1a.car_interest"], "This loan's interest can count")
fact(f"{VL}/column3", switch((D("../qualifies"), greater(sub(D("../interest"), D("../deductedElsewhere")), dollar(0))), (TRUE, dollar(0))), ["s1a.car_interest"],
     "Line 28 column (iii): interest less any deducted on Schedule C, E or F")
R3 = ["s1a.car_interest"]
fact(L1 + "29", csum(f"{VL}/column3"), R3, "Line 29")
fact(L1 + "30", lesser(D(L1 + "29"), dollar(S1["car_max"]["value"])), R3, "Line 30: at most $10,000")
fact(L1 + "33", greater(sub(D(L1 + "3"), by_mfj(S1["car_threshold"])), dollar(0)), R3, "Line 33: MAGI over $100,000 ($200,000 joint), 0 if not over")
fact(L1 + "34", ceil_steps(D(L1 + "33"), S1["step"]["value"]), R3, "Line 34: $1,000s, any part counts as a whole")
fact(L1 + "36", greater(sub(D(L1 + "30"), mul(D(L1 + "34"), rational(S1["car_reduction"]["value"]))), dollar(0)), R3, "Line 36: car loan interest deduction")
R4 = ["s1a.seniors"]
fact(L1 + "39", greater(sub(D(L1 + "3"), by_mfj(S1["senior_threshold"])), dollar(0)), R4, "Line 39: MAGI over $75,000 ($150,000 joint)")
fact(L1 + "40", mul(D(L1 + "39"), rational(S1["senior_rate"]["rate"])), R4, "Line 40: 6% of line 39")
fact(L1 + "41", greater(sub(dollar(S1["senior_amount"]["value"]), D(L1 + "40")), dollar(0)), R4, "Line 41: $6,000 less line 40")
fact(L1 + "42a", switch((all_(D("/schedule1AEligible"), D("/youBornBefore1962")), D(L1 + "41")), (TRUE, dollar(0))), R4 + ["s1a.married_joint"], "Line 42a: you")
fact(L1 + "42b", switch((all_(D("/schedule1AEligible"), mfj, D("/spouseBornBefore1962")), D(L1 + "41")), (TRUE, dollar(0))), R4, "Line 42b: your spouse")
fact(L1 + "43", add(D(L1 + "42a"), D(L1 + "42b")), R4, "Line 43: enhanced deduction for seniors")
fact(L1 + "44", rnd(add(D(L1 + "15"), D(L1 + "27"), D(L1 + "36"), D(L1 + "43"))), ["s1a.line13a"], "Line 44: total additional deductions")
fact("/form1040/line13a", switch((not_(D("/schedule1AOtherItems")), D(L1 + "44"))), ["s1a.line13a"],
     "Form 1040 line 13a (incomplete when Schedule 1-A items this tool doesn't encode apply)")
fact("/flags/schedule1AMarriedSeparate", all_(mfs1, any_(has_tips, has_ot, D("/youBornBefore1962"))), ["s1a.married_joint"],
     "Married filing separately: the tips, overtime and senior deductions are not allowed (filing jointly would allow them)")
fact("/flags/seniorAgeBoxUnchecked", all_(gt(D(L1 + "43"), dollar(0)), eq(D("/agedBlindBoxes"), el("Int", "0"))), ["s1a.seniors", "std.amount"],
     "Born before January 2, 1962 but no age 65 box checked: the senior deduction is in addition to the extra standard deduction for age 65 (deductions.agedBlindBoxes)")
fact("/stops/tipsNotAllQualified", not_(D("/tipsQualify")), ["s1a.tips_qualify"], "Only part of the " + ("W-2 tips" if Y25 else "box 12 TP tips") + " qualify: splitting them is not encoded")
fact("/stops/schedule1AOtherItems", D("/schedule1AOtherItems"), ["s1a.other_sources"],
     "Tips or overtime from 1099s or Form 4137, or excluded foreign or Puerto Rico income: Schedule 1-A lines 2 and 6-7, 18-19 not encoded")
STOPS += ["tipsNotAllQualified", "schedule1AOtherItems"]

# ---------- deductions: standard deduction, Schedule A, line 12f ----------
CURRENT = "deductions"
DD = P["deductions"]
def by5(m):
    return switch((D("/isFilingStatusMFJ"), dollar(m["mfj"])), (D("/isFilingStatusQSS"), dollar(m["qss"])), (D("/isFilingStatusMFS"), dollar(m["mfs"])),
                  (D("/isFilingStatusHOH"), dollar(m["hoh"])), (TRUE, dollar(m["single"])))
mfs = D("/isFilingStatusMFS")
pick = lambda a, b: switch((mfs, dollar(b)), (TRUE, dollar(a)))   # (other, married filing separately)
fact("/deductionsInScope", complete(D("/adjustedGrossIncome")), [], "Deductions are figured once AGI is known (added up from W-2s and 1099s, or typed)")
inScope = D("/deductionsInScope")
asked_if("/canBeClaimedAsDependent", inScope, ["std.dependent"], "Can someone else claim you (or your spouse, if filing jointly) as a dependent?")
asked_if("/spouseItemizes", all_(inScope, mfs), ["std.spouse_itemizes"], "Is your spouse itemizing deductions on their separate return?")
fact("/writableAgedBlindBoxes", el("Int"), ["std.amount"],
     "How many of these apply: you were born before January 2, 1962; you are blind; (joint) your spouse was born before January 2, 1962; your spouse is blind. 0 to 4", kind="Writable")
# Outside check (Tax-Calculator) found: a filer who said "born before January 2, 1962" but left the box count blank
# got no extra standard deduction for age. Blank now means the age boxes those answers imply (blindness still typed).
_you65 = all_(complete(D("/youBornBefore1962")), D("/youBornBefore1962"))
_sp65 = all_(mfj, complete(D("/spouseBornBefore1962")), D("/spouseBornBefore1962"))
fact("/ageBoxesFromAnswers", switch((all_(_you65, _sp65), el("Int", "2")), (any_(_you65, _sp65), el("Int", "1")), (TRUE, el("Int", "0"))), ["std.amount"],
     "Age 65 boxes implied by the birth-date answers (you, and your spouse on a joint return)")
fact("/agedBlindBoxes", switch((complete(D("/writableAgedBlindBoxes")), D("/writableAgedBlindBoxes")), (TRUE, D("/ageBoxesFromAnswers"))), ["std.amount"],
     "Age/blindness boxes checked (if blank: the age boxes implied by the birth-date answers)")
fact("/flags/ageBoxesBelowAnswers", all_(complete(D("/writableAgedBlindBoxes")), lt(D("/writableAgedBlindBoxes"), D("/ageBoxesFromAnswers"))), ["std.amount"],
     "deductions.agedBlindBoxes counts fewer boxes than the birth-date answers imply (each filer born before January 2, 1962 gets the extra standard deduction)")
AB = DD["additional_aged_blind"]
fact("/standardDeduction", switch((D("/spouseItemizes"), dollar(0)),
                                  (TRUE, add(by5(DD["standard"]), mul(D("/agedBlindBoxes"), switch((status_is("mfj", "qss", "mfs"), dollar(AB["married"])), (TRUE, dollar(AB["unmarried"]))))))),
     ["std.amount", "std.spouse_itemizes"], "Standard deduction")

money_in("/medicalExpenses", ["schedA.medical"], "Medical and dental expenses you paid and weren't reimbursed for (Schedule A line 1)")
fact("/writableStateLocalIncomeOrSalesTax", el("Dollar"), ["schedA.salt_income_or_sales", "w2.state_tax"],
     "State and local income taxes paid in 2026 (W-2 box 17 and 19, estimated payments, last year's balance due), or general sales taxes instead (line 5a). If blank, the W-2 boxes 17 and 19 total is used", kind="Writable")
fact("/w2StateLocalTax", add(csum("/w2s/*/stateLocalTax"), csum("/form1099Rs/*/stateLocalTax")), ["w2.state_tax"], "State and local income tax withheld on W-2s (boxes 17 and 19) and 1099-Rs (boxes 14 and 17)")
fact("/stateLocalIncomeOrSalesTax", switch((complete(D("/writableStateLocalIncomeOrSalesTax")), D("/writableStateLocalIncomeOrSalesTax")), (TRUE, D("/w2StateLocalTax"))),
     ["schedA.salt_income_or_sales", "w2.state_tax"], "Line 5a amount: as typed, or the W-2 boxes 17 and 19 total if blank")
fact("/flags/stateTaxBelowW2", all_(complete(D("/writableStateLocalIncomeOrSalesTax")), lt(D("/writableStateLocalIncomeOrSalesTax"), D("/w2StateLocalTax"))), ["w2.state_tax"],
     "Line 5a typed is less than the state and local tax your W-2s show withheld (fine only if you chose sales tax)")
money_in("/realEstateTax", ["schedA.salt_cap"], "State and local real estate taxes (line 5b; Form 1098 box 10 may show what escrow paid)")
money_in("/personalPropertyTax", ["schedA.salt_cap"], "Personal property taxes based on value, such as a car tax (line 5c)")
money_in("/mortgageInterestNotOn1098", ["schedA.mortgage_interest"], "Home mortgage interest not reported on a Form 1098 (line 8b)")
money_in("/pointsNotOn1098", ["schedA.mortgage_interest"], "Points not reported on a Form 1098 (line 8c)")
money_in("/investmentInterest", ["schedA.investment_interest"], "Investment interest (line 9)")
money_in("/cashGifts", ["schedA.charity_floor"], "Gifts to charity by cash or check (line 11)")
money_in("/noncashGifts", ["schedA.charity_floor", "schedA.charity_records"], "Gifts to charity other than cash or check, at fair market value (line 12)")
money_in("/charityCarryover", ["schedA.charity_limits"], "Charitable contribution carryover from earlier years (line 14)")

M = "/mortgageReports/*"
fact("/mortgageReports", el("Collection"), desc="One item per Form 1098", kind="Writable")
fact(f"{M}/lender", el("String"), desc="Lender name", kind="Writable")
for box, rules, desc in [("box1", ["schedA.mortgage_interest"], "1098 box 1 mortgage interest"), ("box2", ["schedA.mortgage_limits"], "1098 box 2 outstanding principal"),
                         ("box4", ["schedA.mortgage_refund"], "1098 box 4 refund of overpaid interest"), ("box5", ["schedA.mortgage_insurance"], "1098 box 5 mortgage insurance premiums"),
                         ("box6", ["schedA.mortgage_interest"], "1098 box 6 points paid on purchase of principal residence")]:
    writable_box(M, box, rules, desc)

anyMortgage = any_(gt(el("CollectionSize", D("/mortgageReports")), el("Int", "0")), gt(D("/mortgageInterestNotOn1098"), dollar(0)))
asked_if("/mortgageSpecialSituations", all_(inScope, anyMortgage), ["schedA.mortgage_limits"],
         "Do any of these apply: some mortgage money was used for something other than buying, building or substantially improving the home that secures it; you have mortgages on more than two homes; or someone other than your spouse is also liable for a mortgage?")
fact("/mortgagePrincipalTotal", csum(f"{M}/box2"), ["schedA.mortgage_limits"], "Total of 1098 box 2")
L = DD["mortgage_debt_limit"]
fact("/mortgageOverLimit", gt(D("/mortgagePrincipalTotal"), pick(L["value"], L["value_mfs"])), ["schedA.mortgage_limits"], "Mortgage balances over $750,000 ($375,000 MFS)")

A = "/scheduleA/line"
agi = D("/adjustedGrossIncome")
fact(A+"1", D("/medicalExpenses"), ["schedA.medical"], "Schedule A line 1")
fact(A+"3", mul(agi, rational(DD["medical_floor"]["rate"])), ["schedA.medical"], "Line 3: 7.5% of AGI")
fact(A+"4", rnd(greater(sub(D(A+"1"), D(A+"3")), dollar(0))), ["schedA.medical"], "Line 4: deductible medical")
fact(A+"5a", D("/stateLocalIncomeOrSalesTax"), ["schedA.salt_income_or_sales"], "Line 5a")
fact(A+"5d", add(D(A+"5a"), D("/realEstateTax"), D("/personalPropertyTax")), ["schedA.salt_cap"], "Line 5d")
S_ = DD["salt"]
asked_if("/hasExcludedForeignIncome", all_(inScope, gt(D(A+"5d"), pick(S_["floor"], S_["floor_mfs"]))), ["schedA.salt_foreign_exclusion"],
         "Did you file Form 2555 or Form 4563, or exclude income from Puerto Rico?")
W = "/saltWorksheet/line"
fact(W+"6", greater(sub(agi, pick(S_["threshold"], S_["threshold_mfs"])), dollar(0)), ["schedA.salt_cap"], "SALT worksheet line 6: income over the threshold (0 if not over)")
fact(W+"8", sub(dollar(S_["cap"]), mul(D(W+"6"), rational(S_["phase_rate"]))), ["schedA.salt_cap"], "Line 8: $40,400 minus 30% of the excess")
fact(W+"9", greater(D(W+"8"), dollar(S_["floor"])), ["schedA.salt_cap"], "Line 9: not below $10,000")
fact(A+"5e", switch((not_(D("/hasExcludedForeignIncome")), rnd(lesser(switch((mfs, mul(D(W+"9"), rational(0.5))), (TRUE, D(W+"9"))), D(A+"5d"))))),
     ["schedA.salt_cap", "schedA.salt_foreign_exclusion"], "Line 5e: deductible state and local taxes (incomplete until the Form 2555/4563 question is answered, when asked)")
fact(A+"7", D(A+"5e"), ["schedA.salt_cap"], "Line 7 (line 6 other taxes not encoded)")
fact(A+"8a", rnd(add(csum(f"{M}/box1"), csum(f"{M}/box6"))), ["schedA.mortgage_interest"], "Line 8a: 1098 interest and points")
fact(A+"8b", rnd(D("/mortgageInterestNotOn1098")), ["schedA.mortgage_interest"], "Line 8b")
fact(A+"8c", rnd(D("/pointsNotOn1098")), ["schedA.mortgage_interest"], "Line 8c")
if "mortgage_insurance" not in DD:   # 2025: line 8d "Reserved for future use"
    fact(A+"8d", dollar(0), ["schedA.mortgage_insurance"], "Line 8d: reserved; mortgage insurance premiums are not deductible this year")
    fact("/flags/mortgageInsuranceNotDeductible", gt(csum(f"{M}/box5"), dollar(0)), ["schedA.mortgage_insurance"],
         "A 1098 shows mortgage insurance premiums (box 5): not deductible this year, so they are left out")
else:
  MI = DD["mortgage_insurance"]
  fact("/mipWorksheet/line1", csum(f"{M}/box5"), ["schedA.mortgage_insurance"], "MIP worksheet line 1")
  fact("/mipWorksheet/line5", switch((lte(agi, pick(MI["start"], MI["start_mfs"])), dollar(0)),
                                   (TRUE, lesser(mul(switch((mfs, ceil_steps(sub(agi, dollar(MI["start_mfs"])), MI["step_mfs"])),
                                                                          (TRUE, ceil_steps(sub(agi, dollar(MI["start"])), MI["step"]))),
                                                     rational("1/10")), dollar(1)))),
     ["schedA.mortgage_insurance"], "MIP worksheet line 5: share lost (0 to 1), in $1,000 ($500 MFS) steps over $100,000 ($50,000 MFS)")
  fact(A+"8d", rnd(sub(D("/mipWorksheet/line1"), mul(D("/mipWorksheet/line1"), D("/mipWorksheet/line5")))), ["schedA.mortgage_insurance"], "Line 8d: deductible mortgage insurance premiums")
fact(A+"10", add(D(A+"8a"), D(A+"8b"), D(A+"8c"), D(A+"8d")), ["schedA.mortgage_interest"], "Line 10 (= line 8e; line 9 is a stop)")
asked_if("/giftsOfAppreciatedProperty", all_(inScope, gt(D("/noncashGifts"), dollar(0))), ["schedA.charity_limits"],
         "Was any noncash gift property that had gone up in value (for example stock or real estate held more than a year), or the use of property?")
if "charity_floor" in DD:
    fact(A+"15", rnd(greater(sub(add(D("/cashGifts"), D("/noncashGifts")), mul(agi, rational(DD["charity_floor"]["rate"]))), dollar(0))), ["schedA.charity_floor"],
         "Line 15: gifts above 0.5% of AGI (Charitable Contribution Limitation Worksheet)")
else:   # 2025: no floor; line 14 adds lines 11 through 13
    fact(A+"15", rnd(add(D("/cashGifts"), D("/noncashGifts"))), ["schedA.charity_floor"], "Line 15: gifts by cash or check plus other gifts (no floor this year)")
asked_if("/hasOtherItemizedDeductions", inScope, ["schedA.other_items"],
         "Do you have any of these to deduct: casualty or theft losses, foreign income taxes (as a deduction rather than a credit), or other Schedule A line 16-17 items? (Gambling losses are entered separately, as gamblingLosses.)")
IL = DD.get("itemized_limit")
fact("/itemizedWorksheet/line1", add(D(A+"4"), D(A+"7"), D(A+"10"), D(A+"15"), D("/scheduleA/gamblingLosses")), ["schedA.limit_top_bracket"] if IL else ["schedA.total"],
     "Itemized Deduction Worksheet line 1" if IL else "Schedule A lines 4, 7, 10, 15 and 17 (gambling losses) added")
fact("/taxableIncome", el("Dollar"), ["ti.line15"], "Form 1040 line 15 taxable income, if you want to type it. Leave blank and the tool figures it", kind="Writable")
QBI_TYPED_Q = ("Form 1040 line 13b: your qualified business income deduction from Form 8995-A (or Form 8995 with K-1, PTP, cooperative, "
              "aggregated or released-loss amounts). This tool figures Form 8995 only in the simple cases. Enter 0 if none")
if IL:   # above the top-bracket limit's start the itemized limit needs line 13b, so it is typed there (no cycle through Form 8995 line 11)
    asked_if("/qbiTypedTopBracket", all_(inScope, gt(agi, by5(IL)), D("/form8995/anySource")), ["s1a.qbi", "schedA.limit_top_bracket", "qbi.form8995_threshold"], QBI_TYPED_Q, typ="Dollar", default=dollar(0))
if IL:
  fact("/itemizedWorksheet/line6", switch((lte(agi, by5(IL)), dollar(0)), (TRUE, greater(sub(sub(agi, D("/form1040/line13a"), D("/qbiTypedTopBracket")), by5(IL)), dollar(0)))),
     ["schedA.limit_top_bracket"], "Line 6 (0 if not over)")
  fact(A+"18", rnd(sub(D("/itemizedWorksheet/line1"), mul(lesser(D("/itemizedWorksheet/line1"), D("/itemizedWorksheet/line6")), rational(IL["rate"])))),
       ["schedA.limit_top_bracket"], "Schedule A line 18: total itemized deductions")
else:   # 2025: no 5.4% trim for the top bracket
  fact(A+"18", rnd(D("/itemizedWorksheet/line1")), ["schedA.total"], "Schedule A line 18: total itemized deductions (lines 4, 7, 10, 15 and 17)")

if "nonitemizer_charity" not in DD:   # 2025: no line 12f
  fact("/line12fIfNotItemizing", dollar(0), ["std.choose"], "No charitable deduction for non-itemizers this year")
else:
 NC = DD["nonitemizer_charity"]
 NC_CAP = switch((D("/isFilingStatusMFJ"), dollar(NC["value_mfj"])), (TRUE, dollar(NC["value"])))
 asked_if("/cashGiftsEligibleForLine12f", all_(inScope, gt(D("/cashGifts"), dollar(0)), not_(D("/spouseItemizes")),
                                              lte(D(A+"18"), add(D("/standardDeduction"), lesser(D("/cashGifts"), NC_CAP)))), ["std.nonitemizer_charity"],
         "How much of your cash gifts went directly to charities (not to a donor-advised fund or a 509(a)(3) supporting organization)? Used only if you don't itemize", typ="Dollar", default=dollar(0))
 fact("/line12fIfNotItemizing", rnd(lesser(D("/cashGiftsEligibleForLine12f"), NC_CAP)),
     ["std.nonitemizer_charity"], "Line 12f if the filer takes the standard deduction")
fact("/itemizes", any_(D("/spouseItemizes"), gt(D(A+"18"), add(D("/standardDeduction"), D("/line12fIfNotItemizing")))), ["std.choose", "std.spouse_itemizes"],
     "Itemizing gives the bigger deduction (or is required)")
fact("/form1040/line12e", switch((D("/itemizes"), D(A+"18")), (TRUE, D("/standardDeduction"))), ["std.choose", "std.amount"], "Form 1040 line 12e: standard deduction or itemized deductions")
if Y25:
    fact("/form1040/line12f", dollar(0), ["ti.line15"], "No line 12f on the 2026 form (0)")
else:
    fact("/form1040/line12f", switch((D("/itemizes"), dollar(0)), (TRUE, D("/line12fIfNotItemizing"))), ["std.nonitemizer_charity"], "Form 1040 line 12f: charitable deduction for non-itemizers")
fact("/flags/mortgageInterestRefund", gt(csum(f"{M}/box4"), dollar(0)), ["schedA.mortgage_refund"], "A 1098 shows refunded interest: don't subtract it; it may be income on Schedule 1 line 8z")
fact("/flags/form8283", all_(D("/itemizes"), gt(D("/noncashGifts"), dollar(500))), ["schedA.charity_records"], "Noncash gifts over $500: attach Form 8283")

fact("/stops/dependentStandardDeduction", D("/canBeClaimedAsDependent"), ["std.dependent"], "Dependent's standard deduction worksheet not encoded")
fact("/stops/excludedForeignIncome", D("/hasExcludedForeignIncome"), ["schedA.salt_foreign_exclusion"], "SALT worksheet with excluded foreign or Puerto Rico income not encoded")
fact("/stops/mortgageLimit", any_(D("/mortgageSpecialSituations"), all_(inScope, D("/mortgageOverLimit"))), ["schedA.mortgage_limits"], "Mortgage interest may be limited; Pub. 936 worksheet not encoded")
fact("/stops/investmentInterest", all_(inScope, gt(D("/investmentInterest"), dollar(0))), ["schedA.investment_interest"], "Investment interest (Form 4952) not encoded")
fact("/stops/charityLimits", any_(D("/giftsOfAppreciatedProperty"), all_(inScope, gt(D("/charityCarryover"), dollar(0))),
                                  all_(inScope, gt(add(D("/cashGifts"), D("/noncashGifts")), dollar(0)), gt(add(D("/cashGifts"), D("/noncashGifts")), mul(agi, rational(0.30))))),
     ["schedA.charity_limits"], "Charitable gifts above the Pub. 526 limits, appreciated property, or carryovers: not encoded")
fact("/stops/otherItemizedDeductions", D("/hasOtherItemizedDeductions"), ["schedA.other_items"], "Casualty, gambling and other Schedule A items not encoded")
STOPS += ["dependentStandardDeduction", "excludedForeignIncome", "mortgageLimit", "investmentInterest", "charityLimits", "otherItemizedDeductions"]

# ---------- gambling and section 1256 contracts (layer 10: prediction markets and other wagers) ----------
CURRENT = "gambling"
GB, S56 = P["gambling"], P["section_1256"]
money_in("/gamblingWinnings", ["gamb.winnings_income", "gamb.no_netting"],
         "Gambling winnings for the year, in full: W-2G, sportsbooks, casinos, lotteries, fantasy sports, and prediction-market contracts only if you treat them as wagers. Don't subtract losses")
money_in("/gamblingLosses", ["gamb.loss_limit", "gamb.records"], "Gambling losses for the year (deductible only if you itemize)")
fact("/schedule1/line8b", rnd(D("/gamblingWinnings")), ["gamb.winnings_income", "gamb.no_netting"], "Schedule 1 line 8b: gambling winnings")
if GB["loss_rate"]["rate"] == 1:
    fact("/scheduleA/gamblingLosses", rnd(lesser(D("/gamblingLosses"), D("/gamblingWinnings"))), ["gamb.loss_limit"],
         "Schedule A line 17: gambling losses, only up to gambling winnings")
else:
    fact("/scheduleA/gamblingLosses", rnd(lesser(mul(D("/gamblingLosses"), rational(GB["loss_rate"]["rate"])), D("/gamblingWinnings"))), ["gamb.loss_limit"],
         "Schedule A line 17a: deductible gambling losses, the lesser of 90% of losses or winnings")
fact("/flags/gamblingLossesLostToStandardDeduction", all_(gt(D("/gamblingLosses"), dollar(0)), not_(D("/itemizes"))), ["gamb.loss_limit"],
     "You have gambling losses but take the standard deduction, so they reduce nothing: all of the winnings are taxed")
fact("/writableSection1256NetGain", el("Dollar"), ["s1256.sixty_forty", "s1256.definition"],
     "Form 6781 line 7: net gain or (loss) on section 1256 contracts for the year (negative for a loss), including contracts open at year end at their year-end value", kind="Writable")
fact("/form6781/line7", switch((complete(D("/writableSection1256NetGain")), D("/writableSection1256NetGain")), (TRUE, dollar(0))), ["s1256.sixty_forty"], "Form 6781 line 7 ($0 if blank)")
fact("/form6781/line8", mul(D("/form6781/line7"), rational(S56["short_rate"]["rate"])), ["s1256.sixty_forty"], "Form 6781 line 8: 40% of line 7, short-term")
fact("/form6781/line9", mul(D("/form6781/line7"), rational(S56["long_rate"]["rate"])), ["s1256.sixty_forty"], "Form 6781 line 9: 60% of line 7, long-term")
fact("/flags/section1256Disclosure", not_(eq(D("/form6781/line7"), dollar(0))), ["s1256.definition", "pm.disclosure"],
     "Form 6781 amounts entered: if these are prediction-market contracts, the section 1256 treatment is unsettled; consider Form 8275")


# ---------- tax: ordinary rates + QDCGT worksheet ----------
CURRENT = "tax"
def table_income(x):
    """Direct File's Tax Table method: rate schedule applied to the row midpoint below $100,000."""
    return switch((lte(x, dollar(0)), dollar(0)), (lt(x, dollar(5)), dollar(2.5)), (lt(x, dollar(15)), dollar(10)),
                  (lt(x, dollar(25)), dollar(20)),
                  (lt(x, dollar(3000)), add(el("StepwiseMultiply", el("Multiplicand", x), el("Rate", txt("Rational", "25/25"))), dollar(12.5))),
                  (lt(x, dollar(100000)), add(el("StepwiseMultiply", el("Multiplicand", x), el("Rate", txt("Rational", "50/50"))), dollar(25))),
                  (TRUE, x))
def schedule(x, rows):
    cases = []
    for i, r in enumerate(rows):
        body = add(dollar(float(r["base"])), mul(rational(r["rate"]), sub(x, dollar(r["floor"]))))
        if i + 1 < len(rows):
            cases.append((lte(x, dollar(rows[i + 1]["floor"])), body))
        else:
            cases.append((TRUE, body))
    return switch(*cases)
def tax_on(src_path, out_path, desc):
    mid = out_path + "TableIncome"
    fact(mid, table_income(D(src_path)), ["tax.ordinary_rates"], f"Income used to look up {desc} (Tax Table row midpoint under $100,000)")
    b = P["brackets"]
    fact(out_path, rnd(switch((status_is("mfj", "qss"), schedule(D(mid), b["mfj"])), (D("/isFilingStatusMFS"), schedule(D(mid), b["mfs"])),
                              (D("/isFilingStatusHOH"), schedule(D(mid), b["hoh"])), (TRUE, schedule(D(mid), b["single"])))),
         ["tax.ordinary_rates"], f"Tax on {desc}")

fact("/form1040/line14", add(D("/form1040/line12e"), D("/form1040/line12f"), D("/form1040/line13a"), D("/form1040/line13b")), ["ti.line15"], "Form 1040 line 14: lines 12e, 13a and 13b" if Y25 else "Form 1040 line 14: lines 12e, 12f, 13a and 13b")
fact("/form1040/line15", greater(sub(D("/adjustedGrossIncome"), D("/form1040/line14")), dollar(0)), ["ti.line15"], "Form 1040 line 15 taxable income, figured here")
fact("/taxableIncomeUsed", switch((complete(D("/form1040/line15")), D("/form1040/line15")), (TRUE, D("/taxableIncome"))), ["ti.line15"],
     "Taxable income used for the tax: figured here when it can be; a typed value is used only when line 15 can't be figured")
fact("/flags/taxableIncomeMismatch", all_(complete(D("/taxableIncome")), complete(D("/form1040/line15")),
                                          not_(eq(D("/taxableIncome"), D("/form1040/line15")))), ["ti.line15"], "The taxable income you typed differs from what the tool figures")
CG = P["capital_gains"]
def by_status(m):
    return switch((status_is("mfj", "qss"), dollar(m["mfj"])), (D("/isFilingStatusMFS"), dollar(m["mfs"])), (D("/isFilingStatusHOH"), dollar(m["hoh"])), (TRUE, dollar(m["single"])))
R = ["tax.qdcgt_worksheet"]
Q = "/qdcgt/line"
fact(Q+"1", D("/taxableIncomeUsed"), R, "QDCGT worksheet line 1: Form 1040 line 15")
fact(Q+"2", D("/form1040/line3a"), R, "Line 2: qualified dividends")
fact(Q+"3", switch((not_(D("/scheduleD/required")), D("/form1040/line7a")),
                   (all_(gt(D("/scheduleD/line15"), dollar(0)), gt(D("/scheduleD/line16"), dollar(0))), lesser(D("/scheduleD/line15"), D("/scheduleD/line16"))),
                   (TRUE, dollar(0))),
     R + ["schedD.qdcgt_line3"], "Line 3: Form 1040 line 7a without Schedule D; with Schedule D, the smaller of Schedule D line 15 or 16 (0 if either is a loss)")
fact(Q+"4", add(D(Q+"2"), D(Q+"3")), R, "Line 4")
fact(Q+"5", greater(sub(D(Q+"1"), D(Q+"4")), dollar(0)), R, "Line 5: ordinary part of taxable income")
fact(Q+"6", by_status(CG["zero_rate_max"]), R, "Line 6: top of the 0% bracket")
fact(Q+"7", lesser(D(Q+"1"), D(Q+"6")), R, "Line 7")
fact(Q+"8", lesser(D(Q+"5"), D(Q+"7")), R, "Line 8")
fact(Q+"9", sub(D(Q+"7"), D(Q+"8")), R, "Line 9: taxed at 0%")
fact(Q+"10", lesser(D(Q+"1"), D(Q+"4")), R, "Line 10")
fact(Q+"12", sub(D(Q+"10"), D(Q+"9")), R, "Line 12 (line 11 = line 9)")
fact(Q+"13", by_status(CG["fifteen_rate_max"]), R, "Line 13: top of the 15% bracket")
fact(Q+"14", lesser(D(Q+"1"), D(Q+"13")), R, "Line 14")
fact(Q+"15", add(D(Q+"5"), D(Q+"9")), R, "Line 15")
fact(Q+"16", greater(sub(D(Q+"14"), D(Q+"15")), dollar(0)), R, "Line 16")
fact(Q+"17", lesser(D(Q+"12"), D(Q+"16")), R, "Line 17: taxed at 15%")
fact(Q+"18", mul(D(Q+"17"), rational(0.15)), R, "Line 18")
fact(Q+"19", add(D(Q+"9"), D(Q+"17")), R, "Line 19")
fact(Q+"20", sub(D(Q+"10"), D(Q+"19")), R, "Line 20: taxed at 20%")
fact(Q+"21", mul(D(Q+"20"), rational(0.20)), R, "Line 21")
tax_on(Q+"5", Q+"22", "the ordinary part (worksheet line 22)")
fact(Q+"23", add(D(Q+"18"), D(Q+"21"), D(Q+"22")), R, "Line 23")
tax_on(Q+"1", Q+"24", "all taxable income at ordinary rates (worksheet line 24)")
fact(Q+"25", rnd(lesser(D(Q+"23"), D(Q+"24"))), R, "Line 25: tax on all taxable income")
fact("/qdcgt/applies", switch((not_(D("/scheduleD/required")), any_(gt(D("/form1040/line3a"), dollar(0)), gt(D("/form1040/line7a"), dollar(0)))),
                              (D("/scheduleD/bothGains"), not_(D("/scheduleD/needsTaxWorksheet"))),
                              (TRUE, gt(D("/form1040/line3a"), dollar(0)))),
     R + ["schedD.tax_worksheet"], "The QDCGT worksheet is used for line 16 (Schedule D lines 20 and 22 decide when Schedule D is filed)")
fact("/form1040/line16", switch((all_(not_(D("/stops/scheduleDTaxWorksheet")), D("/qdcgt/applies")), D(Q+"25")),
                                (not_(D("/stops/scheduleDTaxWorksheet")), D(Q+"24"))),
     R + ["tax.ordinary_rates", "schedD.tax_worksheet"], "Form 1040 line 16 tax (before Schedule 2 amounts); incomplete when the Schedule D Tax Worksheet is needed")
fact("/schedule3/line1", switch((all_(gt(D("/foreignTax/total"), dollar(0)), D("/foreignTax/withinLimit"), D("/foreignTax/otherConditionsConfirmed")),
                                 rnd(lesser(D("/foreignTax/total"), D("/form1040/line16")))), (gt(D("/foreignTax/total"), dollar(0)), dollar(0)), (TRUE, dollar(0))),
     ["foreignTax.no1116"], "Schedule 3 line 1 foreign tax credit without Form 1116 (ignores Schedule 2 line 1a AMT)")

# ---------- layer 12: Form 1099-MISC, Form 1099-K, HSAs (Form 8889 and Form 1099-SA) ----------
CURRENT = "otherForms"
HS = P["hsa"]
I = lambda n: el("Int", str(n))
cnt = lambda p: el("Count", D(p))
mfj = D("/isFilingStatusMFJ")
married = status_is("mfj", "mfs")
z = dollar(0)
anyItem = lambda p: gt(cnt(p), I(0))
WHO = (("You", lambda: not_(D("../isSpouse"))), ("Spouse", lambda: D("../isSpouse")))

# --- Form 1099-MISC ---
M = "/form1099Miscs/*"
fact("/form1099Miscs", el("Collection"), desc="One item per Form 1099-MISC", kind="Writable")
fact(f"{M}/payer", el("String"), desc="Payer name", kind="Writable")
asked_if(f"{M}/isSpouse", mfj, ["misc.business"], "Is this your spouse's 1099-MISC? (asked on joint returns)")
MISC_BOXES = [("box1", ["misc.rents_royalties"], "1099-MISC box 1 rents"), ("box2", ["misc.rents_royalties"], "1099-MISC box 2 royalties"),
              ("box3", ["misc.box3"], "1099-MISC box 3 other income"), ("box4", ["misc.box4"], "1099-MISC box 4 federal income tax withheld"),
              ("box5", ["misc.business"], "1099-MISC box 5 fishing boat proceeds"), ("box6", ["misc.business"], "1099-MISC box 6 medical and health care payments"),
              ("box8", ["misc.box8"], "1099-MISC box 8 substitute payments in lieu of dividends or interest"),
              ("box9", ["misc.other_boxes"], "1099-MISC box 9 crop insurance proceeds"), ("box10", ["misc.other_boxes"], "1099-MISC box 10 gross proceeds paid to an attorney"),
              ("box11", ["misc.other_boxes"], "1099-MISC box 11 fish purchased for resale"), ("box12", ["misc.box12"], "1099-MISC box 12 section 409A deferrals"),
              ("box15", ["misc.other_boxes"], "1099-MISC box 15 nonqualified deferred compensation")]
if not Y25:
    MISC_BOXES += [("box13a", ["misc.tips_overtime"], "1099-MISC box 13a cash tips (part of box 3)"), ("box14", ["misc.tips_overtime"], "1099-MISC box 14 qualified overtime (part of box 3)")]
for box, rules, desc in MISC_BOXES:
    writable_box(M, box, rules, desc)
asked_if(f"{M}/box3Business", gt(D("../box3"), z), ["misc.box3", "misc.business"],
         "Is box 3 pay from your own business or side work, done regularly to make money (so it goes on Schedule C line 1)? "
         "Answer no for prizes, awards, taxable damages, a deceased employee's pay to you as beneficiary, and other one-time income")
asked_if(f"{M}/box3PrizeOrAward", all_(gt(D("../box3"), z), complete(D("../box3Business")), not_(D("../box3Business"))), ["misc.prizes"],
         "Is box 3 a prize or award (a contest, raffle, drawing or game show)? Answer no for other income such as taxable damages")
fact(f"{M}/businessAmount", add(switch((D("../box3Business"), D("../box3")), (TRUE, z)), D("../box5"), D("../box6")), ["misc.business", "misc.box3"],
     "Business income on this 1099-MISC: box 3 when it is business income, plus boxes 5 and 6 (Schedule C line 1)")
fact(f"{M}/prizeAmount", switch((D("../box3Business"), z), (D("../box3PrizeOrAward"), D("../box3")), (TRUE, z)), ["misc.prizes"], "Box 3 prize or award (Schedule 1 line 8i)")
fact(f"{M}/otherAmount", add(switch((D("../box3Business"), z), (D("../box3PrizeOrAward"), z), (TRUE, D("../box3"))), D("../box8")), ["misc.box3", "misc.box8", "s1.line8z"],
     "Box 3 other income plus box 8 substitute payments (Schedule 1 line 8z)")
fact(f"{M}/rentsRoyalties", gt(add(D("../box1"), D("../box2")), z), ["misc.rents_royalties"], "Box 1 or 2 has an amount")
fact(f"{M}/otherBoxes", gt(add(D("../box9"), D("../box10"), D("../box11"), D("../box15")), z), ["misc.other_boxes"], "Box 9, 10, 11 or 15 has an amount")
fact(f"{M}/box12Only", all_(gt(D("../box12"), z), eq(D("../box15"), z)), ["misc.box12"], "Box 12 deferrals with nothing in box 15")

# --- Form 1099-K ---
K = "/form1099Ks/*"
fact("/form1099Ks", el("Collection"), desc="One item per Form 1099-K", kind="Writable")
fact(f"{K}/filer", el("String"), desc="Filer name (the payment app, card processor or marketplace)", kind="Writable")
asked_if(f"{K}/isSpouse", mfj, ["k.business"], "Is this your spouse's 1099-K? (asked on joint returns)")
for box, rules, desc in [("box1a", ["k.box1a"], "1099-K box 1a gross amount of payments"), ("box4", ["k.box4"], "1099-K box 4 federal income tax withheld")] + \
        ([] if Y25 else [("box1c", ["k.tips"], "1099-K box 1c cash tips (part of box 1a)")]):
    writable_box(K, box, rules, desc)
asked_if(f"{K}/allBusiness", gt(D("../box1a"), z), ["k.box1a", "k.business"],
         "Is all of box 1a payment to your business: goods you sell or services you provide regularly to make money? Answer no if any of it was personal: "
         "money from friends or family, splitting bills, reimbursements, or selling your own used things. If no, enter how box 1a splits (errorPart, personalLossPart, personalGainPart, otherPart); whatever is left is business income")
for box, rules, desc in [("errorPart", ["k.schedule1_entry"], "Part of box 1a that was never income: gifts, reimbursements, splitting a bill, or sent to you by mistake"),
                         ("personalLossPart", ["k.schedule1_entry"], "Part of box 1a from selling your own personal things for less than you paid (a used couch, old clothes)"),
                         ("personalGainPart", ["k.personal_gain"], "Part of box 1a from selling your own personal things for more than you paid (a capital gain)"),
                         ("otherPart", ["k.other"], "Part of box 1a that is other income: renting out property, a hobby, or anything not listed above")]:
    writable_box(K, box, rules, desc)
parts = add(D("../errorPart"), D("../personalLossPart"), D("../personalGainPart"), D("../otherPart"))
fact(f"{K}/partsTotal", parts, ["k.box1a"], "Personal and other parts of box 1a")
fact(f"{K}/businessAmount", switch((D("../allBusiness"), D("../box1a")), (eq(D("../partsTotal"), z), z), (TRUE, greater(sub(D("../box1a"), D("../partsTotal")), z))), ["k.business"],
     "Business part of box 1a (Schedule C line 1): all of it, or what's left after the personal and other parts")
fact(f"{K}/schedule1Entry", switch((D("../allBusiness"), z), (TRUE, add(D("../errorPart"), D("../personalLossPart")))), ["k.schedule1_entry"],
     "Amount for the entry space at the top of Schedule 1: payments in error and personal items sold at a loss")
fact(f"{K}/splitMissing", all_(complete(D("../allBusiness")), not_(D("../allBusiness")), eq(D("../partsTotal"), z)), ["k.box1a"], "Not all business, but no split entered")
fact(f"{K}/splitConflict", any_(all_(D("../allBusiness"), gt(D("../partsTotal"), z)), gt(D("../partsTotal"), D("../box1a"))), ["k.box1a"],
     "Parts entered although all business, or parts add up to more than box 1a")
asked_if(f"{K}/gainSalesEntered", all_(complete(D("../allBusiness")), not_(D("../allBusiness")), gt(D("../personalGainPart"), z)), ["k.personal_gain"],
         "Have you entered each personal item sold at a gain as a sale (sales, Form 8949 box C or F, with what you paid for it)? The gain is taxed there, not as 1099-K income")
fact(f"{K}/gainSalesMissing", all_(complete(D("../allBusiness")), not_(D("../allBusiness")), gt(D("../personalGainPart"), z), not_(D("../gainSalesEntered"))),
     ["k.personal_gain"], "Personal gain sales not entered")
fact(f"{K}/otherIncome", all_(not_(D("../allBusiness")), gt(D("../otherPart"), z)), ["k.other"], "Other (non-business, non-personal) income on this 1099-K")
fact("/schedule1/form1099KEntry", rnd(csum(f"{K}/schedule1Entry")), ["k.schedule1_entry"],
     "Schedule 1, entry space above Part I: 1099-K amounts in error or for personal items sold at a loss (not added to income)")

# business receipts reported on 1099-MISC and 1099-K, per person, checked against Schedule C line 1 (with the 1099-NECs)
for who, own in WHO:
    fact(f"{M}/business{who}", switch((own(), D("../businessAmount")), (TRUE, z)), ["misc.business"], f"Business amount if {who.lower()}r 1099-MISC")
    fact(f"{K}/business{who}", switch((own(), D("../businessAmount")), (TRUE, z)), ["k.business"], f"Business amount if {who.lower()}r 1099-K")

# --- HSAs: Form 1099-SA and Form 8889 (one per person) ---
SA = "/form1099Sas/*"
fact("/form1099Sas", el("Collection"), desc="One item per Form 1099-SA", kind="Writable")
fact(f"{SA}/payer", el("String"), desc="Payer (trustee) name", kind="Writable")
asked_if(f"{SA}/isSpouse", mfj, ["hsa.distributions"], "Is this your spouse's 1099-SA? (asked on joint returns)")
writable_box(SA, "box1", ["hsa.distributions"], "1099-SA box 1 gross distribution")
writable_box(SA, "box2", ["hsa.sa_codes"], "1099-SA box 2 earnings on excess contributions")
for c in ("1", "2", "3", "4", "5", "6"):
    fact(f"{SA}/code{c}", el("Boolean"), ["hsa.sa_codes"], f"Box 3 distribution code {c}", kind="Writable")
fact(f"{SA}/archerOrMa", el("Boolean"), ["hsa.archer"], "Box 5: the account is an Archer MSA or Medicare Advantage MSA, not an HSA", kind="Writable")
fact(f"{SA}/excessReturned", switch((D("../code2"), D("../box1")), (TRUE, z)), ["hsa.sa_codes"], "Code 2: excess contributions taken out (line 14b)")
fact(f"{SA}/excessEarnings", switch((D("../code2"), D("../box2")), (TRUE, z)), ["hsa.sa_codes", "s1.line8z"], "Code 2: earnings on the excess, taxable as other income (Schedule 1 line 8z)")
fact(f"{SA}/notEncoded", any_(D("../code4"), D("../code5"), D("../archerOrMa")), ["hsa.sa_codes", "hsa.archer"], "Code 4 or 5, or an Archer/MA MSA")
for who, own in WHO:
    fact(f"{SA}/box1{who}", switch((own(), D("../box1")), (TRUE, z)), ["hsa.distributions"], f"Box 1 if {who.lower()}rs")
    fact(f"{SA}/excessReturned{who}", switch((own(), D("../excessReturned")), (TRUE, z)), ["hsa.sa_codes"], f"Code 2 amount if {who.lower()}rs")
    fact(f"/w2s/*/box12W{who}", switch((own(), D("../box12W")), (TRUE, z)), ["hsa.employer"], f"W-2 box 12 code W if {who.lower()}rs")
    fact(f"/hsaEmployer{who}", csum(f"/w2s/*/box12W{who}"), ["hsa.employer"], f"Employer HSA contributions, W-2 box 12 code W ({who.lower()})")
    fact(f"/hsaDistributions{who}", csum(f"{SA}/box1{who}"), ["hsa.distributions"], f"1099-SA box 1 total ({who.lower()})")
    fact(f"/hsaExcessReturned{who}", csum(f"{SA}/excessReturned{who}"), ["hsa.sa_codes"], f"1099-SA code 2 total ({who.lower()})")

H = "/hsas/*"
fact("/hsas", el("Collection"), ["hsa.form"], "One item per person with an HSA (all of that person's HSAs together)", kind="Writable")
asked_if(f"{H}/isSpouse", mfj, ["hsa.form"], "Is this your spouse's HSA? (asked on joint returns; each spouse files a separate Form 8889)")
for box, rules, desc in [("contributions", ["hsa.line2"], "Line 2: HSA contributions you (or anyone but your employer) made for the year, including ones made by the April filing deadline. "
                                                          "Not employer or pre-tax payroll contributions (W-2 box 12 code W), not rollovers"),
                         ("rolledOver", ["hsa.distributions"], "Line 14b: HSA payouts rolled over to another HSA"),
                         ("fundingDistribution", ["hsa.funding"], "Line 10: IRA money moved directly into the HSA (qualified HSA funding distribution)"),
                         ("archerMsaContributions", ["hsa.archer"], "Line 4: Archer MSA contributions (Form 8853)")]:
    writable_box(H, box, rules, desc)
fact(f"{H}/line9", switch((D("../isSpouse"), D("/hsaEmployerSpouse")), (TRUE, D("/hsaEmployerYou"))), ["hsa.employer"], "Line 9: employer contributions (W-2 box 12 code W)")
fact(f"{H}/line14a", switch((D("../isSpouse"), D("/hsaDistributionsSpouse")), (TRUE, D("/hsaDistributionsYou"))), ["hsa.distributions"], "Line 14a: total HSA distributions (1099-SA box 1)")
contrib = any_(gt(D("../contributions"), z), gt(D("../line9"), z), gt(D("../fundingDistribution"), z))
fact(f"{H}/hasContributions", contrib, ["hsa.line2", "hsa.employer"], "Any contributions to this person's HSA for the year")
has_c = D("../hasContributions")
asked_if(f"{H}/monthsSelfOnly", has_c, ["hsa.eligible", "hsa.limit"],
         "Line 3: in how many months (0-12) were you an eligible individual on the 1st of the month with self-only HDHP coverage? Eligible means covered by a high-deductible "
         "health plan, no other health coverage, not enrolled in Medicare, and not someone's dependent", typ="Int", default=I(0))
asked_if(f"{H}/monthsFamily", has_c, ["hsa.eligible", "hsa.limit"],
         "Line 3: in how many months (0-12) were you an eligible individual on the 1st of the month with family HDHP coverage (your plan or your spouse's covering more than one person)?",
         typ="Int", default=I(0))
mS, mF = D("../monthsSelfOnly"), D("../monthsFamily")
fact(f"{H}/monthsEligible", add(mS, mF), ["hsa.limit"], "Months eligible, either coverage")
mT = D("../monthsEligible")
partial = all_(gt(mT, I(0)), lt(mT, I(12)))
asked_if(f"{H}/eligibleOnDecember1", all_(has_c, complete(mT), partial), ["hsa.last_month"],
         "Were you an eligible individual on December 1 (the first day of the last month of the year)?", default=eq(mT, I(12)))
asked_if(f"{H}/familyOnDecember1", all_(has_c, D("../eligibleOnDecember1"), gt(mS, I(0)), gt(mF, I(0))), ["hsa.limit", "hsa.last_month"],
         "Was your HDHP coverage on December 1 family coverage (not self-only)?", default=gt(mF, I(0)))
asked_if(f"{H}/useLastMonthRule", all_(has_c, D("../eligibleOnDecember1"), lt(mT, I(12))), ["hsa.last_month"],
         "Do you use the last-month rule: treat yourself as eligible all year with your December coverage? It raises the limit, but if you stop being eligible before "
         "the end of next year (other than by death or disability), the extra becomes income with a 10% additional tax", default=FALSE)
asked_if(f"{H}/age55OrOlder", has_c, ["hsa.catch_up"], "Were you 55 or older at the end of the year?")
c55 = D("../age55OrOlder")
CU = dollar(HS["catch_up"]["value"])
fact(f"{H}/selfMonthAmount", add(dollar(HS["limit"]["self_only"]), switch((c55, CU), (TRUE, z))), ["hsa.limit", "hsa.catch_up"],
     "Worksheet amount for a self-only month: $4,400, or $5,400 if 55 or older")
fact(f"{H}/familyMonthAmount", add(dollar(HS["limit"]["family"]), switch((all_(c55, not_(married)), CU), (TRUE, z))), ["hsa.limit", "hsa.catch_up"],
     "Worksheet amount for a family month: $8,750, or $9,750 if unmarried and 55 or older")
sA, fA = D("../selfMonthAmount"), D("../familyMonthAmount")
fact(f"{H}/worksheet", mul(add(mul(mS, sA), mul(mF, fA)), rational("1/12")), ["hsa.limit"], "Line 3 Limitation Chart and Worksheet: total for all months divided by 12")
fact(f"{H}/decemberAmount", switch((D("../familyOnDecember1"), fA), (TRUE, sA)), ["hsa.limit", "hsa.last_month"], "Full-year limit for the December coverage")
fact(f"{H}/line1Family", any_(all_(D("../eligibleOnDecember1"), D("../familyOnDecember1")), all_(not_(D("../eligibleOnDecember1")), gt(mF, mS))), ["hsa.limit"],
     "Line 1: family box (December 1 coverage, or the longer one)")
fact(f"{H}/line3", switch((not_(has_c), z),
                          (all_(eq(mT, I(12)), any_(eq(mS, I(0)), eq(mF, I(0)))), D("../decemberAmount")),
                          (eq(mT, I(12)), greater(D("../worksheet"), D("../decemberAmount"))),
                          (D("../useLastMonthRule"), D("../decemberAmount")),
                          (TRUE, D("../worksheet"))), ["hsa.limit", "hsa.last_month", "hsa.catch_up"],
     "Line 3: full limit if eligible all year with the same coverage; the greater of the worksheet and the December limit if coverage changed; "
     "the December limit under the last-month rule; otherwise the worksheet")
fact(f"{H}/line5", greater(sub(D("../line3"), D("../archerMsaContributions")), z), ["hsa.limit"], "Line 5: line 3 minus line 4")
famAll = any_(eq(mF, I(12)), all_(D("../useLastMonthRule"), D("../familyOnDecember1")))
asked_if(f"{H}/spouseHasSeparateHsa", all_(has_c, married, gt(mF, I(0))), ["hsa.spouses"],
         "You are married and had family coverage. Does your spouse have their own HSA? (Then the family limit is split between you)", default=FALSE)
fact(f"{H}/writableFamilyLimitShare", el("Dollar"), ["hsa.spouses"],
     "Line 6: your share of the family limit on line 5, if you and your spouse agreed on something other than half", kind="Writable")
fact(f"{H}/line6", switch((not_(D("../spouseHasSeparateHsa")), D("../line5")),
                          (complete(D("../writableFamilyLimitShare")), lesser(D("../writableFamilyLimitShare"), D("../line5"))),
                          (TRUE, mul(D("../line5"), rational("1/2")))), ["hsa.spouses"],
     "Line 6: line 5, or your share of it when your spouse has a separate HSA (half unless you agreed otherwise)")
fact(f"{H}/line7", switch((not_(all_(married, c55)), z),
                          (D("../useLastMonthRule"), switch((D("../familyOnDecember1"), CU), (TRUE, z))),
                          (TRUE, mul(mul(mF, CU), rational("1/12")))), ["hsa.catch_up"],
     "Line 7: if married and 55 or older, $1,000 x months with family coverage / 12")
fact(f"{H}/line8", add(D("../line6"), D("../line7")), ["hsa.limit"], "Line 8: lines 6 and 7")
fact(f"{H}/line11", add(D("../line9"), D("../fundingDistribution")), ["hsa.employer", "hsa.funding"], "Line 11: lines 9 and 10")
fact(f"{H}/line12", greater(sub(D("../line8"), D("../line11")), z), ["hsa.deduction"], "Line 12: line 8 minus line 11, not below 0")
fact(f"{H}/line13", lesser(D("../contributions"), D("../line12")), ["hsa.deduction"], "Line 13: HSA deduction, the smaller of line 2 and line 12")
asked_if(f"{H}/employerTimingIssue", gt(D("../line9"), z), ["hsa.employer"],
         "Does W-2 box 12 code W include employer HSA money for last year, or will your employer put in money for this year after December 31? "
         "(Then the Employer Contribution Worksheet changes line 9)", default=FALSE)
fact(f"{H}/excess", greater(sub(D("../contributions"), D("../line13")), z), ["hsa.excess"], "Line 2 minus line 13: contributions over the limit")
asked_if(f"{H}/excessWithdrawn", gt(D("../excess"), z), ["hsa.excess"],
         "Your contributions are over the limit. Did you (or will you) take the excess and its earnings out of the HSA by the filing deadline, including extensions? "
         "Then there is no 6% excise tax; the earnings are income in the year you take them out", default=FALSE)
fact(f"{H}/excessEmployer", gt(D("../line9"), greater(sub(D("../line8"), D("../fundingDistribution")), z)), ["hsa.excess"], "Employer contributions over the limit")
asked_if(f"{H}/testingPeriodFailure", TRUE, ["hsa.part3"],
         "Did you stop being an eligible individual this year during a testing period: after using the last-month rule for last year, or within 12 months "
         "after moving IRA money into your HSA? (Form 8889 Part III)", default=FALSE)
# Part II
fact(f"{H}/line14b", add(D("../rolledOver"), switch((D("../isSpouse"), D("/hsaExcessReturnedSpouse")), (TRUE, D("/hsaExcessReturnedYou")))), ["hsa.distributions", "hsa.sa_codes"],
     "Line 14b: rollovers, plus excess contributions taken out (1099-SA code 2)")
fact(f"{H}/line14c", greater(sub(D("../line14a"), D("../line14b")), z), ["hsa.distributions"], "Line 14c: line 14a minus line 14b")
asked_if(f"{H}/qualifiedMedicalExpenses", gt(D("../line14c"), z), ["hsa.distributions"],
         "Line 15: how much of the HSA payouts on line 14c paid qualified medical expenses (for you, your spouse or dependents) that insurance didn't reimburse "
         "and that you had after the HSA was opened? You can't also deduct these on Schedule A", typ="Dollar", default=z)
fact(f"{H}/line16", greater(sub(D("../line14c"), D("../qualifiedMedicalExpenses")), z), ["hsa.distributions"], "Line 16: taxable HSA distributions")
asked_if(f"{H}/exceptedAmount", gt(D("../line16"), z), ["hsa.additional_tax"],
         "Line 17a: how much of the taxable HSA payouts (line 16) was paid after you turned 65, became disabled, or died? Enter 0 if none", typ="Dollar", default=z)
fact(f"{H}/line17a", gt(D("../exceptedAmount"), z), ["hsa.additional_tax"], "Line 17a: an exception applies to some of line 16")
fact(f"{H}/line17b", mul(greater(sub(D("../line16"), D("../exceptedAmount")), z), rational(HS["additional_tax_rate"]["rate"])), ["hsa.additional_tax"],
     "Line 17b: 20% of line 16 not covered by an exception")
fact(f"{H}/needsForm", any_(D("../hasContributions"), gt(D("../line14a"), z)), ["hsa.form"], "This person must file Form 8889")
for who, own in WHO:
    fact(f"{H}/owned{who}", own(), ["hsa.form"], f"HSA of {who.lower()}")
    fact(f"/hsaCount{who}", el("Count", D(f"{H}/owned{who}")), ["hsa.form"], f"Number of HSA items for {who.lower()}")
    fact(f"/hsaMissing{who}", all_(eq(D(f"/hsaCount{who}"), I(0)), any_(gt(D(f"/hsaEmployer{who}"), z), gt(D(f"/hsaDistributions{who}"), z))), ["hsa.form"],
         f"W-2 code W or a 1099-SA for {who.lower()} with no HSA entered")
fact(f"{H}/catchUpCoverageChange", all_(married, c55, gt(mS, I(0)), gt(mF, I(0))), ["hsa.catch_up"], "Married, 55 or older, both coverages during the year")
fact(f"{H}/familySplitPartYear", all_(D("../spouseHasSeparateHsa"), not_(famAll)), ["hsa.spouses"], "Family limit split for only part of the year")
fact(f"{H}/excessNotWithdrawn", all_(gt(D("../excess"), z), not_(D("../excessWithdrawn"))), ["hsa.excess"], "Excess contribution left in the HSA")
fact(f"{H}/monthsInvalid", any_(gt(mT, I(12)), lt(mS, I(0)), lt(mF, I(0))), ["hsa.limit"], "Months add up to more than 12")

fact("/schedule1/line8f", rnd(csum(f"{H}/line16")), ["hsa.distributions"], "Schedule 1 line 8f: taxable HSA distributions (Form 8889 line 16; Part III is a stop)")
fact("/schedule1/line8i", rnd(csum(f"{M}/prizeAmount")), ["misc.prizes"], "Schedule 1 line 8i: prizes and awards from 1099-MISC box 3")
fact("/schedule1/line8z", rnd(add(csum(f"{M}/otherAmount"), csum(f"{SA}/excessEarnings"))), ["s1.line8z", "misc.box3", "misc.box8", "hsa.sa_codes"],
     "Schedule 1 line 8z: other income from 1099-MISC boxes 3 and 8, and earnings on excess HSA contributions taken out")
fact("/schedule1/line13", rnd(csum(f"{H}/line13")), ["hsa.deduction"], "Schedule 1 line 13: HSA deduction (Form 8889 line 13, both spouses)")
fact("/schedule2/line13c", rnd(csum(f"{H}/line17b")), ["hsa.additional_tax"], "Schedule 2 line 13c: additional 20% tax on HSA distributions")

some = lambda p: gt(cnt(p), I(0))
for name, cond, rules, desc in [
    ("miscRentsRoyalties", all_(some(f"{M}/rentsRoyalties"), eq(el("CollectionSize", D("/rentals")), I(0))), ["misc.rents_royalties", "se1.part1"], "1099-MISC box 1 rents or box 2 royalties with no rentals entered: enter each property or royalty under rentals (Schedule E)"),
    ("miscOtherBoxes", some(f"{M}/otherBoxes"), ["misc.other_boxes"],
     "1099-MISC box 9 (crop insurance), 10 (attorney proceeds), 11 (fish for resale) or 15 (nonqualified deferred compensation): not encoded"),
    *([] if Y25 else [("miscTipsOvertime", gt(add(csum(f"{M}/box13a"), csum(f"{M}/box14")), z), ["misc.tips_overtime"],
                       "Tips or overtime on a 1099-MISC (boxes 13a, 14): the Schedule 1-A deduction for these is not encoded"),
                      ("form1099KTips", gt(csum(f"{K}/box1c"), z), ["k.tips"], "Tips on a 1099-K (box 1c): the Schedule 1-A deduction for these is not encoded")]),
    ("form1099KSplitMissing", some(f"{K}/splitMissing"), ["k.box1a"],
     "A 1099-K is not all business, but no split was entered: give errorPart, personalLossPart, personalGainPart or otherPart"),
    ("form1099KSplitConflict", some(f"{K}/splitConflict"), ["k.box1a"], "A 1099-K split adds up to more than box 1a, or a split was given although the answer was all business"),
    ("form1099KGainSales", some(f"{K}/gainSalesMissing"), ["k.personal_gain"], "Personal items sold at a gain on a 1099-K: enter each as a sale (Form 8949) first"),
    ("form1099KOtherIncome", some(f"{K}/otherIncome"), ["k.other"], "1099-K income that is rental, hobby or other non-business income: not encoded"),
    ("hsaArcherOrSpecialCode", any_(some(f"{SA}/notEncoded"), gt(csum(f"{H}/archerMsaContributions"), z)), ["hsa.archer", "hsa.sa_codes"],
     "Archer MSA or Medicare Advantage MSA, or a 1099-SA with code 4 (death, not your spouse) or 5 (prohibited transaction): not encoded"),
    ("hsaMissing", any_(D("/hsaMissingYou"), D("/hsaMissingSpouse")), ["hsa.form"],
     "W-2 box 12 code W or a 1099-SA for a person with no HSA entered: add an item to hsa for that person"),
    ("hsaDuplicate", any_(gt(D("/hsaCountYou"), I(1)), gt(D("/hsaCountSpouse"), I(1))), ["hsa.form"], "More than one HSA item for one person: combine them (one Form 8889 per person)"),
    ("hsaMonthsInvalid", some(f"{H}/monthsInvalid"), ["hsa.limit"], "HSA months add up to more than 12"),
    ("hsaEmployerTiming", some(f"{H}/employerTimingIssue"), ["hsa.employer"], "Employer HSA money for another year: the Employer Contribution Worksheet is not encoded"),
    ("hsaFundingDistribution", gt(csum(f"{H}/fundingDistribution"), z), ["hsa.funding"], "IRA-to-HSA funding distribution (line 10): not encoded"),
    ("hsaExcess", some(f"{H}/excessEmployer"), ["hsa.excess"],
     "Employer HSA contributions over the limit: the excess goes in income (W-2 box 1 correction), not encoded"),
    ("hsaFamilySplitPartYear", some(f"{H}/familySplitPartYear"), ["hsa.spouses"], "Family HSA limit split between spouses for part of the year: not encoded"),
    ("hsaCatchUpCoverageChange", some(f"{H}/catchUpCoverageChange"), ["hsa.catch_up"], "Married, 55 or older, with both self-only and family coverage during the year: not encoded"),
    ("hsaTestingPeriod", some(f"{H}/testingPeriodFailure"), ["hsa.part3"], "Failed an HSA testing period: Form 8889 Part III is not encoded"),
]:
    fact(f"/stops/{name}", cond, rules, desc)
    STOPS.append(name)
fact("/flags/miscBox12", some(f"{M}/box12Only"), ["misc.box12"], "1099-MISC box 12 deferrals with nothing in box 15: not income this year")
fact("/flags/form1099KEntry", gt(D("/schedule1/form1099KEntry"), z), ["k.schedule1_entry"],
     "Write the 1099-K amount in error or for personal items sold at a loss in the entry space at the top of Schedule 1 (it is not income)")
fact(f"{H}/reliesOnLastMonthRule", any_(D("../useLastMonthRule"), all_(eq(mT, I(12)), gt(mS, I(0)), gt(mF, I(0)), gt(D("../decemberAmount"), D("../worksheet")))),
     ["hsa.last_month", "hsa.limit"], "The limit uses December's coverage for the whole year (last-month rule or a coverage change)")
fact("/flags/hsaLastMonthRule", some(f"{H}/reliesOnLastMonthRule"), ["hsa.last_month"],
     "You used the HSA last-month rule: stay eligible through December 31 of next year, or the extra becomes income plus a 10% tax")
fact("/flags/hsaExcessWithdrawn", some(f"{H}/excessWithdrawn"), ["hsa.excess"],
     "Take the HSA excess and its earnings out by the filing deadline; the earnings are income in the year you take them out")
fact("/flags/hsaMedicalNotOnScheduleA", gt(csum(f"{H}/qualifiedMedicalExpenses"), z), ["hsa.distributions"],
     "Medical expenses paid from the HSA (Form 8889 line 15) can't also go on Schedule A")

# ---------- QBI deduction: Form 8995 (layer 13) ----------
CURRENT = "qbi"
QB = P["qbi"]; QT = QB["threshold"]; QRATE = rational(QB["component_rate"]["rate"])
F95 = "/form8995/line"
z = dollar(0)
fact("/form8995/threshold", switch((D("/isFilingStatusMFJ"), dollar(QT["mfj"])), (D("/isFilingStatusMFS"), dollar(QT["mfs"])), (TRUE, dollar(QT["other"]))),
     ["qbi.form8995_threshold"], "Form 8995 threshold for taxable income before the QBI deduction (QSS and HOH use the single amount)")
fact(F95 + "11", sub(D("/adjustedGrossIncome"), add(D("/form1040/line12e"), D("/form1040/line12f"), D("/form1040/line13a"))), ["qbi.line11"],
     "Line 11: taxable income before the QBI deduction (Form 1040 line 11a minus lines 12e, 12f and 13a)")
fact(f"{B}/qbiRow", not_(eq(D("../line31"), z)), ["qbi.line1"], "This Schedule C has a profit or loss for Form 8995 line 1")
fact("/form8995/hasBusiness", some(f"{B}/qbiRow"), ["qbi.line1"], "A Schedule C with a profit or loss")
fact("/form8995/anySource", any_(D("/form8995/hasBusiness"), gt(D("/form8995/qualifiedReitDividends"), z), D("/hasOtherIncomeOrAdjustments")), ["qbi.not_wages"],
     "Something that could be QBI: a Schedule C, section 199A dividends, or other income (K-1s and the like). Wages and interest alone are never QBI")
fact("/form8995/base", all_(D("/deductionsInScope"), lte(D(F95 + "11"), D("/form8995/threshold"))) if Y25 else
     all_(D("/deductionsInScope"), lte(agi, by5(IL)), lte(D(F95 + "11"), D("/form8995/threshold"))),
     ["qbi.form8995_threshold"], "Taxable income before the QBI deduction is at or below the Form 8995 threshold")
asked_if("/qbiOtherSources", all_(D("/form8995/base"), any_(D("/hasOtherIncomeOrAdjustments"), D("/form8995/hasBusiness"))),
         ["qbi.pass_through_k1", "qbi.coop_patron", "qbi.aggregation", "qbi.suspended_losses"],
         "QBI deduction: do any of these apply? Income or loss from a Schedule K-1 (partnership, S corporation, estate or trust), publicly traded "
         "partnership income, rental real estate or a farm run as a business, qualified payments from a cooperative (Form 1099-PATR), businesses "
         "you aggregate, or a business loss from an earlier year allowed this year (at-risk, passive or excess business loss)")
fact("/form8995Computed", all_(D("/form8995/base"), not_(D("/qbiOtherSources"))), ["qbi.form8995_threshold", "qbi.pass_through_k1"],
     "This tool figures Form 8995 (otherwise line 13b is typed)")
comp = D("/form8995Computed")
reitAny = gt(D("/form8995/qualifiedReitDividends"), z)
asked_if("/qbiHasCarryforward", all_(comp, any_(D("/form8995/hasBusiness"), reitAny)), ["qbi.line3", "qbi.line7"],
         f"Did your {'2024' if Y25 else '2025'} Form 8995 show a qualified business loss carryforward (line 16) or a REIT/PTP loss carryforward (line 17)? "
         "(Form 8995-A: lines 39 and 40.)")
asked_if("/qbiLossCarryforward", D("/qbiHasCarryforward"), ["qbi.line3"],
         "Last year's qualified business loss carryforward (Form 8995 line 16 or Form 8995-A line 39), as a positive number. 0 if none", typ="Dollar", default=z)
asked_if("/qbiReitLossCarryforward", D("/qbiHasCarryforward"), ["qbi.line7"],
         "Last year's REIT dividends and PTP loss carryforward (Form 8995 line 17 or Form 8995-A line 40), as a positive number. 0 if none", typ="Dollar", default=z)
asked_if(f"{B}/qbiOtherAdjustments", all_(comp, D("/hasOtherIncomeOrAdjustments"), gt(D("../line31"), z)), ["qbi.reductions"],
         "QBI: the part of your self-employed health insurance deduction and SEP, SIMPLE or solo 401(k) contributions (Schedule 1 lines 16 and 17) "
         "that comes from this business. 0 if none", typ="Dollar", default=z)
asked_if(f"{DIV}/box5HeldOver45Days", all_(comp, gt(D("../box5"), z)), ["qbi.line6_reit", "div.box5.sec199a"],
         "Did you hold the shares paying this form's box 5 (section 199A) dividends for more than 45 days? If only some did, enter the form twice, split")
fact(f"{DIV}/qualifiedReit", switch((D("../box5HeldOver45Days"), D("../box5")), (TRUE, z)), ["qbi.line6_reit"], "Box 5 if held more than 45 days")
fact(F95 + "2", sub(sub(D("/schedule1/line3"), D("/schedule1/line15")), rnd(csum(f"{B}/qbiOtherAdjustments"))), ["qbi.line2", "qbi.line1", "qbi.reductions"],
     "Line 2: Schedule C profits and losses less the SE tax deduction and the health insurance and retirement amounts for them")
fact(F95 + "3", sub(z, D("/qbiLossCarryforward")), ["qbi.line3"], "Line 3: last year's QBI loss carryforward (negative)")
fact(F95 + "4", greater(add(D(F95 + "2"), D(F95 + "3")), z), ["qbi.line4"], "Line 4")
fact(F95 + "5", rnd(mul(D(F95 + "4"), QRATE)), ["qbi.line5"], "Line 5: 20% of line 4")
fact(F95 + "6", rnd(csum(f"{DIV}/qualifiedReit")), ["qbi.line6_reit"], "Line 6: qualified REIT dividends (1099-DIV box 5, held more than 45 days)")
fact(F95 + "7", sub(z, D("/qbiReitLossCarryforward")), ["qbi.line7"], "Line 7: last year's REIT/PTP loss carryforward (negative)")
fact(F95 + "8", greater(add(D(F95 + "6"), D(F95 + "7")), z), ["qbi.line8"], "Line 8")
fact(F95 + "9", rnd(mul(D(F95 + "8"), QRATE)), ["qbi.line9"], "Line 9: 20% of line 8")
fact(F95 + "10", add(D(F95 + "5"), D(F95 + "9")), ["qbi.line10"], "Line 10")
fact(F95 + "12", D("/qdcgt/line4"), ["qbi.line12"], "Line 12: qualified dividends plus net capital gain")
fact(F95 + "13", greater(sub(D(F95 + "11"), D(F95 + "12")), z), ["qbi.line13"], "Line 13")
fact(F95 + "14", rnd(mul(D(F95 + "13"), QRATE)), ["qbi.line14"], "Line 14: income limitation, 20% of line 13")
fact(F95 + "15", lesser(D(F95 + "10"), D(F95 + "14")), ["qbi.line15"], "Line 15: the smaller of line 10 or line 14" + (" (the deduction)" if Y25 else ""))
if Y25:
    fact("/form8995/deduction", D(F95 + "15"), ["qbi.line15"], "QBI deduction (Form 8995 line 15)")
else:
    MD = QB["minimum_deduction"]
    fact("/form8995/minimumCouldMatter", all_(comp, lt(D(F95 + "15"), dollar(MD["value"])), gte(D(F95 + "2"), dollar(MD["active_qbi_floor"]))), ["qbi.line16_minimum"],
         "The $400 minimum could raise the deduction (line 15 under $400, QBI at least $1,000): participation is asked")
    fact(f"{B}/qbiPassive", all_(D("../qbiRow"), not_(D("../materiallyParticipated"))), ["qbi.line16_minimum"], "A business you did not materially participate in")
    fact(f"{B}/qbiActive", all_(D("../qbiRow"), D("../materiallyParticipated")), ["qbi.line16_minimum"], "A business you materially participated in")
    fact("/form8995ActiveQbi", switch((not_(some(f"{B}/qbiPassive")), add(D(F95 + "2"), D(F95 + "3"))), (TRUE, z)), ["qbi.line16_minimum"],
         "Active QBI: line 2 less last year's loss carryforward (line 3) when every business is one you materially participate in (assumed when line 15 is already $400 or more)")
    fact(F95 + "16", switch((gte(D("/form8995ActiveQbi"), dollar(MD["active_qbi_floor"])), dollar(MD["value"])), (TRUE, z)), ["qbi.line16_minimum"],
         "Line 16: $400 minimum deduction if active QBI is at least $1,000")
    fact(F95 + "17", greater(D(F95 + "15"), D(F95 + "16")), ["qbi.line17"], "Line 17: the greater of line 15 or line 16 (the deduction)")
    fact("/form8995/deduction", D(F95 + "17"), ["qbi.line17"], "QBI deduction (Form 8995 line 17)")
fact(F95 + "18", lesser(add(D(F95 + "2"), D(F95 + "3")), z), ["qbi.line18"], "Line 18: QBI loss carried to next year")
fact(F95 + "19", lesser(add(D(F95 + "6"), D(F95 + "7")), z), ["qbi.line19"], "Line 19: REIT/PTP loss carried to next year")

asked_if("/qbiTyped", all_(D("/deductionsInScope"), not_(comp), D("/form8995/anySource"), not_(complete(D("/taxableIncome")))) if Y25 else
         all_(D("/deductionsInScope"), lte(agi, by5(IL)), not_(comp), D("/form8995/anySource"), not_(complete(D("/taxableIncome")))),
         ["s1a.qbi", "qbi.form8995_threshold"], QBI_TYPED_Q, typ="Dollar", default=z)
fact("/form1040/line13b", switch((comp, D("/form8995/deduction")), (not_(D("/form8995/anySource")), z), (TRUE, D("/qbiTyped"))) if Y25 else
     switch((gt(agi, by5(IL)), D("/qbiTypedTopBracket")), (comp, D("/form8995/deduction")), (not_(D("/form8995/anySource")), z), (TRUE, D("/qbiTyped"))),
     ["s1a.qbi", "qbi.line17" if not Y25 else "qbi.line15"], "Form 1040 line 13b: QBI deduction (figured on Form 8995, or typed)")
fact("/form8995/needed", all_(comp, any_(D("/form8995/hasBusiness"), gt(D(F95 + "6"), z), gt(D("/qbiLossCarryforward"), z), gt(D("/qbiReitLossCarryforward"), z))),
     ["qbi.line17" if not Y25 else "qbi.line15"], "Form 8995 is figured and has something on it")
fact("/flags/qbiTyped", all_(D("/deductionsInScope"), not_(comp), any_(D("/form8995/hasBusiness"), reitAny, D("/qbiOtherSources"))),
     ["qbi.form8995_threshold", "qbi.pass_through_k1"],
     "Line 13b is typed, not figured: taxable income before the QBI deduction is above the Form 8995 threshold, or you have K-1, PTP, cooperative, "
     "aggregated or released-loss amounts. Figure it on Form 8995-A (or Form 8995) and check the number you enter")
fact("/flags/qbiCarryforward", all_(comp, any_(lt(D(F95 + "18"), z), lt(D(F95 + "19"), z))), ["qbi.line18", "qbi.line19"],
     f"Form 8995 has a loss carryforward (line{' 16 or 17' if Y25 else 's 18 or 19'}): keep it for next year's line 3 or 7")
if not Y25:
    fact("/stops/qbiMinimumMixed", all_(D("/form8995/minimumCouldMatter"), some(f"{B}/qbiPassive"), some(f"{B}/qbiActive")), ["qbi.line16_minimum"],
         "The $400 minimum could apply and you materially participate in some businesses but not others: active QBI needs a per-business split, not encoded")
    STOPS.append("qbiMinimumMixed")
    fact("/flags/qbiMinimumCarryforward", all_(D("/form8995/minimumCouldMatter"), not_(some(f"{B}/qbiPassive")), lt(D("/form8995ActiveQbi"), dollar(MD["active_qbi_floor"]))),
         ["qbi.line16_minimum"],
         "Last year's business loss took active QBI under $1,000, so the $400 minimum deduction isn't given. If that loss came from a business you did not "
         "materially participate in, it doesn't count here and line 16 may be $400: check it against last year's Form 8995")

# ---------- NIIT (Form 8960) and AMT (Form 6251) (layer 14) ----------
CURRENT = "niitAmt"
z = dollar(0)
NF, AM = P["niit_form"], P["amt"]
mfsS = D("/isFilingStatusMFS")
def by3(m):   # single/hoh, mfj/qss, mfs
    return switch((status_is("mfj", "qss"), dollar(m["mfj"])), (mfsS, dollar(m["mfs"])), (TRUE, dollar(m["single"])))
N8 = "/form8960/line"
RN = ["niit.formula"]
fact(N8 + "13", agi, ["niit.line13.magi"], "Line 13: modified AGI (Form 1040 line 11b; no foreign exclusion, CFC or PFIC)")
fact(N8 + "14", switch((status_is("mfj", "qss"), dollar(NI["mfj"])), (mfsS, dollar(NI["mfs"])), (TRUE, dollar(NI["other"]))), ["niit.line14.threshold", "niit.threshold"],
     "Line 14: threshold for the filing status")
fact(N8 + "15", greater(sub(D(N8 + "13"), D(N8 + "14")), z), RN, "Line 15: line 13 less line 14 (not below 0)")
fact("/form8960/needed", gt(D(N8 + "13"), D(N8 + "14")), ["niit.who_must_file"], "Form 8960 is attached: modified AGI is over the threshold")
asked_if("/niitOtherItems", D("/form8960/needed"),
         ["niit.line13.stop_foreign", "niit.line1.business_interest", "niit.line2.esop_alaska", "niit.line4a.stop", "niit.line5b.stop", "niit.nonresident.stop"],
         "Your income is over the net investment income tax threshold. Do any of these apply: rental or royalty income not entered under rentals; partnership, S corporation, estate or trust "
         "(K-1) income; a trading business or a business you don't work in (passive); a sale of business property, a partnership or S corporation interest, "
         "or employer stock with net unrealized appreciation; interest or dividends earned in a business, ESOP dividends, or Alaska Permanent Fund dividends; "
         "a controlled foreign corporation or PFIC; a spouse who is a nonresident alien?")
fact("/stops/niitOtherItems", D("/niitOtherItems"), ["niit.line4a.stop", "niit.line5b.stop", "niit.nonresident.stop"],
     "Net investment income items beyond interest, dividends and capital gains: Form 8960 lines 3-7 are not encoded")
STOPS.append("niitOtherItems")
fact(N8 + "1", D("/form1040/line2b"), ["niit.line1"], "Line 1: taxable interest (Form 1040 line 2b)")
fact(N8 + "2", D("/form1040/line3b"), ["niit.line2"], "Line 2: ordinary dividends (Form 1040 line 3b)")
fact(N8 + "4a", D("/scheduleE/line26"), ["niit.line4a"], "Line 4a: rental real estate and royalties (Schedule E line 26, from Schedule 1 line 5)")
fact(N8 + "4c", D(N8 + "4a"), ["niit.line4a"], "Line 4c: line 4a (4b is 0: no rental here is a trade or business; that is a stop)")
fact(N8 + "5a", D("/form1040/line7a"), ["niit.line5a"], "Line 5a: net gain or loss (Form 1040 line 7a)")
fact(N8 + "5d", D(N8 + "5a"), ["niit.line5a"], "Line 5d: lines 5a-5c (5b and 5c are 0 here)")
fact(N8 + "8", add(D(N8 + "1"), D(N8 + "2"), D(N8 + "4c"), D(N8 + "5d")), ["niit.line8", "niit.excluded_income"], "Line 8: total investment income (lines 1, 2, 4c and 5d)")
fact(N8 + "9b", z, ["niit.line9b"], "Line 9b: state and local income tax allocable to investment income (0 here; an allocation can only lower the tax)")
fact(N8 + "11", D(N8 + "9b"), ["niit.line9a.stop", "niit.line9c"], "Line 11: total deductions (9a is a stop, 9c is 0)")
fact(N8 + "12", greater(sub(D(N8 + "8"), D(N8 + "11")), z), ["niit.line12"], "Line 12: net investment income")
fact(N8 + "16", lesser(D(N8 + "12"), D(N8 + "15")), RN, "Line 16: smaller of line 12 or line 15")
fact(N8 + "17", rnd(mul(D(N8 + "16"), rational(NF["rate"]["rate"]))), RN, "Line 17: net investment income tax, 3.8% of line 16")
fact("/schedule2/line6", switch((not_(D("/form8960/needed")), z), (not_(D("/niitOtherItems")), D(N8 + "17"))), ["niit.line17.schedule2"],
     "Schedule 2 line 6: net investment income tax (Form 8960 line 17)")
fact("/flags/niitStateTaxNotAllocated", all_(D("/itemizes"), gt(D("/scheduleA/line7"), z), gt(D("/schedule2/line6"), z)), ["niit.line9b"],
     "Net investment income tax figured with 0 on Form 8960 line 9b: allocating part of your state and local income tax to investment income can lower it")

# Form 6251
A6 = "/form6251/line"
ISO = "/isoExercises/*"
fact("/isoExercises", el("Collection"), ["amt.line2i.form3921"], "One item per incentive stock option exercise (Form 3921)", kind="Writable")
fact(f"{ISO}/shares", el("Int"), ["amt.line2i.form3921"], "Form 3921 box 5: number of shares transferred", kind="Writable")
writable_box(ISO, "exercisePrice", ["amt.line2i.form3921"], "Form 3921 box 3: exercise price per share")
writable_box(ISO, "fmvAtExercise", ["amt.line2i.form3921", "amt.line2i.unvested"], "Form 3921 box 4: fair market value per share on the exercise date")
asked_if(f"{ISO}/soldSameYear", TRUE, ["amt.line2i"], "Did you sell all of these shares in the same year you exercised the option? (Then there is no AMT adjustment for them)")
asked_if(f"{ISO}/vestedAtExercise", TRUE, ["amt.line2i.unvested"],
         "Were the shares vested and transferable when you exercised the option (not an early exercise of unvested shares)?", default=TRUE)
fact(f"{ISO}/bargainElement", greater(mul(D("../shares"), sub(D("../fmvAtExercise"), D("../exercisePrice"))), z), ["amt.line2i", "amt.line2i.form3921"],
     "Box 5 x (box 4 - box 3): the spread at exercise")
fact(f"{ISO}/line2iAmount", switch((D("../soldSameYear"), z), (TRUE, D("../bargainElement"))), ["amt.line2i"], "This exercise's part of line 2i (0 if sold the same year)")
fact(f"{ISO}/amtBasis", add(mul(D("../shares"), D("../exercisePrice")), D("../line2iAmount")), ["amt.iso_basis"],
     "AMT basis of the shares: price paid plus the line 2i amount (keep this record for the year you sell)")
fact(f"{ISO}/notVested", all_(not_(D("../vestedAtExercise")), not_(D("../soldSameYear"))), ["amt.line2i.unvested"], "Shares not vested at exercise")
fact("/stops/isoNotVested", some(f"{ISO}/notVested"), ["amt.line2i.unvested"],
     "ISO shares not vested or not transferable at exercise: the AMT amount uses the value at vesting (or a 30-day election), not encoded")
STOPS.append("isoNotVested")
fact("/form6251/anyIso", gt(el("CollectionSize", D("/isoExercises")), I(0)), ["amt.line2i"], "Any ISO exercise entered")

fact(A6 + "1a", sub(D("/form1040/line14"), D(L1 + "43")), ["amt.line1a"], "Line 1a: Form 1040 line 14 less Schedule 1-A line 43 (senior deduction)")
fact(A6 + "1b", sub(agi, D(A6 + "1a")), ["amt.line1b"], "Line 1b: Form 1040 line 11b less line 1a (can be negative)")
fact(A6 + "2a", switch((D("/itemizes"), D("/scheduleA/line7")), (TRUE, D("/form1040/line12e"))), ["amt.line2a"],
     "Line 2a: Schedule A line 7 taxes if itemizing, otherwise the standard deduction (Form 1040 line 12e)")
fact(A6 + "2i", rnd(csum(f"{ISO}/line2iAmount")), ["amt.line2i"], "Line 2i: incentive stock options exercised and kept past year end")
fact("/form6251/line4Before", add(D(A6 + "1b"), D(A6 + "2a"), D(A6 + "2g"), D(A6 + "2i")), ["amt.line4"], "Lines 1b through 3 combined (2b-2f, 2h, 2j-3 are 0 here)")
MA = AM["mfs_line4_addition"]; MS = AM["mfs_line4_start"]["value"]
fact("/form6251/mfsAddition", switch((all_(mfsS, gt(D("/form6251/line4Before"), dollar(MS))),
                                      lesser(dollar(MA["max"]), mul(sub(D("/form6251/line4Before"), dollar(MS)), rational(MA["rate"])))), (TRUE, z)),
     ["amt.line4.mfs"], f"Married filing separately: {int(MA['rate']*100)}% of line 4 over ${MS:,}, at most ${MA['max']:,}")
fact(A6 + "4", add(D("/form6251/line4Before"), D("/form6251/mfsAddition")), ["amt.line4", "amt.line4.mfs"], "Line 4: alternative minimum taxable income")
fact(A6 + "5", rnd(greater(sub(by3(AM["exemption"]), mul(greater(sub(D(A6 + "4"), by3(AM["phaseout_start"])), z), rational(AM["phaseout_rate"]["rate"]))), z)),
     ["amt.line5.exemption", "amt.line5.phaseout"], f"Line 5: exemption, reduced by {int(AM['phaseout_rate']['rate']*100)}% of line 4 over the phase-out start")
fact(A6 + "6", greater(sub(D(A6 + "4"), D(A6 + "5")), z), ["amt.line6"], "Line 6: line 4 less line 5 (not below 0)")
BK, SB, RT = AM["rate_breakpoint"], AM["rate_subtraction"], AM["rates"]
def amt_rates(x):
    brk = switch((mfsS, dollar(BK["mfs"])), (TRUE, dollar(BK["value"])))
    sb = switch((mfsS, dollar(SB["mfs"])), (TRUE, dollar(SB["value"])))
    return rnd(switch((lte(x, brk), mul(x, rational(RT["low"]))), (TRUE, sub(mul(x, rational(RT["high"])), sb))))
fact("/form6251/partIIIApplies", switch((not_(D("/scheduleD/required")), any_(gt(D("/form1040/line3a"), z), gt(D("/form1040/line7a"), z))),
                                        (TRUE, any_(gt(D("/form1040/line3a"), z), D("/scheduleD/bothGains")))),
     ["amt.line7.part3_trigger"], "Part III is used: qualified dividends, capital gain distributions on line 7a, or gains on both Schedule D lines 15 and 16")
R3 = ["amt.part3.lines"]
fact(A6 + "12", D(A6 + "6"), R3, "Part III line 12: line 6")
fact(A6 + "13", D("/qdcgt/line4"), ["amt.part3.same_as_regular"], "Line 13: QDCGT worksheet line 4")
fact(A6 + "14", z, ["amt.part3.same_as_regular"], "Line 14: Schedule D line 19 (0 here; the Schedule D Tax Worksheet is a stop)")
fact(A6 + "15", D(A6 + "13"), ["amt.part3.same_as_regular"], "Line 15: line 13 (no Schedule D Tax Worksheet)")
fact(A6 + "16", lesser(D(A6 + "12"), D(A6 + "15")), R3, "Line 16: smaller of line 12 or 15")
fact(A6 + "17", sub(D(A6 + "12"), D(A6 + "16")), R3, "Line 17: line 12 less line 16")
fact(A6 + "18", amt_rates(D(A6 + "17")), R3, "Line 18: 26%/28% tax on line 17")
fact(A6 + "19", by_status(AM["part3_zero_rate_max"]), R3, "Line 19: top of the 0% capital gain rate")
fact(A6 + "20", D("/qdcgt/line5"), R3, "Line 20: QDCGT worksheet line 5")
fact(A6 + "21", greater(sub(D(A6 + "19"), D(A6 + "20")), z), R3, "Line 21")
fact(A6 + "22", lesser(D(A6 + "12"), D(A6 + "13")), R3, "Line 22")
fact(A6 + "23", lesser(D(A6 + "21"), D(A6 + "22")), R3, "Line 23: taxed at 0%")
fact(A6 + "24", sub(D(A6 + "22"), D(A6 + "23")), R3, "Line 24")
fact(A6 + "25", by_status(AM["part3_fifteen_rate_max"]), R3, "Line 25: top of the 15% capital gain rate")
fact(A6 + "26", D(A6 + "21"), R3, "Line 26: line 21")
fact(A6 + "27", D("/qdcgt/line5"), R3, "Line 27: QDCGT worksheet line 5")
fact(A6 + "28", add(D(A6 + "26"), D(A6 + "27")), R3, "Line 28")
fact(A6 + "29", greater(sub(D(A6 + "25"), D(A6 + "28")), z), R3, "Line 29")
fact(A6 + "30", lesser(D(A6 + "24"), D(A6 + "29")), R3, "Line 30: taxed at 15%")
fact(A6 + "31", rnd(mul(D(A6 + "30"), rational(0.15))), R3, "Line 31: 15% of line 30")
fact(A6 + "32", add(D(A6 + "23"), D(A6 + "30")), R3, "Line 32")
fact(A6 + "33", sub(D(A6 + "22"), D(A6 + "32")), R3, "Line 33: taxed at 20%")
fact(A6 + "34", rnd(mul(D(A6 + "33"), rational(0.20))), R3, "Line 34: 20% of line 33")
fact(A6 + "38", add(D(A6 + "18"), D(A6 + "31"), D(A6 + "34")), R3, "Line 38: lines 18, 31 and 34 (35-37 skipped: line 14 is 0)")
fact(A6 + "39", amt_rates(D(A6 + "12")), R3, "Line 39: 26%/28% tax on line 12")
fact(A6 + "40", lesser(D(A6 + "38"), D(A6 + "39")), R3, "Line 40: smaller of line 38 or 39")
fact(A6 + "7", switch((lte(D(A6 + "6"), z), z), (D("/form6251/partIIIApplies"), D(A6 + "40")), (TRUE, amt_rates(D(A6 + "6")))), ["amt.line7.rates", "amt.line7.part3_trigger"],
     "Line 7: 26%/28% of line 6, or Part III line 40")
fact(A6 + "10", greater(sub(D("/form1040/line16"), D("/schedule3/line1")), z), ["amt.line10"], "Line 10: Form 1040 line 16 less Schedule 3 line 1 (regular tax)")
fact(A6 + "8", switch((lt(D(A6 + "10"), D(A6 + "7")), lesser(D("/schedule3/line1"), D(A6 + "7"))), (TRUE, z)), ["amt.line8"],
     "Line 8: AMT foreign tax credit (Schedule 3 line 1, only when line 10 is less than line 7)")
fact(A6 + "9", sub(D(A6 + "7"), D(A6 + "8")), ["amt.line9"], "Line 9: tentative minimum tax")
fact(A6 + "11", greater(sub(D(A6 + "9"), D(A6 + "10")), z), ["amt.line11"], "Line 11: alternative minimum tax")
fact("/form6251/figured", all_(complete(D("/form1040/line14")), complete(D("/form1040/line16"))), ["amt.who_must_file"],
     "AMT can be figured: Form 1040 lines 14 and 16 are figured here (not typed)")
fact("/form6251/needed", all_(D("/form6251/figured"), gt(D(A6 + "7"), D(A6 + "10"))), ["amt.who_must_file"], "Form 6251 is attached: line 7 is more than line 10")
asked_if("/amtOtherItems", all_(D("/form6251/figured"), gt(D(A6 + "6"), z),
                                any_(D("/hasOtherIncomeOrAdjustments"), D("/scheduleD/required"), D("/itemizes"), D("/form8995/hasBusiness"), D("/form6251/anyIso"),
                                     gt(el("CollectionSize", D("/rentals")), I(0)))),
         ["amt.lines2_3.stop", "amt.line2b", "amt.iso_basis", "amt.part3.stop_amt_gain_differs", "amt.line2a.disaster_stop"],
         "Alternative minimum tax check: do any of these apply? You sold shares from incentive stock options exercised in an earlier year (or other property "
         "whose AMT basis differs); a taxable state or local tax refund; a net operating loss; depreciation or depletion on a business, or on a rental placed in service before 1999 or not depreciated by the straight-line method; passive "
         "activity or at-risk losses that differ for the AMT; a K-1 from an estate or trust with AMT items; qualified small business stock; mortgage interest on a home that isn't a "
         "house, condo or similar dwelling (such as a boat or RV); a qualified disaster loss; any other Form 6251 line 2b-2t or 3 item")
fact("/stops/amtOtherItems", D("/amtOtherItems"), ["amt.lines2_3.stop", "amt.iso_basis", "amt.part3.stop_amt_gain_differs"],
     "AMT items beyond taxes, the standard deduction, private activity bond interest and ISO exercises: Form 6251 lines 2b-3 are not encoded")
STOPS.append("amtOtherItems")
if IL:
    fact("/stops/amtSection68", all_(D("/itemizes"), gt(D("/itemizedWorksheet/line6"), z), gt(D(A6 + "11"), z)), ["amt.section68"],
         "You owe AMT and your itemized deductions are cut by the 2026 limit for the 37% bracket: how the cut is treated for the AMT is not settled in the draft instructions")
    STOPS.append("amtSection68")
fact("/schedule2/line2", switch((not_(D("/amtOtherItems")), D(A6 + "11"))), ["amt.line11"], "Schedule 2 line 2: alternative minimum tax (Form 6251 line 11)")
fact("/flags/checkAmt", all_(not_(D("/form6251/figured")), complete(D("/taxableIncome")), any_(gt(D(A6 + "2g"), z), D("/form6251/anyIso"))), ["int.box9.pab", "div.box13.pab", "amt.line2i"],
     "AMT not figured (taxable income was typed): private activity bond interest or ISO exercises can cause it, so check Form 6251")
fact("/flags/amtCreditLater", all_(gt(D(A6 + "11"), z), gt(D(A6 + "2i"), z)), ["amt.credit_8801", "amt.iso_basis"],
     "AMT from ISO exercises: keep this Form 6251 and each exercise's AMT basis; part of this AMT can come back as a Form 8801 credit in later years")
fact("/flags/amtCreditFromEarlierYears", all_(D("/form6251/anyIso"), not_(D("/form8801/entered"))), ["amt.credit_8801"],
     "If you paid AMT in an earlier year (often from ISOs), Form 8801 may give you a credit this year: enter last year's Form 6251 numbers (amtCredit) to figure it")
fact("/flags/amtConsiderItemizing", all_(gt(D(A6 + "11"), z), not_(D("/itemizes"))), ["amt.itemize_tip"],
     "You owe AMT with the standard deduction: itemizing can lower the total even when itemized deductions are smaller")

# ---------- education credits (Form 8863) and student loan interest (layer 15) ----------
CURRENT = "education"
ED, SL = P["education"], P["student_loan_interest"]
z = dollar(0)
mfjE = D("/isFilingStatusMFJ")
byE = lambda m: switch((mfjE, dollar(m["mfj"])), (TRUE, dollar(m["other"])))
ST = "/students/*"
F63 = "/form8863/line"
fact("/students", el("Collection"), ["edu.who_claims_student", "aotc.or_llc"],
     "One item per student whose 2026 expenses you paid: you, your spouse, or a dependent you claim", kind="Writable")
fact(f"{ST}/name", el("String"), desc="A first name or label so you can tell students apart (never written on a form)", kind="Writable")
asked_if(f"{ST}/isDependent", TRUE, ["edu.who_claims_student", "edu.ssn"], "Is this student a dependent you claim on this return (not you or your spouse)?")
writable_box(ST, "tuitionPaid", ["edu.qualified_expenses", "t.box1", "t.box7"],
             "Tuition and required enrollment fees you actually paid in 2026 for this student (including books or supplies that must be paid to the school, and payments in 2026 "
             "for a term starting January-March 2027). 1098-T box 1 is a starting point, not the answer. Not room and board, insurance, student health fees or transportation")
writable_box(ST, "courseMaterials", ["edu.qualified_expenses"],
             "Books, supplies and equipment needed for a course, bought somewhere other than the school in 2026 (count only for the American opportunity credit)")
writable_box(ST, "taxFreeAssistance", ["t.box5", "t.scholarship_in_income", "edu.adjusted_expenses"],
             "Tax-free educational assistance for this student's 2026 expenses: scholarships and grants including Pell grants (1098-T box 5 plus any the school didn't report), "
             "employer and veterans' education benefits; leave out any part the student includes in income. Not loans, gifts or 529 payouts")
writable_box(ST, "refunds", ["t.box10", "edu.adjusted_expenses"], "Refunds of this student's 2026 expenses received in 2026 or before you file (including insurer refunds in 1098-T box 10)")
writable_box(ST, "paidWith529", ["edu.no_double_benefit"], "Expenses already used to make a 529 plan or Coverdell ESA payout tax free (or deducted elsewhere, such as on Schedule C)")
fact("/education/anyStudent", gt(el("CollectionSize", D("/students")), I(0)), ["aotc.or_llc"], "Any student entered")
fact("/education/filerMayClaim", all_(not_(D("/isFilingStatusMFS")), not_(D("/canBeClaimedAsDependent"))), ["edu.who_cannot_claim"],
     "You may claim an education credit: not married filing separately and nobody can claim you as a dependent")
fact("/education/inRange", lt(agi, byE(ED["magi_limit"])), ["edu.magi", "aotc.phaseout"], "Modified AGI is under $180,000 joint / $90,000 other (otherwise no education credit)")
fact("/education/open", all_(D("/education/anyStudent"), D("/education/filerMayClaim"), D("/education/inRange")), ["edu.who_cannot_claim", "edu.magi"],
     "An education credit is possible: a student is entered, you may claim, and MAGI is under the limit")
anyLoan = gt(D("/studentLoanInterestPaid"), z)
asked_if("/educationSpecialCases", any_(D("/education/anyStudent"), anyLoan),
         ["edu.who_cannot_claim", "t.box4", "t.box6", "edu.recapture", "aotc.prior_denial", "edu.magi", "sli.magi_exclusions"],
         "Education check: do any of these apply? You or your spouse were a nonresident alien for part of 2026 without electing resident status; you exclude foreign income "
         "(Form 2555 or 4563) or Puerto Rico income; a 1098-T shows an amount in box 4 or box 6 (adjustments for an earlier year); you got a refund or tax-free aid in 2026 "
         "for expenses you claimed a credit for in an earlier year; the IRS denied or reduced your American opportunity credit in a year after 2015 (Form 8862 or a ban)")
fact("/stops/educationSpecialCases", D("/educationSpecialCases"),
     ["edu.who_cannot_claim", "t.box4", "t.box6", "edu.recapture", "aotc.prior_denial", "edu.magi", "sli.magi_exclusions"],
     "Education special cases (nonresident alien, excluded foreign income, prior-year 1098-T adjustments, recapture, Form 8862) are not encoded")
STOPS.append("educationSpecialCases")
if Y25:
    asked_if("/educationFilerIdOk", D("/education/open"), ["edu.ssn"],
             "Do you (and your spouse, on a joint return) have an SSN, ITIN or ATIN issued by the due date of the return? (Needed for the American opportunity credit)", default=TRUE)
    filerOk = TRUE
else:
    asked_if("/educationFilerIdOk", D("/education/open"), ["edu.ssn"],
             "Do you (or your spouse, on a joint return) have a social security number valid for work, issued by the due date of the return (with extensions)? New for 2026: needed for either education credit",
             default=TRUE)
    filerOk = D("/educationFilerIdOk")
fact("/education/studentsOpen", all_(D("/education/open"), filerOk), ["edu.ssn", "edu.who_cannot_claim"], "Students are looked at (credit possible and filer ID rule met)")
asked_if(f"{ST}/received1098T", D("/education/studentsOpen"), ["edu.1098t_required", "t.box1"],
         "Did this student get a 2026 Form 1098-T from the school, or does an exception apply (the school isn't required to send one, or the student asked and didn't get it)?", default=TRUE)
idNeeded = TRUE if Y25 else D("../isDependent")
asked_if(f"{ST}/idOk", all_(D("/education/studentsOpen"), idNeeded), ["edu.ssn"],
         "Does this student have an SSN, ITIN or ATIN issued by the due date of the return?" if Y25 else
         "Does this dependent student have a social security number issued by the due date of the return (with extensions)?", default=TRUE)
fact(f"{ST}/counted", all_(D("/education/studentsOpen"), D("../received1098T"), D("../idOk")), ["edu.1098t_required", "edu.ssn"], "This student's expenses count")
fact(f"{ST}/excluded", all_(D("/education/studentsOpen"), not_(D("../counted"))), ["edu.1098t_required", "edu.ssn"], "Left out: no 1098-T (and no exception) or no ID number")
RQ = ["aotc.student_questions"]
qneed = all_(D("../counted"), gt(add(D("../tuitionPaid"), D("../courseMaterials")), z))
asked_if(f"{ST}/aotcClaimed4Years", qneed, RQ + ["aotc.or_llc"],
         "Line 23: was the American opportunity credit (or Hope credit) already claimed for this student in any 4 earlier tax years?")
asked_if(f"{ST}/halfTimeDegree", qneed, RQ + ["t.box8"],
         "Line 24: for at least one academic period starting in 2026 (or January-March 2027 if paid in 2026), was the student enrolled at least half-time in a program "
         "leading to a degree, certificate or other recognized credential? (1098-T box 8 checked suggests half-time)")
asked_if(f"{ST}/firstFourYearsDone", qneed, RQ + ["t.box9"],
         "Line 25: had the student finished the first 4 years of college before 2026? (1098-T box 9, graduate student, usually means yes)")
asked_if(f"{ST}/felonyDrug", qneed, RQ, "Line 26: was the student convicted, before the end of 2026, of a federal or state felony for possessing or distributing a controlled substance?")
fact(f"{ST}/aotcEligible", all_(D("../counted"), not_(D("../aotcClaimed4Years")), D("../halfTimeDegree"), not_(D("../firstFourYearsDone")), not_(D("../felonyDrug")),
                                D("/educationFilerIdOk") if Y25 else TRUE),
     RQ + ["aotc.or_llc"] + (["edu.ssn"] if Y25 else []), "The American opportunity credit applies to this student (otherwise the lifetime learning credit)")
less = lambda base: greater(sub(base, D("../taxFreeAssistance"), D("../refunds"), D("../paidWith529")), z)
fact(f"{ST}/adjustedAotc", less(add(D("../tuitionPaid"), D("../courseMaterials"))), ["edu.adjusted_expenses", "edu.qualified_expenses", "edu.no_double_benefit"],
     "Adjusted qualified expenses for the American opportunity credit (course materials count)")
fact(f"{ST}/adjustedLlc", less(D("../tuitionPaid")), ["edu.adjusted_expenses", "edu.qualified_expenses", "edu.no_double_benefit"],
     "Adjusted qualified expenses for the lifetime learning credit (only amounts paid to the school)")
RA = ["aotc.lines27_30"]
fact(f"{ST}/line27", switch((D("../aotcEligible"), lesser(D("../adjustedAotc"), dollar(ED["aotc_expense_cap"]["value"]))), (TRUE, z)), RA, "Line 27: adjusted expenses, at most $4,000")
fact(f"{ST}/line28", greater(sub(D("../line27"), dollar(ED["aotc_full_rate_part"]["value"])), z), RA, "Line 28: line 27 less $2,000 (not below 0)")
fact(f"{ST}/line29", mul(D("../line28"), rational(ED["aotc_second_rate"]["rate"])), RA, "Line 29: 25% of line 28")
fact(f"{ST}/line30", switch((eq(D("../line28"), z), D("../line27")), (TRUE, add(D("../line29"), dollar(ED["aotc_full_rate_part"]["value"])))), RA,
     "Line 30: line 27 if line 28 is 0, otherwise line 29 plus $2,000")
fact(f"{ST}/line31", switch((all_(D("../counted"), not_(D("../aotcEligible"))), D("../adjustedLlc")), (TRUE, z)), ["aotc.or_llc", "llc.lines10_12"],
     "Line 31: adjusted expenses for the lifetime learning credit (students without the American opportunity credit)")

def ratio1000(excess, rng):   # a decimal to 3 places, kept as thousandths (a Dollar): 1,000 means 1.000
    return switch((gte(excess, rng), dollar(1000)), (TRUE, rnd(el("Divide", el("Dividend", mul(excess, rational(1000))), el("Divisors", rng)))))
RP = ["aotc.phaseout"]
fact(F63 + "1", csum(f"{ST}/line30"), RP, "Line 1: total of line 30 for all students")
fact(F63 + "2", byE(ED["magi_limit"]), RP, "Line 2: $180,000 joint, $90,000 other")
fact(F63 + "3", agi, ["edu.magi"], "Line 3: modified AGI (Form 1040 line 11a)")
fact(F63 + "4", sub(D(F63 + "2"), D(F63 + "3")), RP, "Line 4: line 2 less line 3 (zero or less: no education credit)")
fact(F63 + "5", byE(ED["magi_range"]), RP, "Line 5: $20,000 joint, $10,000 other")
fact(F63 + "6Times1000", ratio1000(D(F63 + "4"), D(F63 + "5")), RP, "Line 6 in thousandths: line 4 divided by line 5, to 3 places, at most 1.000")
fact(F63 + "7", switch((lte(D(F63 + "4"), z), z), (TRUE, rnd(mul(mul(D(F63 + "1"), D(F63 + "6Times1000")), rational("1/1000"))))), RP, "Line 7: line 1 times line 6")
asked_if("/aotcRefundNotAllowed", all_(D("/education/anyStudent"), complete(D(F63 + "7")), gt(D(F63 + "7"), z), not_(mfjE)), ["aotc.under24"],
         "Were you under 24 at the end of 2026 and all of these true: you were under 18, or 18 with earned income under half your support, or 19-23 and a full-time "
         "student with earned income under half your support; and at least one of your parents was alive at the end of 2026? (Then the credit isn't refundable)")
fact(F63 + "8", switch((D("/aotcRefundNotAllowed"), z), (TRUE, rnd(mul(D(F63 + "7"), rational(ED["aotc_refundable_rate"]["rate"]))))), ["aotc.refundable", "aotc.under24"],
     "Line 8: refundable American opportunity credit, 40% of line 7 (0 when the line 7 box applies)")
fact(F63 + "9", sub(D(F63 + "7"), D(F63 + "8")), ["aotc.refundable"], "Line 9: line 7 less line 8 (nonrefundable part)")
RL = ["llc.lines10_12"]
fact(F63 + "10", csum(f"{ST}/line31"), RL, "Line 10: total of line 31 for all students")
fact(F63 + "11", lesser(D(F63 + "10"), dollar(ED["llc_expense_cap"]["value"])), RL, "Line 11: smaller of line 10 or $10,000 (per return)")
fact(F63 + "12", mul(D(F63 + "11"), rational(ED["llc_rate"]["rate"])), RL, "Line 12: 20% of line 11")
fact(F63 + "15", D(F63 + "4"), ["llc.phaseout"], "Line 15: same as line 4")
fact(F63 + "17Times1000", D(F63 + "6Times1000"), ["llc.phaseout"], "Line 17 in thousandths: same as line 6")
fact(F63 + "18", switch((lte(D(F63 + "15"), z), z), (TRUE, rnd(mul(mul(D(F63 + "12"), D(F63 + "17Times1000")), rational("1/1000"))))), ["llc.phaseout"],
     "Line 18: line 12 times line 17")
fact("/form8863/limitLine6", greater(sub(D("/form1040/line18"), D("/schedule3/line1"), D("/schedule3/line2")), z), ["edu.credit_limit"],
     "Credit Limit Worksheet line 6: Form 1040 line 18 less Schedule 3 lines 1 and 2 (6d and 6l are 0 here)")
fact(F63 + "19", lesser(add(D(F63 + "18"), D(F63 + "9")), D("/form8863/limitLine6")), ["edu.credit_limit"], "Line 19: nonrefundable education credits (Credit Limit Worksheet line 7)")
fact("/form8863/needed", gt(add(D(F63 + "7"), D(F63 + "18")), z), ["aotc.or_llc"], "Form 8863 is attached: an education credit is claimed")
fact("/schedule3/line3", D(F63 + "19"), ["edu.credit_limit", "edu.order_with_ctc"], "Schedule 3 line 3: education credits (Form 8863 line 19)")
fact("/form1040/line29", D(F63 + "8"), ["aotc.refundable"], "Form 1040 line 29: American opportunity credit (Form 8863 line 8)")
fact("/flags/educationNo1098T", some(f"{ST}/excluded"), ["edu.1098t_required", "edu.ssn"],
     "A student was left out: no Form 1098-T and no exception, or no ID number in time")
fact("/flags/educationScholarshipChoice", all_(D("/form8863/needed"), gt(csum(f"{ST}/taxFreeAssistance"), z)), ["t.scholarship_in_income"],
     "Scholarships reduced the credit: if a scholarship may be used for room and board, the student can choose to include part of it in income, which can raise the credit (Pub. 970)")
fact("/flags/educationNotAllowed", all_(D("/education/anyStudent"), any_(not_(D("/education/filerMayClaim")), not_(D("/education/inRange")), not_(filerOk))),
     ["edu.who_cannot_claim", "edu.magi", "edu.ssn"],
     "No education credit: married filing separately, someone can claim you as a dependent, modified AGI at or over the limit, or no valid ID number")

# Student Loan Interest Deduction Worksheet (Schedule 1 line 21)
money_in("/studentLoanInterestPaid", ["e.box1", "sli.who"], "Student loan interest you actually paid in 2026 (Form 1098-E box 1 is the starting point; add loans with no 1098-E)")
money_in("/studentLoanPaidFrom529Earnings", ["sli.qtp_earnings"], "Part of that interest paid with tax-free 529 plan earnings")
asked_if("/studentLoanQualifies", all_(anyLoan, not_(D("/isFilingStatusMFS")), not_(D("/hasOtherIncomeOrAdjustments"))), ["sli.who", "sli.qualified_loan"],
         "Was every loan a qualified student loan (taken out only to pay higher education costs, including room and board, for you, your spouse or your dependent, and not "
         "from a relative or an employer plan), and can nobody claim you (or your spouse) as a dependent?")
SW = "/studentLoan/line"
fact(SW + "1", switch((D("/studentLoanQualifies"), lesser(greater(sub(D("/studentLoanInterestPaid"), D("/studentLoanPaidFrom529Earnings")), z), dollar(SL["max_deduction"]["value"]))),
                      (TRUE, z)), ["sli.worksheet", "sli.qtp_earnings", "sli.who"], "Worksheet line 1: interest paid (less the 529 part), at most $2,500")
fact(SW + "4", sub(D("/form1040/line9"), D("/schedule1/line13"), D("/schedule1/line15"), D("/schedule1/line18")), ["sli.worksheet"],
     "Worksheet line 4: Form 1040 line 9 less Schedule 1 lines 11-20, 23 and 25 (here 13, 15 and 18)")
fact(SW + "6", greater(sub(D(SW + "4"), byE(SL["phaseout_start"])), z), ["sli.worksheet"], "Worksheet line 6: line 4 over $85,000 ($175,000 joint)")
fact(SW + "7Times1000", ratio1000(D(SW + "6"), byE(SL["phaseout_range"])), ["sli.worksheet"], "Worksheet line 7 in thousandths: line 6 divided by $15,000 ($30,000 joint), at most 1.000")
fact(SW + "8", mul(mul(D(SW + "1"), D(SW + "7Times1000")), rational("1/1000")), ["sli.worksheet"], "Worksheet line 8: line 1 times line 7")
fact("/schedule1/line21", switch((lte(D(SW + "1"), z), z), (TRUE, rnd(sub(D(SW + "1"), D(SW + "8"))))), ["sli.worksheet", "sli.line21"],
     "Schedule 1 line 21: student loan interest deduction (worksheet line 9)")
fact("/flags/studentLoanInTypedAgi", all_(anyLoan, D("/hasOtherIncomeOrAdjustments")), ["sli.line21", "agi.other_income"],
     "Student loan interest entered, but AGI is typed: figure the deduction (Schedule 1 line 21) with the Form 1040 instructions' worksheet and include it in the AGI you typed")

# ---------- family credits: dependents, Schedule 8812 (CTC/ODC/ACTC), EIC, Form 2441 (layer 11) ----------
CURRENT = "family"
FM, EP, DC = P["family"], P["eic"], P["dependent_care"]
DP = "/dependents/*"
I = lambda n: el("Int", str(n))
cnt = lambda p: el("Count", D(p))
age = D("../age")
under = lambda n: lt(age, I(n))
mfj, mfs = D("/isFilingStatusMFJ"), D("/isFilingStatusMFS")
fact("/dependents", el("Collection"), ["dep.qualifying_child", "dep.qualifying_relative"],
     "One item per person you might claim: a child, relative or household member", kind="Writable")
fact(f"{DP}/name", el("String"), desc="A first name or label so you can tell them apart (never written on a form)", kind="Writable")
fact(f"{DP}/age", el("Int"), ["dep.qualifying_child"], "Age at the end of 2026", kind="Writable")
REL = {"Child": "son, daughter, stepchild, adopted child or eligible foster child",
       "Grandchild": "grandchild or other descendant of your child",
       "Sibling": "brother, sister, half or step sibling",
       "SiblingDescendant": "niece, nephew or other descendant of a sibling",
       "Parent": "parent, grandparent or stepparent",
       "OtherRelative": "aunt, uncle or in-law",
       "HouseholdMember": "not related, but lived with you all year as a member of your household"}
for k, d in REL.items():
    fact(f"{DP}/rel{k}", el("Boolean"), ["dep.qualifying_child", "dep.qualifying_relative"], f"Relationship: {d}", kind="Writable")
qcRel = any_(D("../relChild"), D("../relGrandchild"), D("../relSibling"), D("../relSiblingDescendant"))
fact(f"{DP}/qcRelationship", qcRel, ["dep.qualifying_child"], "Relationship meets the qualifying child test")
qcRel = D("../qcRelationship")
fact(f"{DP}/writableCareExpenses", el("Dollar"), ["care.expenses"],
     "Amount you paid in 2026 for this person's care so you (and your spouse) could work or look for work", kind="Writable")
fact(f"{DP}/careExpenses", switch((complete(D("../writableCareExpenses")), D("../writableCareExpenses")), (TRUE, dollar(0))), ["care.expenses"], "Care expenses ($0 if blank)")
asked_if(f"{DP}/livedWithYouOverHalfYear", TRUE, ["dep.qualifying_child"],
         "Did this person live with you for more than half of 2026? Temporary absences (school, illness, military service) count as time lived with you")
asked_if(f"{DP}/youngerThanYou", all_(qcRel, any_(D("../relSibling"), D("../relSiblingDescendant")), under(24)), ["dep.qualifying_child"],
         "Is this person younger than you (or your spouse, if filing jointly)? Children and grandchildren are taken as younger", default=TRUE)
asked_if(f"{DP}/student", all_(qcRel, not_(under(19)), under(24)), ["dep.qualifying_child", "dep.definitions"],
         "Was this person a full-time student during some part of 5 calendar months of 2026?")
asked_if(f"{DP}/disabled", any_(all_(qcRel, any_(not_(D("../youngerThanYou")), all_(not_(under(19)), not_(all_(D("../student"), under(24)))))),
                               all_(not_(under(13)), gt(D("../careExpenses"), dollar(0)))), ["dep.qualifying_child", "dep.definitions", "care.qualifying_person"],
         "Was this person permanently and totally disabled at any time in 2026 (a doctor says they can't do any substantial gainful activity for at least a year)?")
asked_if(f"{DP}/providedOverHalfOwnSupport", all_(qcRel, D("../livedWithYouOverHalfYear")), ["dep.qualifying_child"],
         "Did this person provide more than half of their own support in 2026?")
asked_if(f"{DP}/filesJointReturn", TRUE, ["dep.qualifying_child", "dep.qualifying_relative"],
         "Is this person filing a joint return for 2026 (other than only to get back withheld tax or estimated tax)?")
asked_if(f"{DP}/citizenOrResident", TRUE, ["dep.citizen"], "Is this person a U.S. citizen, U.S. national or U.S. resident alien?", default=TRUE)
ageTest = any_(all_(under(19), D("../youngerThanYou")), all_(D("../student"), under(24), D("../youngerThanYou")), D("../disabled"))
fact(f"{DP}/meetsAgeTest", ageTest, ["dep.qualifying_child"], "Under 19, or a student under 24 (and younger than you), or disabled")
fact(f"{DP}/isQualifyingChild", all_(qcRel, D("../meetsAgeTest"), D("../livedWithYouOverHalfYear"), not_(D("../providedOverHalfOwnSupport")), not_(D("../filesJointReturn"))),
     ["dep.qualifying_child"], "Qualifying child: relationship, age, residency, support and joint return tests")
isQc = D("../isQualifyingChild")
asked_if(f"{DP}/otherCanClaimAsQualifyingChild", isQc, ["dep.more_than_one"],
         "Could this child also be the qualifying child of someone else for 2026 (a parent who doesn't file jointly with you, or another relative the child lived with more than half the year), or has a parent released the claim on Form 8332?")
qrRel = any_(qcRel, D("../relParent"), D("../relOtherRelative"))
fact(f"{DP}/qrCandidate", all_(not_(isQc), any_(qrRel, D("../relHouseholdMember"))), ["dep.qualifying_relative"], "Could be a qualifying relative (not your qualifying child)")
qrC = D("../qrCandidate")
asked_if(f"{DP}/livedWithYouAllYear", all_(qrC, D("../relHouseholdMember")), ["dep.qualifying_relative"],
         "Did this person live with you all year as a member of your household?")
asked_if(f"{DP}/qualifyingChildOfAnother", qrC, ["dep.qualifying_relative"],
         "Is this person the qualifying child of any other taxpayer for 2026?")
asked_if(f"{DP}/grossIncome", qrC, ["dep.qualifying_relative"],
         "This person's gross income for 2026 (taxable income only; most social security benefits don't count)", typ="Dollar", default=dollar(0))
asked_if(f"{DP}/youProvidedOverHalfSupport", qrC, ["dep.qualifying_relative"],
         "Did you provide more than half of this person's total support in 2026?")
fact(f"{DP}/isQualifyingRelative", all_(qrC, not_(D("../qualifyingChildOfAnother")), any_(qrRel, D("../livedWithYouAllYear")),
                                        lt(D("../grossIncome"), dollar(FM["qualifying_relative_income"]["value"])), D("../youProvidedOverHalfSupport"),
                                        not_(D("../filesJointReturn"))), ["dep.qualifying_relative"],
     "Qualifying relative: relationship or household member, gross income under $5,300, over half support from you")
fact(f"{DP}/isDependentBase", all_(any_(isQc, D("../isQualifyingRelative")), D("../citizenOrResident"), not_(D("../filesJointReturn"))),
     ["dep.qualifying_child", "dep.qualifying_relative", "dep.citizen"], "Passes the dependent tests (before the test on the filer)")
fact(f"{DP}/isDependent", all_(D("../isDependentBase"), not_(D("/canBeClaimedAsDependent"))), ["dep.filer_is_dependent"],
     "Your dependent (no one can claim you as a dependent)")
needsId = any_(D("../isDependentBase"), all_(qcRel, D("../meetsAgeTest"), D("../livedWithYouOverHalfYear")))
asked_if(f"{DP}/hasValidSsn", needsId, ["ctc.child", "eic.qualifying_child"],
         "Does this person have a social security number valid for work, issued by the return's due date?")
asked_if(f"{DP}/hasTin", all_(needsId, not_(D("../hasValidSsn"))), ["ctc.other_dependents"],
         "Does this person have an ITIN, an ATIN, or an SSN not valid for work, issued by the return's due date?", default=TRUE)
fact(f"{DP}/ctcChild", all_(D("../isDependent"), isQc, under(FM["ctc_age"]["under"]), D("../hasValidSsn")), ["ctc.child"],
     "Counts for the child tax credit: dependent qualifying child under 17 with a valid SSN")
fact(f"{DP}/odcDependent", all_(D("../isDependent"), not_(D("../ctcChild")), D("../hasTin")), ["ctc.other_dependents"],
     "Counts for the credit for other dependents")
# EIC: no support test and no dependency test; residency must be in the United States
eicCand = all_(qcRel, D("../meetsAgeTest"), D("../livedWithYouOverHalfYear"), not_(D("../filesJointReturn")))
fact(f"{DP}/eicCandidate", eicCand, ["eic.qualifying_child"], "Meets the EIC relationship, age, residency and joint return tests (before the U.S. home test)")
EMAX = max(EP["completed_mfj"])
asked_if(f"{DP}/livedInUsOverHalfYear", all_(D("../eicCandidate"), lt(D("/adjustedGrossIncome"), dollar(EMAX))), ["eic.qualifying_child"],
         "Was the home this person shared with you in the United States for more than half of 2026? (U.S. military stationed abroad counts as in the U.S.)")
fact(f"{DP}/eicChild", all_(D("../eicCandidate"), D("../livedInUsOverHalfYear"), D("../hasValidSsn")), ["eic.qualifying_child"],
     "Counts as an EIC qualifying child (with a valid SSN)")
fact(f"{DP}/careQualifyingPerson", all_(D("../isDependentBase"), isQc, under(13), any_(D("../hasValidSsn"), D("../hasTin"))), ["care.qualifying_person"],
     "Qualifying person for child care: your dependent qualifying child under 13")
fact(f"{DP}/careCounted", switch((D("../careQualifyingPerson"), D("../careExpenses")), (TRUE, dollar(0))), ["care.expenses"], "Care expenses that count")
fact(f"{DP}/careDisabledPerson", all_(not_(under(13)), D("../disabled"), gt(D("../careExpenses"), dollar(0))), ["care.qualifying_person"],
     "Care expenses for a disabled person 13 or older")
fact(f"{DP}/careNotQualifying", all_(gt(D("../careExpenses"), dollar(0)), not_(D("../careQualifyingPerson")), not_(D("../careDisabledPerson"))),
     ["care.qualifying_person"], "Care expenses for someone who isn't a qualifying person")
fact(f"{DP}/notCitizen", not_(D("../citizenOrResident")), ["dep.citizen"], "Not a U.S. citizen, national or resident alien")
fact("/stops/dependentTieBreaker", gt(cnt(f"{DP}/otherCanClaimAsQualifyingChild"), I(0)), ["dep.more_than_one"],
     "A child could be claimed by more than one person: the tie-breaker rules (and Form 8332) are not encoded")
fact("/stops/dependentAbroad", gt(cnt(f"{DP}/notCitizen"), I(0)), ["dep.citizen"],
     "A dependent who isn't a U.S. citizen, national or resident alien: the Canada/Mexico and adopted-child exceptions are not encoded")
fact("/flags/careExpensesNotQualifying", gt(cnt(f"{DP}/careNotQualifying"), I(0)), ["care.qualifying_person"],
     "Care expenses were entered for someone who isn't a qualifying person (a dependent qualifying child under 13); they were left out")

# earned income (Schedule 8812 line 18a, EIC, Form 2441)
asked_if("/otherIncomeIncludesEarnedIncome", all_(D("/hasOtherIncomeOrAdjustments"),
                                                  any_(gt(el("CollectionSize", D("/dependents")), I(0)), gt(csum("/w2s/*/box10"), dollar(0)),
                                                       all_(complete(D("/writableAdjustedGrossIncome")), lt(D("/writableAdjustedGrossIncome"), dollar(EMAX))))),
         ["actc.earned_income", "eic.earned_income"],
         "Does your other income include earned income: tips not on a W-2, household wages without a W-2, Medicaid waiver payments, "
         "a disability pension before minimum retirement age, or nontaxable combat pay you choose to include?")
fact("/stops/otherEarnedIncome", D("/otherIncomeIncludesEarnedIncome"), ["actc.earned_income", "eic.earned_income"],
     "Earned income outside the W-2s and Schedule C entered here: the family credits need it and it is not encoded")
fact("/credits/earnedIncome", switch((not_(D("/otherIncomeIncludesEarnedIncome")), sub(add(D("/form1040/line1z"), D("/schedule1/line3")), D("/schedule1/line15")))),
     ["actc.earned_income", "eic.earned_income"], "Earned income: Form 1040 line 1z, plus Schedule C profit, less Schedule 1 line 15")

# Form 1040 lines 17-22
asked_if("/owesScheduleTwoPartOne", any_(gt(D("/schedule8812/line8"), dollar(0)), gt(D("/form2441/line9a"), dollar(0)), all_(complete(add(D("/form8863/line7"), D("/form8863/line18"))), gt(add(D("/form8863/line7"), D("/form8863/line18")), dollar(0)))), ["tax.credits_lines"],
         "Do you have to repay excess advance premium tax credit (Form 8962) or owe another Schedule 2 line 1 amount? (Alternative minimum tax is figured here)")
fact("/stops/scheduleTwoPartOne", D("/owesScheduleTwoPartOne"), ["tax.credits_lines"], "Schedule 2 line 1 (premium tax credit repayment and other items) is not encoded")
fact("/form1040/line17", switch((all_(not_(D("/owesScheduleTwoPartOne")), D("/form6251/figured")), D("/schedule2/line2")), (all_(not_(D("/owesScheduleTwoPartOne")), complete(D("/taxableIncome"))), dollar(0))),
     ["tax.credits_lines", "amt.line11"], "Form 1040 line 17, Schedule 2 line 3: the alternative minimum tax (0 when it can't be figured here, with a flag)")
fact("/form1040/line18", add(D("/form1040/line16"), D("/form1040/line17")), ["tax.credits_lines"], "Form 1040 line 18: lines 16 and 17")
asked_if("/hasOtherNonrefundableCredits", any_(gt(D("/schedule8812/line8"), dollar(0)), gt(D("/form2441/line9a"), dollar(0)), all_(complete(add(D("/form8863/line7"), D("/form8863/line18"))), gt(add(D("/form8863/line7"), D("/form8863/line18")), dollar(0)))), ["ctc.limit"],
         "Besides the foreign tax credit, the child care credit and the education credits, do you claim any other nonrefundable credit: retirement savings (8880), "
         "residential energy (5695), mortgage interest certificate (8396), adoption (8839), elderly or disabled (Schedule R), or another Schedule 3 Part I credit?")
fact("/stops/otherNonrefundableCredits", D("/hasOtherNonrefundableCredits"), ["ctc.limit"], "Other Schedule 3 credits and Credit Limit Worksheet B are not encoded")

# Form 2441
F2 = "/form2441/line"
X = "/w2s/*"
for who, cond in (("You", not_(D("../isSpouse"))), ("Spouse", D("../isSpouse"))):
    fact(f"{X}/box1{who}", switch((cond, D("../box1")), (TRUE, dollar(0))), ["care.expenses"], f"Box 1 if this W-2 is {'yours' if who == 'You' else 'your spouse’s'}")
    fact(f"{X}/box10{who}", switch((cond, D("../box10")), (TRUE, dollar(0))), ["care.benefits"], f"Box 10 if this W-2 is {'yours' if who == 'You' else 'your spouse’s'}")
    fact(f"/care/earnedIncome{who}", switch((not_(D("/otherIncomeIncludesEarnedIncome")),
                                             sub(add(csum(f"{X}/box1{who}"), D(f"/scheduleSE{who}/line3")), D(f"/scheduleSE{who}/line13")))),
         ["care.expenses"], f"Earned income of {'you' if who == 'You' else 'your spouse'} (wages in box 1 plus Schedule SE line 3, less half of SE tax; not counting dependent care benefits)")
    fact(f"/care/hasBenefits{who}", gt(csum(f"{X}/box10{who}"), dollar(0)), ["care.benefits"], "Has W-2 box 10 benefits")
fact("/form2441/qualifyingPersons", cnt(f"{DP}/careQualifyingPerson"), ["care.qualifying_person"], "Number of qualifying persons")
fact("/care/expensesTotal", csum(f"{DP}/careCounted"), ["care.expenses"], "Care expenses for qualifying persons")
fact("/care/any", any_(gt(D("/care/expensesTotal"), dollar(0)), gt(csum(f"{X}/box10"), dollar(0))), ["care.expenses", "care.benefits"], "Care expenses or W-2 box 10 benefits")
anyCare = D("/care/any")
asked_if("/careProviderQualifies", anyCare, ["care.conditions"],
         "Was every care provider someone other than your spouse, the child's parent, a person you can claim as a dependent, or your child under 19, "
         "and do you have each provider's name, address and taxpayer ID? (The care must have let you, and your spouse, work or look for work.)", default=TRUE)
asked_if("/spouseStudentOrDisabled", all_(anyCare, mfj), ["care.expenses"], "Was you or your spouse a full-time student or disabled in 2026 (which counts deemed earned income)?")
asked_if("/priorYearCareExpenses", anyCare, ["care.expenses"], "Did you pay any 2025 care expenses in 2026 (Form 2441 line 9b)?")
asked_if("/dependentCareBenefitSpecialCases", gt(csum(f"{X}/box10"), dollar(0)), ["care.benefits"],
         "About your W-2 box 10 benefits: did you use a 2025 carryover or grace-period amount, forfeit any amount, does your plan's limit fall below $7,500, "
         "or are any benefits from your own business or partnership?")
fact("/stops/careProvider", not_(D("/careProviderQualifies")), ["care.conditions"], "A care provider who doesn't qualify, or no provider ID: the credit isn't allowed for that care (not split here)")
fact("/stops/careMarriedSeparate", all_(anyCare, mfs), ["care.conditions"], "Married filing separately with care expenses or benefits: the lived-apart exception is not encoded")
fact("/stops/careSpecialCases", any_(D("/spouseStudentOrDisabled"), D("/priorYearCareExpenses"), D("/dependentCareBenefitSpecialCases"),
                                     gt(cnt(f"{DP}/careDisabledPerson"), I(0))),
     ["care.expenses", "care.benefits", "care.qualifying_person"],
     "Student or disabled spouse, prior-year expenses, benefit carryover or forfeit, own-business benefits, or care for a disabled person 13 or older: not encoded")
DCB = DC["benefit_exclusion"]
fact(F2 + "12", rnd(csum(f"{X}/box10")), ["care.benefits"], "Line 12: W-2 box 10 dependent care benefits")
fact(F2 + "15", D(F2 + "12"), ["care.benefits"], "Line 15 (lines 13 and 14 are special cases that stop)")
fact(F2 + "16", rnd(D("/care/expensesTotal")), ["care.benefits"], "Line 16: qualified care expenses for 2026")
fact(F2 + "17", lesser(D(F2 + "15"), D(F2 + "16")), ["care.benefits"], "Line 17")
fact(F2 + "18", rnd(D("/care/earnedIncomeYou")), ["care.benefits"], "Line 18: your earned income")
fact(F2 + "19", switch((mfj, rnd(D("/care/earnedIncomeSpouse"))), (TRUE, D(F2 + "18"))), ["care.benefits"], "Line 19: your spouse's earned income (joint), else line 18")
fact(F2 + "20", greater(lesser(D(F2 + "17"), D(F2 + "18"), D(F2 + "19")), dollar(0)), ["care.benefits"], "Line 20: smallest of lines 17, 18, 19")
fact(F2 + "21", dollar(DCB["value"]), ["care.benefits"], "Line 21: $7,500")
fact(F2 + "25", lesser(D(F2 + "20"), D(F2 + "21")), ["care.benefits"], "Line 25: excluded benefits")
fact(F2 + "26", greater(sub(D(F2 + "15"), D(F2 + "25")), dollar(0)), ["care.benefits"], "Line 26: taxable benefits (to Form 1040 line 1e)")
EL = DC["expense_limit"]
fact(F2 + "27", switch((gte(D("/form2441/qualifyingPersons"), I(2)), dollar(EL["two"])), (TRUE, dollar(EL["one"]))), ["care.expenses", "care.benefits"], "Line 27: $3,000 ($6,000 for two or more)")
fact(F2 + "29", greater(sub(D(F2 + "27"), D(F2 + "25")), dollar(0)), ["care.benefits"], "Line 29: line 27 less line 28 (line 28 = line 25)")
fact(F2 + "30", greater(sub(D(F2 + "16"), D(F2 + "25")), dollar(0)), ["care.benefits"], "Line 30: expenses not paid with excluded benefits")
fact(F2 + "31", lesser(D(F2 + "29"), D(F2 + "30")), ["care.benefits"], "Line 31")
fact("/form1040/line1e", switch((gt(D(F2 + "12"), dollar(0)), D(F2 + "26")), (TRUE, dollar(0))), ["care.benefits"], "Form 1040 line 1e: taxable dependent care benefits (Form 2441 line 26)")
fact("/stops/careBenefitsBothSpouses", all_(gt(D(F2 + "26"), dollar(0)), D("/care/hasBenefitsYou"), D("/care/hasBenefitsSpouse")), ["care.benefits"],
     "Taxable dependent care benefits from both spouses' W-2s: splitting them for lines 4 and 5 is not encoded")
fact(F2 + "3", switch((gt(D(F2 + "12"), dollar(0)), D(F2 + "31")), (TRUE, lesser(D(F2 + "16"), D(F2 + "27")))), ["care.expenses"],
     "Line 3: expenses, at most $3,000 ($6,000 for two or more), or line 31 with benefits")
fact(F2 + "4", add(D(F2 + "18"), switch((not_(D("/care/hasBenefitsSpouse")), D("/form1040/line1e")), (TRUE, dollar(0)))), ["care.expenses"], "Line 4: your earned income")
fact(F2 + "5", switch((mfj, add(D(F2 + "19"), switch((not_(D("/care/hasBenefitsYou")), D("/form1040/line1e")), (TRUE, dollar(0))))), (TRUE, D(F2 + "4"))),
     ["care.expenses"], "Line 5: your spouse's earned income (joint), else line 4")
fact(F2 + "6", switch((not_(anyCare), dollar(0)), (TRUE, greater(lesser(D(F2 + "3"), D(F2 + "4"), D(F2 + "5")), dollar(0)))), ["care.expenses"], "Line 6: smallest of lines 3, 4, 5")
fact(F2 + "7", D("/adjustedGrossIncome"), ["care.rate"], "Line 7: AGI")
RT = DC["rate"]
def dc_rate(agi, st):   # same as tools/check_params_family.py, which checks it row by row against the printed table
    r = RT["start"]
    if agi > RT["first_threshold"]:
        r = max(RT["middle"], RT["start"] - 0.01 * -(-(agi - RT["first_threshold"]) // RT["first_step"]))
    t2, s2 = RT["second_threshold"][st], RT["second_step"][st]
    if agi > t2 and agi > RT["first_threshold"] + (RT["start"] - RT["middle"]) / 0.01 * RT["first_step"] or (RT["start"] == RT["middle"] and agi > t2):
        r = max(RT["floor"], RT["middle"] - 0.01 * -(-(agi - max(t2, RT["first_threshold"])) // s2))
    return round(r, 2)
def rate_switch(st):
    cases, prev = [], None
    for k in range(1, 1000):
        hi = k * 1000; r = dc_rate(hi - 0.5, st)
        if prev is not None and r != prev[1]:
            cases.append((lte(D(F2 + "7"), dollar(prev[0])), rational(prev[1])))
        prev = (hi, r)
        if r == RT["floor"]:
            break
    return switch(*cases, (TRUE, rational(RT["floor"])))
fact(F2 + "8", switch((mfj, rate_switch("mfj")), (TRUE, rate_switch("other"))), ["care.rate"], "Line 8: credit rate from the line 8 table")
fact(F2 + "9a", switch((not_(anyCare), dollar(0)), (TRUE, rnd(mul(D(F2 + "6"), D(F2 + "8"))))), ["care.rate"], "Line 9a: line 6 times line 8")
fact(F2 + "10", greater(sub(D("/form1040/line18"), D("/schedule3/line1")), dollar(0)), ["care.limit"], "Line 10: Credit Limit Worksheet (Form 1040 line 18 less Schedule 3 line 1)")
fact(F2 + "11", lesser(D(F2 + "9a"), D(F2 + "10")), ["care.limit"], "Line 11: credit for child and dependent care expenses")
fact("/schedule3/line2", switch((not_(anyCare), dollar(0)), (TRUE, D(F2 + "11"))), ["care.limit"], "Schedule 3 line 2: child and dependent care credit (Form 2441 line 11)")

# Schedule 8812
S8 = "/schedule8812/line"
CT = FM["ctc"]
fact(S8 + "4", cnt(f"{DP}/ctcChild"), ["ctc.child"], "Line 4: qualifying children under 17 with the required SSN")
asked_if("/ctcFilerSsn", gt(D(S8 + "4"), I(0)), ["ctc.child"],
         "Do you (or your spouse, on a joint return) have an SSN valid for work issued by the return's due date, and does the other spouse have an SSN or ITIN?", default=TRUE)
fact("/stops/ctcFilerSsn", not_(D("/ctcFilerSsn")), ["ctc.child"], "No filer SSN for the child tax credit: how the children then count is not encoded")
fact(S8 + "5", mul(D(S8 + "4"), dollar(CT["per_child"])), ["ctc.child"], "Line 5: line 4 times $2,200")
fact(S8 + "6", cnt(f"{DP}/odcDependent"), ["ctc.other_dependents"], "Line 6: other dependents")
fact(S8 + "7", mul(D(S8 + "6"), dollar(FM["odc"]["per_dependent"])), ["ctc.other_dependents"], "Line 7: line 6 times $500")
fact(S8 + "8", add(D(S8 + "5"), D(S8 + "7")), ["ctc.child", "ctc.other_dependents"], "Line 8")
fact(S8 + "3", D("/adjustedGrossIncome"), ["ctc.phaseout"], "Lines 1-3: modified AGI (AGI; excluded foreign and Puerto Rico income are not encoded)")
PH = FM["ctc_phaseout"]
fact(S8 + "9", switch((mfj, dollar(PH["mfj"])), (TRUE, dollar(PH["other"]))), ["ctc.phaseout"], "Line 9: $400,000 joint, $200,000 others")
fact(S8 + "10", mul(ceil_steps(greater(sub(D(S8 + "3"), D(S8 + "9")), dollar(0)), 1000), rational(1000)), ["ctc.phaseout"], "Line 10: line 3 over line 9, rounded up to a multiple of $1,000")
fact(S8 + "11", mul(D(S8 + "10"), rational(FM["ctc_phaseout_rate"]["rate"])), ["ctc.phaseout"], "Line 11: 5% of line 10")
fact(S8 + "12", greater(sub(D(S8 + "8"), D(S8 + "11")), dollar(0)), ["ctc.phaseout"], "Line 12")
fact(S8 + "13", greater(sub(D("/form1040/line18"), D("/schedule3/line1"), D("/schedule3/line2"), D("/schedule3/line3")), dollar(0)), ["ctc.limit", "edu.order_with_ctc"],
     "Line 13: Credit Limit Worksheet A (Form 1040 line 18 less Schedule 3 lines 1 and 2)")
fact(S8 + "14", switch((eq(D(S8 + "8"), dollar(0)), dollar(0)), (TRUE, lesser(D(S8 + "12"), D(S8 + "13")))), ["ctc.limit"], "Line 14: child tax credit and credit for other dependents")
fact(S8 + "16a", greater(sub(D(S8 + "12"), D(S8 + "14")), dollar(0)), ["actc.lines"], "Line 16a: line 12 less line 14")
fact(S8 + "16b", mul(D(S8 + "4"), dollar(CT["refundable_per_child"])), ["actc.lines"], "Line 16b: line 4 times $1,700")
fact(S8 + "17", lesser(D(S8 + "16a"), D(S8 + "16b")), ["actc.lines"], "Line 17")
fact(S8 + "18a", rnd(D("/credits/earnedIncome")), ["actc.earned_income"], "Line 18a: earned income")
fact(S8 + "19", greater(sub(D(S8 + "18a"), dollar(FM["actc_earned_floor"]["value"])), dollar(0)), ["actc.lines"], "Line 19: line 18a over $2,500")
fact(S8 + "20", rnd(mul(D(S8 + "19"), rational(FM["actc_rate"]["rate"]))), ["actc.lines"], "Line 20: 15% of line 19")
fact(S8 + "partIIB", all_(gte(D(S8 + "16b"), dollar(FM["actc_three_children"]["value"])), lt(D(S8 + "20"), D(S8 + "17"))), ["actc.lines"],
     "Part II-B applies: three or more children and line 20 less than line 17")
fact(S8 + "21", rnd(add(csum(f"{X}/box4"), csum(f"{X}/box6"), sub(D(F8959 + "7"), D(F8959 + "24")), mul(D(F9 + "18"), rational("1/2")))), ["actc.line21"],
     "Line 21: W-2 boxes 4 and 6, plus Additional Medicare Tax on wages, less Additional Medicare Tax withheld, plus half the Additional Medicare Tax on SE income")
fact(S8 + "22", D("/schedule1/line15"), ["actc.lines"], "Line 22: Schedule 1 line 15 (the Schedule 2 tip and uncollected taxes are not encoded)")
fact(S8 + "23", add(D(S8 + "21"), D(S8 + "22")), ["actc.lines"], "Line 23")
fact(S8 + "24", add(D("/form1040/line27a"), D("/schedule3/line11")), ["actc.lines"], "Line 24: EIC plus excess social security tax")
fact(S8 + "25", greater(sub(D(S8 + "23"), D(S8 + "24")), dollar(0)), ["actc.lines"], "Line 25")
fact(S8 + "26", greater(D(S8 + "20"), D(S8 + "25")), ["actc.lines"], "Line 26: larger of line 20 or 25")
fact(S8 + "27", switch((D(S8 + "partIIB"), lesser(D(S8 + "17"), D(S8 + "26"))), (TRUE, lesser(D(S8 + "17"), D(S8 + "20")))), ["actc.lines"],
     "Line 27: additional child tax credit")

# EIC
E = "/eic/"
fact(E + "children", cnt(f"{DP}/eicChild"), ["eic.qualifying_child"], "EIC qualifying children with valid SSNs")
fact(E + "investmentIncome", add(D("/form1040/line2a"), D("/form1040/line2b"), D("/form1040/line3b"), greater(D("/form1040/line7a"), dollar(0)), D("/scheduleE/eicRoyalty"), D("/scheduleE/eicPassive")),
     ["eic.investment_income"], "Investment income: Form 1040 lines 2a, 2b, 3b and 7a (a loss counts as 0)")
def by_n(f):   # f(n) -> expression; picks by number of EIC children (3 means 3 or more)
    n = D(E + "children")
    return switch((eq(n, I(0)), f(0)), (eq(n, I(1)), f(1)), (eq(n, I(2)), f(2)), (TRUE, f(3)))
fact(E + "threshold", by_n(lambda n: switch((mfj, dollar(EP["threshold_mfj"][n])), (TRUE, dollar(EP["threshold_other"][n])))), ["eic.table"],
     "Phase-out start for this number of children and filing status")
def eic_table(x, n):
    """The EIC Table amount for one $50 row: the rates applied to the middle of the row. Rows that hold the end
    of the phase-in or the start of the phase-out get the maximum credit, and the row that holds the completed
    phase-out amount uses the middle of the part below it (the table's * rows); nothing is due from there on.
    The sum is kept in ten-thousandths of a dollar so cents rounding can't move a .4975 up to .50."""
    lo = mul(floor_steps(x, 50), rational(50))
    hi = add(lo, dollar(50))
    done = switch((mfj, dollar(EP["completed_mfj"][n])), (TRUE, dollar(EP["completed_other"][n])))
    mid = switch((gt(hi, done), mul(add(lo, done), rational("1/2"))), (TRUE, add(lo, dollar(25))))
    S = 10000
    midS = mul(mid, rational(S))
    up = switch((gt(hi, dollar(EP["earned_amount"][n])), dollar(EP["max_credit"][n] * S)),
                (TRUE, lesser(mul(midS, rational(EP["credit_rate"][n])), dollar(EP["max_credit"][n] * S))))
    down = switch((lt(lo, D(E + "threshold")), dollar(0)), (TRUE, mul(sub(midS, mul(D(E + "threshold"), rational(S))), rational(EP["phaseout_rate"][n]))))
    return switch((lt(x, dollar(1)), dollar(0)), (gte(x, done), dollar(0)),
                  (TRUE, greater(floor_steps(add(sub(up, down), dollar(S // 2)), S), dollar(0))))
fact(E + "byEarnedIncome", by_n(lambda n: eic_table(D("/credits/earnedIncome"), n)), ["eic.table"], "EIC Table amount for earned income")
fact(E + "byAgi", by_n(lambda n: eic_table(D("/adjustedGrossIncome"), n)), ["eic.table"], "EIC Table amount for AGI")
fact(E + "tentative", switch((all_(not_(eq(D("/adjustedGrossIncome"), D("/credits/earnedIncome"))), gte(D("/adjustedGrossIncome"), D(E + "threshold"))),
                              lesser(D(E + "byEarnedIncome"), D(E + "byAgi"))), (TRUE, D(E + "byEarnedIncome"))), ["eic.table"],
     "EIC before the eligibility tests: the smaller of the two lookups when AGI is at or over the phase-out start")
maybe = gt(D(E + "tentative"), dollar(0))
askEic = all_(complete(D("/adjustedGrossIncome")), complete(D(E + "tentative")), maybe)   # no EIC questions until AGI and earned income are known
asked_if("/eicFilerConditions", askEic, ["eic.filer"],
         "For the earned income credit: do you (and your spouse, on a joint return) have SSNs valid for work issued by the due date, were you U.S. citizens or "
         "resident aliens all year, and are you not filing Form 2555 (foreign earned income)?", default=TRUE)
asked_if("/eicQualifyingChildOfAnother", askEic, ["eic.filer"], "Could you (or your spouse) be the qualifying child of another taxpayer for 2026?")
asked_if("/eicChildlessAgeHome", all_(askEic, eq(D(E + "children"), I(0))), ["eic.no_child"],
         "With no EIC qualifying child: were you (or your spouse) at least 25 and under 65 at the end of 2026, and was your main home in the United States for more than half the year?",
         default=TRUE)
fact(E + "filerEligible", all_(D("/eicFilerConditions"), not_(D("/eicQualifyingChildOfAnother")), not_(mfs),
                               lte(D(E + "investmentIncome"), dollar(EP["investment_income_limit"]["value"])),
                               any_(gt(D(E + "children"), I(0)), all_(D("/eicChildlessAgeHome"), not_(D("/canBeClaimedAsDependent"))))),
     ["eic.filer", "eic.investment_income", "eic.no_child"], "Eligible for the EIC")
fact("/stops/eicSeparatedSpouse", all_(mfs, gt(D(E + "children"), I(0)), maybe), ["eic.filer"],
     "Married filing separately with an EIC qualifying child: the separated-spouse rule is not encoded")
fact("/form1040/line27a", switch((not_(maybe), dollar(0)), (D(E + "filerEligible"), D(E + "tentative")), (TRUE, dollar(0))), ["eic.table", "eic.filer"],
     "Form 1040 line 27a: earned income credit")
# Only below the EIC income limit: above it the U.S.-home question isn't asked, so no child counts and the
# comparison would fire for every family (a false "no valid SSN" warning).
fact("/flags/eicChildWithoutSsn", all_(lt(D("/adjustedGrossIncome"), dollar(EMAX)), gt(cnt(f"{DP}/eicCandidate"), D(E + "children"))), ["eic.qualifying_child"],
     "A child who meets the EIC tests but has no valid SSN (or didn't live with you in the U.S.) doesn't count toward the EIC")

# Form 1040 lines 19-22, 28
fact("/form1040/line19", D(S8 + "14"), ["ctc.limit"], "Form 1040 line 19: child tax credit and credit for other dependents (Schedule 8812 line 14)")
fact("/schedule3/line8", add(D("/schedule3/line1"), D("/schedule3/line2"), D("/schedule3/line3"), D("/schedule3/line6b")), ["tax.credits_lines", "edu.credit_limit", "mtc.line25"], "Schedule 3 line 8: lines 1, 2 and 3, plus line 7 (only line 6b, the prior-year minimum tax credit; other credits stop)")
fact("/form1040/line20", D("/schedule3/line8"), ["tax.credits_lines"], "Form 1040 line 20: Schedule 3 line 8")
fact("/form1040/line21", add(D("/form1040/line19"), D("/form1040/line20")), ["tax.credits_lines"], "Form 1040 line 21: lines 19 and 20")
fact("/form1040/line22", greater(sub(D("/form1040/line18"), D("/form1040/line21")), dollar(0)), ["tax.credits_lines"], "Form 1040 line 22: line 18 less line 21")
fact("/form1040/line28", D(S8 + "27"), ["actc.lines"], "Form 1040 line 28: additional child tax credit (Schedule 8812 line 27)")
STOPS += ["dependentTieBreaker", "dependentAbroad", "otherEarnedIncome", "scheduleTwoPartOne", "otherNonrefundableCredits", "careProvider",
          "careMarriedSeparate", "careSpecialCases", "careBenefitsBothSpouses", "ctcFilerSsn", "eicSeparatedSpouse"]
if not Y25:   # Schedule 3-A is new for 2026
    refundables = add(D("/form1040/line27a"), D("/form1040/line28"), D("/form1040/line29"))
    asked_if("/publicBenefitEligible", all_(complete(refundables), gt(refundables, dollar(0))), ["refund.public_benefit", "aotc.public_benefit"],
             "Are you (or your spouse, on a joint return) a U.S. citizen, U.S. national or qualified alien? (Schedule 3-A: needed for the refundable EIC, additional child tax credit and American opportunity credit)",
             default=TRUE)
    fact("/stops/publicBenefitNotEligible", not_(D("/publicBenefitEligible")), ["refund.public_benefit", "aotc.public_benefit"], "Schedule 3-A (no qualified status for the refundable credits) is not encoded")
    STOPS += ["publicBenefitNotEligible"]
exec((ROOT / "tools" / "graph_layers_17_19.py").read_text())
fact("/stops/any", any_(*[D(f"/stops/{s}") for s in STOPS]), [], "Any situation outside what this graph encodes")

# ---------- write ----------
out = ROOT / "graph" / ("ty2025" if Y25 else ""); out.mkdir(exist_ok=True)
for mod, facts in FACTS.items():
    xml = (f'<?xml version="1.0" encoding="UTF-8"?>\n<!-- GENERATED by tools/build_graph.py from params/ty{TY}.yaml. '
           f"Rule ids in [brackets] resolve to rules/{'ty2025/' if Y25 else ''}*.yaml. -->\n<FactDictionaryModule>\n  <Facts>\n"
           + "\n".join("    " + f for f in facts) + "\n  </Facts>\n</FactDictionaryModule>\n")
    (out / f"{mod}.xml").write_text(xml)
    print(f"{out.relative_to(ROOT)}/{mod}.xml: {len(facts)} facts")
if Y25:   # the engine moves its own labels to 2025 with the same maps
    import json, year2025
    (out / "year_map.json").write_text(json.dumps({"amounts": year2025.AMOUNTS, "years": year2025.YEARS, "lines": year2025.LINES, "formRefs": year2025.FORM_REFS}, indent=1))
# layer 16: the Form 2210 / Form 1040-ES amounts, dates and rate periods for mcp/estimated_tax.mjs (dated payments and day
# counts are figured there, not in the graph)
import json as _json
(out / "estimated_tax.json").write_text(_json.dumps({"taxYear": int(TY), **P["estimated_tax"]}, indent=1, default=str))
print(f"{out.relative_to(ROOT)}/estimated_tax.json")
