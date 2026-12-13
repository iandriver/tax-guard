#!/usr/bin/env python3
"""
Year-over-year IRS change finder.

Compares two editions of the same IRS document (last year's and this year's, or a
draft and its final) and lists what changed, in three kinds:

  renumbered  a form line that kept its meaning but got a new number (5d -> 5e)
  amount      a dollar figure whose surrounding words stayed the same ($15,750 -> $16,100)
  added/removed/reworded  form lines with no partner, or whose words changed

How it pairs things up: every form line (or, for instructions and publications, every
sentence with a dollar amount) is reduced to a "shape" with the numbers, years and
line references blanked out. Two editions' items are paired when their shapes match
closely. Then the blanks are compared: a different line number = renumbered, a
different dollar amount = amount change.

Standard library + pdftotext only.

  python3 tools/year_diff.py OLD.pdf NEW.pdf            # one pair, human-readable
  python3 tools/year_diff.py OLD.pdf NEW.pdf --json     # one pair, JSON
"""
import difflib, json, re, subprocess, sys
from decimal import Decimal

LABEL = re.compile(r"^(?:\s*|.{1,50}?\s{2,})(\d{1,2}[a-z]?|[a-z])\s{1,10}([A-Z(“\"].*)$")
MONEY = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(\.\d{2})?")
PCT = re.compile(r"(\d+(?:\.\d+)?)\s?%")
YEAR = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
LINEREF = re.compile(r"\b(lines?|line)\s+(\d{1,2}[a-z]?)\b", re.I)


def text(pdf, layout):
    args = ["pdftotext"] + (["-layout"] if layout else []) + [str(pdf), "-"]
    t = subprocess.run(args, capture_output=True, text=True).stdout
    pages = t.split("\f")
    if pages and "early release draft" in pages[0].lower():   # IRS draft cover sheet
        pages = pages[1:]
    t = "\f".join(pages)
    t = re.sub(r"DRAFT\s*[—-]\s*DO NOT FILE", " ", t)
    t = t.replace("’", "'").replace("­", "")
    return t


def shape(s):
    """The words of an item with every number-like thing blanked."""
    s = s.lower()
    s = re.sub(r"(\s?\.){2,}", " ", s)              # dot leaders
    s = MONEY.sub("$#", s)
    s = PCT.sub("#%", s)
    s = YEAR.sub("YYYY", s)
    s = LINEREF.sub(lambda m: m.group(1) + " L", s)
    s = re.sub(r"\b(through|and|or|to)\s+\d{1,2}[a-z]?\b", r"\1 L", s)
    s = re.sub(r"\b\d{1,2}[a-z]?\s*$", "", s)        # trailing box label
    s = re.sub(r"\d+(?:[.,]\d+)*", "#", s)
    return re.sub(r"\s+", " ", s).strip()


def money(s):
    return [Decimal((a + (c or "")).replace(",", "")) for a, c in MONEY.findall(s)]


# ---------- forms: line items ----------

def form_lines(pdf):
    """[(label, text)] in reading order. Sub-letters inherit the last number (a -> 5a)."""
    items, cur_num, cur, body_col = [], None, None, 0
    for raw in text(pdf, layout=True).splitlines():
        m = LABEL.match(raw)
        if m:
            lab, rest = m.group(1), m.group(2)
            if lab.isalpha():
                if cur_num is None:
                    m = None
                else:
                    lab = cur_num + lab
            else:
                n = int(re.match(r"\d+", lab).group())
                if n == 0 or n > 80:
                    m = None
                else:
                    cur_num = str(n)
        if m:
            cur = [lab, rest]
            body_col = m.start(2)
            items.append(cur)
        elif re.match(r"\s*(Part [IVX]+\b|Caution|Section [A-Z]\b|For (?:Paperwork|Privacy)|TREASURY/IRS|(Schedule|Form) [\w-]+ \(Form \d+\)|Form \d+\S* \(\d{4}\)|Page \d)", raw):
            cur = None
        elif cur is not None and raw.strip():
            # Continuation text: only what sits in the line-text column, so margin
            # side-headings ("Married filing jointly", "Gifts to Charity") stay out.
            part = raw[max(0, body_col - 4):].strip()
            if part:
                cur[1] += " " + part
    # Keep the first occurrence of each label (later pages can reuse numbers in worksheets).
    seen, out = set(), []
    for lab, t in items:
        if lab in seen:
            continue
        seen.add(lab)
        out.append((lab, re.sub(r"\s+", " ", t)[:400]))
    return out


def _sim(a, b, cutoff):
    if not a or not b:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if (len(a) <= 120 or len(b) <= 120) and (sm.real_quick_ratio() < cutoff or sm.quick_ratio() < cutoff):
        return 0.0
    r = sm.ratio()
    if r < cutoff and len(a) > 120 and len(b) > 120:
        # A line's opening words are its identity; table text after them is noisy.
        r = max(r, difflib.SequenceMatcher(None, a[:100], b[:100], autojunk=False).ratio() - 0.02)
    return r if r >= cutoff else 0.0


def _closeness(ma, mb):
    import math
    if len(ma) != len(mb) or not ma:
        return 0.0
    d = []
    for a, b in zip(ma, mb):
        if a == b:
            d.append(0.0)
        elif a > 0 and b > 0:
            d.append(abs(math.log(float(b) / float(a))))
        else:
            d.append(3.0)
    return 1.0 / (1.0 + 10 * sum(d) / len(d))


def _align(n, m, score):
    """Order-keeping pairing of n and m items maximizing the total score (> 0 only)."""
    S = [[score(i, j) for j in range(m)] for i in range(n)]
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best = max(D[i + 1][j], D[i][j + 1])
            if S[i][j] > 0:
                best = max(best, S[i][j] + D[i + 1][j + 1])
            D[i][j] = best
    out, i, j = [], 0, 0
    while i < n and j < m:
        if S[i][j] > 0 and abs(D[i][j] - (S[i][j] + D[i + 1][j + 1])) < 1e-12:
            out.append((i, j)); i += 1; j += 1
        elif D[i][j] == D[i + 1][j]:
            i += 1
        else:
            j += 1
    return out


def pair(old, new, key, cutoff):
    """Order-keeping alignment (like a text diff, but each 'character' is a whole line):
    the pairing that maximizes total similarity without crossing. Then lines that moved
    are paired among the leftovers if they match closely. Returns [(i_old, j_new, ratio)]."""
    so = [shape(key(x)) for x in old]
    sn = [shape(key(x)) for x in new]
    n, m = len(so), len(sn)
    S = [[_sim(so[i], sn[j], cutoff) for j in range(m)] for i in range(n)]
    D = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            best = max(D[i + 1][j], D[i][j + 1])
            if S[i][j]:
                # Score above the cutoff only, so one exact match beats two weak ones.
                best = max(best, (S[i][j] - cutoff + 0.02) + D[i + 1][j + 1])
            D[i][j] = best
    out, i, j = [], 0, 0
    while i < n and j < m:
        if S[i][j] and abs(D[i][j] - ((S[i][j] - cutoff + 0.02) + D[i + 1][j + 1])) < 1e-9:
            out.append((i, j, S[i][j])); i += 1; j += 1
        elif D[i][j] == D[i + 1][j]:
            i += 1
        else:
            j += 1
    ui = {a for a, _, _ in out}; uj = {b for _, b, _ in out}
    moved = sorted(((S[a][b], a, b) for a in range(n) for b in range(m)
                    if a not in ui and b not in uj and S[a][b] >= max(cutoff, 0.85)), reverse=True)
    for r, a, b in moved:
        if a in ui or b in uj:
            continue
        ui.add(a); uj.add(b); out.append((a, b, r))
    return sorted(out)


def diff_form(old_pdf, new_pdf):
    old, new = form_lines(old_pdf), form_lines(new_pdf)
    pairs = pair(old, new, key=lambda x: x[1], cutoff=0.72)
    res = {"renumbered": {}, "amounts": [], "reworded": [], "added": [], "removed": []}
    pi = {i for i, _, _ in pairs}; pj = {j for _, j, _ in pairs}
    pj_of = {i: j for i, j, _ in pairs}
    res["renumbered_check"] = {}
    for i, j, r in pairs:
        (lo, to), (ln, tn) = old[i], new[j]
        if lo != ln:
            # Short, generic lines ("Add lines 19 and 20") pair with anything alike; trust
            # them only when a neighbouring line paired with the neighbour on the other side.
            generic = len(re.findall(r"[a-z]{3,}", shape(tn))) < 5
            anchored = pj_of.get(i - 1) == j - 1 or pj_of.get(i + 1) == j + 1
            if generic and not anchored:
                res["renumbered_check"][ln] = lo
            else:
                res["renumbered"][ln] = lo                 # new label -> old label
        mo, mn = money(to), money(tn)
        if len(mo) == len(mn):
            for a, b in zip(mo, mn):
                if a != b:
                    res["amounts"].append({"old": str(a), "new": str(b), "line": ln, "text": tn[:120]})
        if r < 0.97:
            res["reworded"].append({"old_line": lo, "new_line": ln, "similarity": round(r, 2),
                                    "old": to[:160], "new": tn[:160]})
    res["added"] = [{"line": l, "text": t[:120]} for k, (l, t) in enumerate(new) if k not in pj]
    res["removed"] = [{"line": l, "text": t[:120]} for k, (l, t) in enumerate(old) if k not in pi]
    res["counts"] = {"old_lines": len(old), "new_lines": len(new), "paired": len(pairs)}
    return res


# ---------- instructions, publications, revenue procedures: sentences with amounts ----------

def sentences(pdf):
    t = re.sub(r"\s+", " ", text(pdf, layout=False))
    parts = re.split(r"(?<=[.;:])\s+(?=[A-Z(])", t)
    out = []
    for s in parts:
        if MONEY.search(s) and len(s) < 600:
            out.append(s.strip())
    # Tables (rate schedules, revenue procedure tables) don't form sentences:
    # also take each printed row that holds an amount, with its row text.
    for row in text(pdf, layout=True).splitlines():
        if MONEY.search(row):
            out.append("ROW " + re.sub(r"\s+", " ", row).strip())
    return out


def _wordy(s):
    """At least two real words once numbers are blanked (skips grids of figures)."""
    return len([w for w in re.findall(r"[a-z]{3,}", shape(s)) if w != "row"]) >= 2


def diff_text(old_pdf, new_pdf):
    old = [s for s in sentences(old_pdf) if _wordy(s)]
    new = [s for s in sentences(new_pdf) if _wordy(s)]
    # Exact-shape matches first (cheap, and most sentences don't change wording).
    # Within a group of same-shape sentences, only the amount tuples that are not in
    # both editions count as changes (so a reordered paragraph isn't a "change").
    from collections import Counter, defaultdict
    go, gn = defaultdict(list), defaultdict(list)
    for i, s in enumerate(old):
        go[shape(s)].append(i)
    for j, s in enumerate(new):
        gn[shape(s)].append(j)
    amounts, used_j, leftover = {}, set(), []
    def record(a_s, b_s):
        ma, mb = money(a_s), money(b_s)
        if len(ma) != len(mb):
            return
        for a, b in zip(ma, mb):
            if a != b:
                amounts.setdefault((str(a), str(b)), b_s[:160])
    for sh, iis in go.items():
        jjs = gn.get(sh, [])
        if not jjs:
            leftover += iis; continue
        used_j.update(jjs)
        to = [tuple(money(old[i])) for i in iis]; tn = [tuple(money(new[j])) for j in jjs]
        common = Counter(to) & Counter(tn)
        ro = list((Counter(to) - common).elements()); rn = list((Counter(tn) - common).elements())
        # keep original order of the leftovers
        ro_i = [i for i in iis if tuple(money(old[i])) in ro]; rn_j = [j for j in jjs if tuple(money(new[j])) in rn]
        # Pair the leftovers in order, preferring pairs whose amounts are close
        # (most year-to-year changes are inflation adjustments of a few percent).
        # A group of more than one look-alike (table rows, repeated phrases) is ambiguous:
        # there, pair only amounts within about 30% of each other. A sentence that occurs
        # once in each edition is paired whatever its amounts (law changes can be large).
        ambiguous = len(iis) > 1 or len(jjs) > 1
        def sc(a, b):
            c = _closeness(money(old[ro_i[a]]), money(new[rn_j[b]]))
            return c if (not ambiguous or c > 0.27) else 0.0
        for a, b in _align(len(ro_i), len(rn_j), sc):
            record(old[ro_i[a]], new[rn_j[b]])
    # Near matches for the rest (wording also changed a little).
    rest_new = [j for j in range(len(new)) if j not in used_j]
    if leftover and rest_new and len(leftover) * len(rest_new) < 400_000:
        pr = pair([old[i] for i in leftover], [new[j] for j in rest_new], key=lambda x: x, cutoff=0.88)
        for a, b, r in pr:
            record(old[leftover[a]], new[rest_new[b]])
    return {"amounts": [{"old": a, "new": b, "text": t} for (a, b), t in amounts.items()],
            "counts": {"old_sentences": len(old), "new_sentences": len(new)}}


def tier(old, new, docs):
    """How much to trust an amount change found across a set of documents.
    confirmed: two or more documents show the same old -> new change
    likely:    one document, and the new amount is 0-10% higher (an inflation adjustment)
    review:    one document, any other size (law change, new example, or a mis-pairing)"""
    docs = set(docs)
    if len(docs) >= 2:
        return "confirmed"
    o, n = float(old), float(new)
    if o > 0 and 1.0 < n / o <= 1.10:
        return "likely"
    return "review"


def is_form(pdf):
    import os
    base = os.path.basename(str(pdf))
    return base.startswith("f") and not base.startswith("fw2")  or base.startswith("fw2")


def diff(old_pdf, new_pdf):
    import os
    base = os.path.basename(str(new_pdf))
    if base.startswith("f"):
        r = diff_form(old_pdf, new_pdf)
        # Forms also carry amounts in caution text and worksheets; catch those too.
        t = diff_text(old_pdf, new_pdf)
        seen = {(a["old"], a["new"]) for a in r["amounts"]}
        r["amounts"] += [a for a in t["amounts"] if (a["old"], a["new"]) not in seen]
        r["kind"] = "form"
        return r
    r = diff_text(old_pdf, new_pdf)
    r["kind"] = "text"
    return r


def main():
    a, b = sys.argv[1], sys.argv[2]
    r = diff(a, b)
    if "--json" in sys.argv:
        print(json.dumps(r, indent=1)); return
    print(f"{a}\n  -> {b}\n")
    if r.get("renumbered"):
        print("Renumbered lines (new <- old):")
        for n, o in r["renumbered"].items():
            print(f"  {n:>4} <- {o}")
    if r.get("renumbered_check"):
        print("Possibly renumbered (generic wording, check by eye):")
        for n, o in r["renumbered_check"].items():
            print(f"  {n:>4} <- {o} ?")
    if r["amounts"]:
        print("Amounts:")
        for x in r["amounts"]:
            print(f"  {x['old']:>12} -> {x['new']:<12} {x.get('line','')}  {x['text'][:90]}")
    for k in ("added", "removed"):
        if r.get(k):
            print(f"{k.title()} lines:")
            for x in r[k]:
                print(f"  {x['line']:>4}  {x['text'][:100]}")
    if r.get("reworded"):
        print("Reworded lines:")
        for x in r["reworded"]:
            print(f"  {x['old_line']:>4} -> {x['new_line']:<4} ({x['similarity']})  {x['new'][:90]}")


if __name__ == "__main__":
    main()
