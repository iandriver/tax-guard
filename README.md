# tax-guard

> **Not tax advice.** This plugin checks arithmetic and cites IRS sources. It is not
> a tax professional and does not replace one. The IRS has not reviewed or endorsed
> it. Results can be wrong or incomplete. You are responsible for any return you
> sign. Use it at your own risk; see LICENSE for the full warranty disclaimer.

A Claude plugin that stops an assistant from making up tax numbers. The assistant
reads your forms and asks questions. A rules engine does every calculation, and
each rule quotes the IRS document it comes from.

## Install

In Claude Code or in Cowork in the Claude desktop app. Requires Node 20 or later.

```
/plugin marketplace add iandriver/tax-guard
/plugin install tax-guard@tax-guard
```

It does not work in claude.ai web or mobile chat, because the engine runs on your computer.

## What it covers

Federal returns for tax years 2025 and 2026:

- W-2s and 1099-INT, -DIV, -B, -DA, -R, -NEC, -MISC, -K and -SA; SSA-1099 and RRB-1099
- Schedules B, C, D, SE, A and 1-A, and Forms 8949, 8606, 8889 (HSAs), 8959, 6781 and 8995
  (the QBI deduction, when taxable income is under the Form 8995 threshold)
- Net investment income tax (Form 8960) and alternative minimum tax (Form 6251), including
  incentive stock options from Form 3921
- Dependents and family credits: child tax credit and credit for other dependents
  (Schedule 8812), earned income credit, and the child and dependent care credit
  (Form 2441)
- Education credits (Form 8863: American opportunity and lifetime learning credits) from
  Forms 1098-T, and the student loan interest deduction from Form 1098-E
- Gambling winnings and losses, plus prediction-market contracts. The IRS hasn't
  said how to treat these contracts, so the plugin shows all three possible
  treatments next to each other.
- Reading last year's fillable 2025 PDFs, and filling the 2025 forms as drafts

When a case falls outside this list, the tools stop and say so rather than guess.
State returns, other credits (education, energy, saver's), rentals and K-1s are not covered.

Some 2026 rules come from IRS draft forms, which can still change. Treat 2026 results
as provisional until the final forms come out in January 2027.

## Your data

- **The engine runs on your computer.** The server opens no network connections and
  saves nothing between calls. Everything stays in memory except filled forms, which
  it writes only to a folder you name, along with a receipt. Files with the same
  names in that folder get overwritten.
- **Your chat is not local.** Any number you type, and anything the assistant reads
  from your files, goes into your conversation with Claude. Anthropic's terms and
  your settings govern it there. Leave out names, SSNs and account numbers, because
  the tools never need them.
- **Imports keep only dollar amounts.** They skip recipient names, SSNs and addresses.
  Issuer names are kept because Schedule B needs them, and issuer tax IDs are masked.
- **Filled forms carry no identity details.** Name, SSN, address, bank and
  signature fields are always left blank for you to complete.

## What it won't do

It won't let a number be quietly changed to get a different result:

- **Impossible numbers are refused.** Qualified dividends larger than ordinary
  dividends, wages over the social security limit and similar entries block the
  form filler.
- **Unusual numbers need the filer's word.** Examples are withholding larger than
  income, or tax off its usual rate. The filer has to confirm each one against the
  paper form before any forms are filled.
- **Imported numbers can't be edited.** Each number read from an issuer's data file
  is sealed. If one changes afterward, the filler refuses.
- **Filled forms come with a receipt.** `filing_receipt.json` lists the inputs, where
  each one came from, and a fingerprint of every file. `tax_verify_filled_forms`
  reports any form or input edited since filling.

What it can't stop: someone typing false numbers consistently from the start, or
editing the receipt on their own computer. The receipt is a record for the filer,
not proof for anyone else.

## How it is checked

Every rule has a quote from a specific IRS file, pinned by its hash and page. A
checker confirms that each quote really appears in that file. The tests include:

- hand-worked returns
- the entire IRS Tax Table
- thousands of random returns compared against independent reference code
- deliberately planted mistakes, each of which a test must catch

On one real filed 2025 return, 51 of the 59 lines matched exactly. The other 8 were
off by $1 from rounding.

## Licenses

- Plugin code: MIT, see LICENSE.
- Engine (`engine/`): the IRS Fact Graph, from github.com/IRS-Public/fact-graph. It
  is public domain in the U.S., and CC0 1.0 everywhere else.
- Blank IRS forms (`irs_sources/`): U.S. government works.
- Libraries bundled into `mcp/server.bundle.mjs`: MIT, ISC, BSD-3-Clause, 0BSD and
  Zlib. Their notices are in THIRD_PARTY_LICENSES.txt.
