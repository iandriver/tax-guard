# tax-guard

> **Not tax advice.** This plugin checks arithmetic and cites IRS sources. It is not
> a tax professional and does not replace one. The IRS has not reviewed or endorsed
> it. Results can be wrong or incomplete. You are responsible for any return you
> sign. Use it at your own risk; see LICENSE for the full warranty disclaimer.

A Claude plugin that stops an assistant from making up tax numbers. The assistant
reads your forms and asks questions. A rules engine does every calculation, and
each rule quotes the IRS document it comes from.

## Install

**Claude Desktop** — [Download tax-guard.mcpb](https://github.com/iandriver/tax-guard/releases/latest/download/tax-guard.mcpb)
and open the file in Claude Desktop. [Release notes and SHA-256 checksum](https://github.com/iandriver/tax-guard/releases/latest).

[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install-0098FF?style=for-the-badge)](https://vscode.dev/redirect?url=vscode:mcp/install%3F%7B%22name%22%3A%22tax-guard%22%2C%22type%22%3A%22stdio%22%2C%22command%22%3A%22npx%22%2C%22args%22%3A%5B%22-y%22%2C%22tax-guard%22%5D%7D)

The command-line installs below require Node 22 or later. The engine runs on your computer, so it works in apps that can
start a local program, and not in web chat (claude.ai, ChatGPT or Gemini on the web).

**Claude Code, or Cowork in the Claude desktop app** (includes the skill that tells the
assistant how to use the tools):

```
/plugin marketplace add iandriver/tax-guard
/plugin install tax-guard@tax-guard
```

**Codex** (the CLI, the IDE extension and the ChatGPT desktop app share its setup; includes the skill):

```
codex plugin marketplace add iandriver/tax-guard
codex plugin add tax-guard@tax-guard
```

**Any other MCP app** runs the same server from npm with `npx -y tax-guard`:

| App | Setup |
|---|---|
| Claude Desktop, server only | Add to `claude_desktop_config.json`: `{"mcpServers":{"tax-guard":{"command":"npx","args":["-y","tax-guard"]}}}` |
| Codex or the ChatGPT desktop app, server only | `codex mcp add tax-guard -- npx -y tax-guard`, or in ChatGPT desktop: Settings, MCP servers, Add server, STDIO, command `npx -y tax-guard` |
| VS Code (Copilot) | Use the button above, or add to `.vscode/mcp.json`: `{"servers": {"tax-guard": {"command": "npx", "args": ["-y", "tax-guard"]}}}` |
| Cursor | Add to `~/.cursor/mcp.json`: `{"mcpServers": {"tax-guard": {"command": "npx", "args": ["-y", "tax-guard"]}}}` |
| Gemini CLI | `gemini mcp add tax-guard npx -y tax-guard` |

For server-only installs, copy `skills/tax-1099-guard/SKILL.md` into the app's instructions (for
example AGENTS.md for Codex) so the assistant follows the same rules. It is also listed
in the official MCP Registry as `io.github.iandriver/tax-guard`.

On [Glama](https://glama.ai/mcp/servers/iandriver/tax-guard) you can browse the tools and their
quality score before installing:

[![iandriver/tax-guard MCP server](https://glama.ai/mcp/servers/iandriver/tax-guard/badges/score.svg)](https://glama.ai/mcp/servers/iandriver/tax-guard)
[![Tax Guard MCP on mcprush](https://mcprush.com/badge/tax-guard-mcp/score.svg)](https://mcprush.com/to/tax-guard-mcp?ref=badge)

## What it covers

Federal returns for tax years 2025 and 2026:

- W-2s and 1099-INT, -DIV, -B, -DA, -R, -NEC, -MISC and -K; SSA-1099 and RRB-1099; HSAs
- Schedules B, C, D, SE, A and 1-A, and Forms 8949, 8606, 8959, 6781, 8889, 8995 (QBI),
  8960 (net investment income tax), 6251 (AMT, including incentive stock options) and 8863
  (education credits), plus the student loan interest deduction
- Dependents and the child tax, earned income and child care credits
- Roth IRA payouts, and a year-to-year record of IRA basis and Roth conversions
- Form 5329 (early payouts, excess IRA and HSA contributions, missed required payouts) and
  Form 8801 (credit for AMT paid in earlier years)
- Rentals and royalties: Schedule E Part I with the Form 8582 passive loss limits
- Wash sales checked across all your accounts, your spouse's and IRAs, from a trade list
- What-if comparisons, including a Roth conversion sweep with the marginal rate on each step
- The underpayment penalty (Form 2210) and next year's quarterly estimated payments
- Gambling winnings and losses, plus prediction-market contracts. The IRS hasn't
  said how to treat these contracts, so the plugin shows all three possible
  treatments next to each other.
- Reading last year's fillable 2025 PDFs, and filling the 2025 forms as drafts, after you
  confirm every yes/no answer yourself on a private page on your own computer
- Head of household and qualifying surviving spouse eligibility checks
- The IRS Identity Protection PIN: how to get one, what to do if it is lost or a return is
  rejected, and how to spot a scam. The tool never asks for or takes the PIN itself.

When a case falls outside this list, the tools stop and say so rather than guess.
State returns are not covered.

Most 2026 rules now cite the final 2026 IRS forms (last checked January 1, 2027). A few,
including the Form 1040 instructions, Schedule A and Form 8949, still cite drafts until those
finals come out; the tool warns when its rules are out of date.

## Your data

Read [PRIVACY.md](PRIVACY.md) before you start. It lists the training and retention settings to check in Claude and
ChatGPT, and it explains why a work account puts your taxes under your employer's rules.

- **The engine runs on your computer.** The server opens no network connections and
  saves nothing between calls. A test runs every tool with the network blocked. Everything stays in memory except filled forms, which
  it writes only to a folder you name, along with a receipt. Files with the same
  names in that folder get overwritten.
- **Your chat is not local.** Any number you type, and anything the assistant reads
  from your files, goes into your conversation with Claude. Anthropic's terms and
  your settings govern it there. Leave out names, SSNs and account numbers, because
  the tools never need them.
- **Imports keep only dollar amounts.** They skip recipient names, SSNs and addresses.
  Issuer names are kept because Schedule B needs them, and issuer tax IDs are masked.
- **Draft forms carry no identity details.** To add names, SSNs, address and
  refund bank numbers, `tax_add_identity` opens a one-time page on your own
  computer (127.0.0.1). You type them there; they go straight into finished
  copies of the forms in a separate private folder, and Claude is told only which
  boxes were filled. Signatures are always yours. PRIVACY.md shows how to block
  Claude Code from that folder.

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
- every worked return replayed through the MCP server itself, the layer an assistant actually talks to

An outside check: the Policy Simulation Library's Tax-Calculator (a separate open-source
model of the same law) gets the same random households, 3,000 a year for 2025 and 2026,
with wages, interest, dividends, capital gains, Social Security, self-employment,
itemized deductions and children. AGI, taxable Social Security, self-employment tax, the
deduction, QBI, taxable income, tax, AMT, the 3.8% investment tax, the child credits and
the EIC all agree. The allowed gaps (IRS Tax Table rows, whole-dollar rounding, and the
draft 2026 Schedule A's 5.4% where the law says 2/37) are explained in
`tests/outside_taxcalc.py`. This check found one bug, fixed in v0.27.0: a filer born
before 1962 who left the age box count blank lost the extra standard deduction.

### Check it yourself

Everything needed is in this repository: the rules, every pinned IRS document, the
reference code and the tests. With Node 22+, Python 3 with PyYAML, and `pdftotext`
(poppler):

```
npm ci
npm run verify:bundle      # the shipped server.bundle.mjs is exactly what the source builds
npm run check              # every quote is word for word in its IRS document; every amount is in two sources
sh tests/fetch_tdx_samples.sh
npm run test:source        # worked returns, Tax Tables, random cross-checks, the server layer
pip install taxcalc && npm run test:outside   # the outside check above
npm run test:planted       # plant mistakes one at a time and confirm a test catches each (slow)
```

The Checks workflow runs all but the last on every push.

On one real filed 2025 return, 51 of the 59 lines matched exactly. The other 8 were
off by $1 from rounding.

## Licenses

- Plugin code: MIT, see LICENSE.
- Engine (`engine/`): the IRS Fact Graph, from github.com/IRS-Public/fact-graph. It
  is public domain in the U.S., and CC0 1.0 everywhere else.
- Blank IRS forms (`irs_sources/`): U.S. government works.
- Libraries bundled into `mcp/server.bundle.mjs`: MIT, ISC, BSD-3-Clause, 0BSD and
  Zlib. Their notices are in THIRD_PARTY_LICENSES.txt.
