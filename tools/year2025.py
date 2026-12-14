"""Moving 2026 text to tax year 2025: years back one, 2026 dollar amounts to their 2025 values,
and 2026 line numbers to the 2025 forms' numbers. Used by port_rules_2025.py and build_graph.py."""
import re
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
P26 = yaml.safe_load((ROOT / "params/ty2026.yaml").read_text())
P25 = yaml.safe_load((ROOT / "params/ty2025.yaml").read_text())


def _leaves(d, pre=()):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from _leaves(v, pre + (k,))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from _leaves(v, pre + (i,))
    elif isinstance(d, (int, float)) and not isinstance(d, bool):
        yield pre, d


def money(x):
    return f"${x:,.2f}" if not float(x).is_integer() else f"${x:,.0f}"


_a, _b = dict(_leaves(P26)), dict(_leaves(P25))
AMOUNTS = {}
for k, v in _a.items():
    if k in _b and _b[k] != v and v >= 100 and "tax_year" not in k and k[0] != "amt_credit":   # amt_credit holds the prior year's amounts (2025 values in 2026)
        m26, m25 = money(v), money(_b[k])
        AMOUNTS[m26] = None if AMOUNTS.get(m26, m25) != m25 else m25   # None = ambiguous, left alone
# an amount that stays the same somewhere else in the params (like the $150,000 estimated-tax AGI line) is ambiguous too
_same = {money(v) for k, v in _a.items() if k in _b and _b[k] == v and isinstance(v, (int, float)) and v >= 100}
AMOUNTS = {k: v for k, v in AMOUNTS.items() if v and k not in _same}
# 2021 -> 2020: the Roth IRA five-year start ("for 2021 or earlier" in 2026 is "for 2020 or earlier" in 2025)
YEARS = {"2027": "2026", "2026": "2025", "2025": "2024", "1962": "1961", "1961": "1960", "2021": "2020"}


def back_a_year(s):
    return re.sub(r"\b(" + "|".join(YEARS) + r")\b", lambda m: YEARS[m.group(1)], s)


def swap_amounts(s):
    return re.sub(r"\$\d{1,3}(?:,\d{3})*(?:\.\d\d)?", lambda m: AMOUNTS.get(m.group(0), m.group(0)), s)


# 2026 line -> 2025 line, by form. Internal fact paths keep the 2026 numbers; only labels change.
LINES = {
    "schedule1A": {"5": "4c", "8": "6", "9": "7", "12": "10", "13": "11", "15": "13", "20": "14c", "21": "15", "25": "19",
                   "27": "21", "28": "22", "29": "23", "30": "24", "33": "27", "34": "28", "36": "30", "39": "33", "40": "34",
                   "41": "35", "42a": "36a", "42b": "36b", "43": "37", "44": "38"},
    "scheduleA": {"14": "13", "15": "14", "16": "15", "17": "16", "18": "17"},
    "form1040": {"13a": "13b", "13b": "13a"},
    # 2026 moved the self-employment part (Part II in 2025) after the RRTA part
    "form8959": {"13": "8", "14": "9", "15": "10", "16": "11", "17": "12", "18": "13"},
    # 2025 Schedule 2: the 10% early-payout tax is line 8, Additional Medicare Tax is all on line 11, uncollected tax line 13
    "schedule2": {"5": "8", "6": "12", "17b": "11", "17c": "13", "13c": "17c"},
    # 2025 Form 8995 has no minimum-deduction line: the carryforwards are lines 16 and 17
    "form8995": {"18": "16", "19": "17"},
}
# "<form> line N" in running text, mapped wherever it appears
FORM_REFS = {"Schedule 1-A": "schedule1A", "Schedule A": "scheduleA", "Form 8959": "form8959", "Schedule 2": "schedule2", "Form 8995": "form8995"}


NUM = r"\d+[a-z]?"
SEP = r"(?:,? and |, |-| or | through )"


def _seq(text, m):
    """Relabel every line number in '4, 7, 10 and 15' or '14-16' in one pass, so 18->17 never becomes 16."""
    return re.sub(NUM, lambda x: m.get(x.group(0), x.group(0)), text)


def relabel(s, form):
    m = LINES[form]
    return re.sub(rf"\b([Ll]ines? )({NUM}(?:{SEP}{NUM})*)\b", lambda x: x.group(1) + _seq(x.group(2), m), s)


def relabel_refs(s, skip=None):
    """'Schedule 2 line 5' -> 'Schedule 2 line 8', 'Form 1040 line 13a' -> '... line 13b', and so on.
    skip: a form whose lines the caller relabels itself (so no number is moved twice)."""
    def one(m):
        form = FORM_REFS[m.group(1)]
        if form == skip:
            return m.group(0)
        return f"{m.group(1)}{m.group(2) or ''}{m.group(3)} " + _seq(m.group(4), LINES[form])
    return re.sub(rf"\b(Schedule 1-A|Schedule A|Form 8959|Schedule 2|Form 8995)( \(Form 1040\))?(,? lines?) ({NUM}(?:{SEP}{NUM})*)\b", one, s)


def swap_13ab(s):
    """Form 1040 lines 13a and 13b trade places between 2025 and 2026 (no other form here has a line 13a/13b)."""
    return re.sub(r"\b(lines?|Line) 13([ab])\b", lambda m: f"{m.group(1)} 13{'b' if m.group(2) == 'a' else 'a'}", s)


def to2025(s, skip=None):
    return swap_13ab(relabel_refs(swap_amounts(back_a_year(s)), skip))
