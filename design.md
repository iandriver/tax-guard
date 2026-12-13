# Design

## The core split

Tax returns are graded pass/fail on every line, so small per-line error rates
compound into mostly wrong returns. Language models do well at reading and
classifying, and badly at exact table lookups and arithmetic. So:

- **Model (judgment):** reads the sources, drafts rules, classifies inputs. It can be
  wrong, so everything it produces must cite a source and pass the checks below.
- **Engine (exact):** runs the rules. It's deterministic and tested against returns
  with known answers.

## Four checks, cheapest first

Like quality control in a lab, the cheap checks run first.

1. **Quote check.** Every rule cites a word-for-word passage from a pinned source file
   (its SHA-256 hash plus a page number). A script pulls the text out of the PDF
   (for example with `pdftotext -layout`), normalizes whitespace, hyphenation and
   quote marks, and confirms the passage appears exactly. A citation the model
   invented fails here mechanically. *Catches: made-up or altered citations.*
2. **Two-source match.** Every dollar amount and rate is entered independently from
   two sources: Rev. Proc. 2025-32 and the PolicyEngine-US parameter files, which
   already include tax year 2026 values with page references. Any mismatch blocks
   the rule. *Catches: misread numbers.*
3. **Known-answer tests.** Run the IRS tax year 2026 e-file test returns (the "MeF
   ATS" scenarios) and compare every line. These are complex returns; for example,
   scenario 3 includes a 1099-R and Schedules 1, 2, D and E. They're drafts and can
   change, so pin each one by its hash. Direct File's open-source test scenarios
   (tax year 2024) are a second set. *Catches: wrong logic across a whole return.*
4. **Random cross-engine tests.** Generate thousands of made-up households and compute
   each one in both this engine and PolicyEngine-US. Two encodings built
   independently rarely make the same mistake, so each disagreement points to a
   specific rule and household to investigate. *Catches: edge cases no hand-written
   test covers.*

## Rule record (one per rule)

```yaml
id: ltcg_rate_thresholds_2026
statement: plain-language summary
sources:
  - file: rp-25-32__<hash10>.pdf   # from irs_sources/manifest.json
    sha256: <full hash>
    page: 5
    quote: "<exact text from the source>"   # checked by check 1
inputs: [filing_status, taxable_income, net_capital_gain]
outputs: [ltcg_tax]
kind: exact | judgment   # judgment = needs the filer's call; flagged in the output
tests: [ats-2026-s3, unit cases]
second_source: policyengine-us parameter path   # for check 2
```

## Options for the rule format

| Option | Strengths | Weaknesses |
|---|---|---|
| **Catala** (recommended) | Designed for law. Built on default logic, which fits the tax code's pattern of general rules followed by exceptions. Lawyers can review it. Its authors found a bug in OpenFisca while formalizing French benefits. Compiles to Python. | Smaller community; coverage of U.S. tax law is thin, so most of it would be new work. |
| **IRS Fact Graph** | Production-tested in Direct File and still maintained. Stays compatible with anything states build from Direct File (Minnesota's new law points to that code). | Encoded logic is for tax year 2024 and covers simple returns only. XML in a Scala engine. |
| **PolicyEngine-style Python** | Large existing U.S. coverage, tax year 2026 amounts already entered. | Built for policy simulation, not line-by-line returns. Reusing it would remove the independent second engine needed for check 4. |

## Watching for new guidance

Rev. Proc. 2025-32 says its amounts reflect the law as of October 9, 2025, and that
later amendments may change them. Rerun `fetch_irs_sources.py` on a schedule. A
`CHANGED` result should trigger re-running checks 1 through 4 for every rule that
cites the changed file.

## Output and filing (proposed, not decided)

Produce a worksheet that matches the IRS Free File Fillable Forms screens field by
field. Each line is tagged with its source and labeled as exact or judgment. The
filer types it in and the IRS system files it, so this project never transmits a
return. Limits of Fillable Forms: no state returns, a U.S. cell phone that receives
texts is required, and it's open January through October only.

## How layer 1 extends Direct File (added 2026-12-09)

**Same engine, same shapes.** The graph runs on the IRS Fact Graph engine compiled from
`IRS-Public/fact-graph`. Fact names follow Direct File's `interest.xml`: a writable fact
for each box as typed (`writableBox8`) and a derived fact that is $0 when the box is
blank (`box8`), all under the `/interestReports/*` collection. 1099-DIV, which Direct
File never supported, follows the same pattern under `/dividendReports/*`.

**Knockouts become rules or stops.** Direct File ended the session ("knockout") for
anything it didn't support. Layer 1 handles them this way:

| Direct File knockout | Layer 1 |
|---|---|
| Early withdrawal penalty (box 2) | Encoded: Schedule 1 line 18 |
| Tax-exempt interest (box 8) | Encoded: line 2a, net of box 13 premium |
| Bonds (boxes 9 to 13) | Encoded: ABP adjustment on Schedule B, Form 6251 line 2g, AMT flag. Stop if premium is larger than the interest. |
| Foreign tax paid (box 6) | Encoded for the no-Form-1116 case; stop above $300 ($600 joint) |
| AGI above the NIIT threshold | Flag (Form 8960 not encoded) |
| No 1099-DIV support | New module, all boxes |

**Three kinds of fact.** Each rule is `exact` (the graph computes it), `judgment` (only
the filer knows; the graph leaves dependent lines incomplete until answered) or `stop`
(outside what's encoded). The Fact Graph's completeness tracking does the work: an
unanswered question makes every line that depends on it incomplete, so the MCP server
returns `null` and a question instead of a guess.

**Flat paths.** Fact Graph 3.1 only nests paths under collections, so form lines are
named `/form1040Line2b`, not `/form1040/line2b`. The rule files use the same names.

**Provenance in the graph.** Every fact's `<Description>` begins with rule ids, e.g.
`[int.box9.pab]`. The server reads those ids to attach the IRS quotes to each answer.

**Tax Table.** Below $100,000 the IRS Tax Table applies the rate schedule to the
midpoint of each $50 row ($25 below $3,000). This method comes from Direct File's
`taxCalculations.xml`; the test suite confirms it against all 2,062 rows of the printed
2026 table in all four columns.

**Checks found real problems while building.** The quote check rejected a paraphrase of
the line 7b tip (a "TIP" icon sits in the middle of the sentence in the PDF), and parsing
the Tax Table exposed two rows pdftotext scrambles. Both are handled in the code with
comments.
